"""苏州家宽报障 · 检索教学 SOP，依据原文回答。

每条 SOP 独立成块 → 批量向量化 → 余弦相似度检索 Top-K → 拼装上下文 → 流式生成
离线时用相邻字符对匹配，只读取和展示原文。

python mini_rag_demo.py --offline --query "同一 PON 端口疑似共障，能重复派单吗？"
python mini_rag_demo.py --query "用户复报，有在途维修单，什么时候可以催办？" --top_k 3
"""

import os
import re
import json
import argparse
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from dotenv import load_dotenv
from openai import OpenAI

# ===== 配置 =====
ROOT = Path(__file__).resolve().parent
# 加载项目根目录 .env（API_KEY / API_BASE / MODEL / EMBED_MODEL，见 .env.example）
load_dotenv(ROOT / ".env")
KB_DIR = ROOT / "wiki_kb_agent_demo" / "knowledge_base"
CACHE_DIR = ROOT / "output"

# 终端颜色：过程信息（索引/检索/状态提示）灰色，最终回答用终端默认色
GRAY = "\033[90m"
RESET = "\033[0m"

EMBED_BATCH = 20      # embedding 批量大小

parser = argparse.ArgumentParser(description="苏州家宽报障 SOP 检索与问答")
parser.add_argument('--offline', action='store_true', help='离线按相邻字符匹配，只展示原文，不调用模型')
parser.add_argument('--query', type=str, default=None, help='单次提问（不传则进入交互模式）')
parser.add_argument('--top_k', type=int, default=3, help='检索返回的块数')
parser.add_argument('--rebuild', action='store_true', help='强制重建索引')
parser.add_argument('--model', type=str, default=os.getenv("MODEL") or "Pro/deepseek-ai/DeepSeek-V3",
                    help='生成模型（默认读环境变量 MODEL）')
parser.add_argument('--api_key', type=str, default=None,
                    help='API密钥（默认使用环境变量API_KEY）')
parser.add_argument('--base_url', help='API基础URL（默认读环境变量 API_BASE）')


def parse_args(argv=None):
    args = parser.parse_args(argv)
    args.base_url = args.base_url or os.getenv("API_BASE") or "https://api.siliconflow.cn/v1"
    # 先确定命令行覆盖后的端点。只看主机名，避免把 URL 路径中的平台名当成域名。
    host = (urlsplit(args.base_url).hostname or "").rstrip(".")
    bailian = re.search(r"(?:^|\.)(?:maas|dashscope(?:-[a-z0-9-]+)?)\.aliyuncs\.com$", host)
    args.embed_model = os.getenv("EMBED_MODEL") or ("qwen3.7-text-embedding" if bailian else "BAAI/bge-m3")
    return args


# ===== 1. 按受理条款切块 =====
def load_corpus():
    """每个 Markdown 文件保留完整适用条件和操作规范，目录页只供 Wiki 导航。"""
    pages = sorted(KB_DIR.glob("SOP-*.md"))
    if not pages:
        raise FileNotFoundError(f"未找到 {KB_DIR}/SOP-*.md")
    chunks = [page.read_text(encoding="utf-8").strip() for page in pages]
    sources = [page.relative_to(ROOT).as_posix() for page in pages]
    return chunks, sources


# ===== 2. 向量化与索引缓存 =====
def embed_texts(client, texts, embed_model):
    """批量调用 embedding 接口"""
    vecs = []
    for i in range(0, len(texts), EMBED_BATCH):
        batch = texts[i:i + EMBED_BATCH]
        resp = client.embeddings.create(model=embed_model, input=batch, encoding_format="float")
        vecs.extend([d.embedding for d in resp.data])
        print(f"{GRAY}  向量化进度: {min(i + EMBED_BATCH, len(texts))}/{len(texts)}{RESET}")
    return np.array(vecs, dtype=np.float32)


def build_index(client, chunks, sources, cache_dir, embed_model, force=False):
    cache_dir.mkdir(parents=True, exist_ok=True)
    index_path = cache_dir / "rag_index.npz"
    meta_path = cache_dir / "rag_index_meta.json"
    # 比较实际送入 embedding 的文本，避免改了 SOP 却命中昨天的缓存。
    meta = {"chunks": chunks, "sources": sources, "embed_model": embed_model}
    if not force and index_path.exists() and meta_path.exists():
        if json.loads(meta_path.read_text(encoding="utf-8")) == meta:
            with np.load(index_path) as data:
                vecs = data["vecs"]
            print(f"{GRAY}[索引] 从缓存加载: {len(chunks)} 块, 维度 {vecs.shape[1]}{RESET}")
            return vecs
        print(f"{GRAY}[索引] 语料或向量模型已变化，重新构建。{RESET}")

    print(f"{GRAY}[索引] 按条款切块完成: {len(chunks)} 块，开始向量化（模型 {embed_model}）...{RESET}")
    vecs = embed_texts(client, chunks, embed_model)
    # L2 归一化，之后余弦相似度可用点积直接算
    vecs = vecs / np.linalg.norm(vecs, axis=1, keepdims=True)
    np.savez_compressed(index_path, vecs=vecs)
    meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print(f"{GRAY}[索引] 构建完成并已缓存: {index_path}{RESET}")
    return vecs


# ===== 3. 检索 =====
def retrieve(client, query: str, vecs, chunks, sources, top_k: int, embed_model: str):
    q = client.embeddings.create(model=embed_model, input=[query], encoding_format="float")
    qv = np.array(q.data[0].embedding, dtype=np.float32)
    qv = qv / np.linalg.norm(qv)
    scores = vecs @ qv  # 已归一化，点积即余弦相似度
    top_idx = np.argsort(scores)[::-1][:top_k]
    return [(chunks[i], sources[i], float(scores[i])) for i in top_idx]


def lexical_search(query, chunks, sources, top_k):
    """离线对照实验。用问题中相邻字符对的命中比例排序，不需要向量模型。"""
    def pairs(text):
        text = re.sub(r"\W+", "", text.casefold())
        return set(zip(text, text[1:]))

    target = pairs(query)
    if not target:
        return []
    hits = []
    for chunk, source in zip(chunks, sources):
        overlap = target & pairs(chunk)
        if overlap:
            hits.append((chunk, source, len(overlap) / len(target)))
    return sorted(hits, key=lambda hit: hit[2], reverse=True)[:top_k]


# ===== 4. 生成 =====
SYSTEM_PROMPT = """你是苏州家宽报障课堂的坐席助理。只能依据给出的教学 SOP 回答。
逐项核对用户提供的事实与规则，在结论旁标注已检索到的 SOP 编号。
不要把正文里的链接当作已读条款。缺少必要事实时列出待查项，不能假装查过业务系统。
没有依据时明确说明“资料中未找到相关内容”。不得承诺修复时间或声称已派单。"""


def generate(client, args, query: str, hits) -> str:
    context = "\n\n".join(f"[{source}]（相关度{score:.3f}）\n{chunk}" for chunk, source, score in hits)
    # stream=True：回答逐 token 生成，边收边打印，避免长回答下干等完整响应
    stream = client.chat.completions.create(
        model=args.model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"【参考资料】\n{context}\n\n【用户问题】\n{query}"},
        ],
        temperature=0.3,
        max_tokens=1500,
        stream=True,
    )
    chunks = []
    for chunk in stream:
        delta = chunk.choices[0].delta.content if chunk.choices else None
        if delta:
            print(delta, end="", flush=True)
            chunks.append(delta)
    print()  # 流式输出结束后换行
    return "".join(chunks)


def answer(client, args, query, vecs, chunks, sources):
    if args.offline:
        print("[离线检索] 显示原文和字符对命中率，不调用向量或生成模型。")
        hits = lexical_search(query, chunks, sources, args.top_k)
        for chunk, source, score in hits:
            print(f"\n[{source}] 命中率 {score:.1%}\n{chunk}")
        if not hits:
            print("没有匹配的字符对，请换用两个字以上的关键词。")
        return
    hits = retrieve(client, query, vecs, chunks, sources, args.top_k, args.embed_model)
    print(f"\n{GRAY}[检索结果]{RESET}")
    for i, (chunk, source, score) in enumerate(hits):
        preview = " ".join(chunk[:60].split())
        print(f"{GRAY}  #{i + 1} 相关度 {score:.3f} | {preview}... | {source}{RESET}")
    print(f"\n{GRAY}[生成回答]{RESET}")
    return generate(client, args, query, hits)


# ===== 5. 主流程 =====
if __name__ == "__main__":
    args = parse_args()
    if args.top_k < 1:
        parser.error("--top_k 应为正整数")
    if args.offline and args.rebuild:
        parser.error("--offline 不使用向量索引，请去掉 --rebuild")

    chunks, sources = load_corpus()
    client = vecs = None
    if not args.offline:
        key = args.api_key or os.getenv("API_KEY")
        if not key:
            parser.error("请在根目录 .env 设置 API_KEY，或用 --offline 检索原文。")
        client = OpenAI(api_key=key, base_url=args.base_url)
        vecs = build_index(client, chunks, sources, CACHE_DIR, args.embed_model, force=args.rebuild)

    if args.query:
        answer(client, args, args.query, vecs, chunks, sources)
    else:
        print(f"\n{GRAY}进入交互模式（输入问题提问，直接回车退出）{RESET}\n")
        while True:
            q = input("问题> ").strip()
            if not q:
                break
            answer(client, args, q, vecs, chunks, sources)
            print()
