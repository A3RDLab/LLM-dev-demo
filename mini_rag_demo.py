"""
Mini RAG 示例：检索增强生成全链路
====================================
用一个自包含脚本演示生产级 RAG 的完整管线（无需 Redis/向量数据库）：

    文档 → 清洗 → 切块(chunking) → embedding 向量化 → 余弦相似度检索 Top-K
         → 拼装上下文 → LLM 生成答案

语料：默认 data/aliyun_ecs_qa.json，--telecom 使用 telecom_demo/kb 下的家宽教学 SOP
向量化：环境变量 EMBED_MODEL（云端，索引缓存到本地 .npz 避免重复计费）
生成：环境变量 MODEL

用法：
    python mini_rag_demo.py                          # 交互模式
    python mini_rag_demo.py --query "ECS 无法连接怎么办" --top_k 3
    python mini_rag_demo.py --rebuild                # 强制重建索引
    python mini_rag_demo.py --telecom --offline --query "同一 PON 端口疑似共障，能重复派单吗？"
"""

import os
import re
import json
import html
import argparse
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from openai import OpenAI

# ===== 配置 =====
ROOT = Path(__file__).resolve().parent
# 加载项目根目录 .env（API_KEY / API_BASE / MODEL / EMBED_MODEL，见 .env.example）
load_dotenv(ROOT / ".env")
CORPUS_PATH = ROOT / "data" / "aliyun_ecs_qa.json"
TELECOM_DIR = ROOT / "telecom_demo"

# 终端颜色：过程信息（索引/检索/状态提示）灰色，最终回答用终端默认色
GRAY = "\033[90m"
RESET = "\033[0m"

EMBED_MODEL = os.getenv("EMBED_MODEL", "qwen3.7-text-embedding")
CHUNK_SIZE = 800      # 每块目标字符数
CHUNK_OVERLAP = 100   # 相邻块重叠字符数，避免语义被切断
EMBED_BATCH = 20      # embedding 批量大小

parser = argparse.ArgumentParser(description='Mini RAG 示例')
parser.add_argument('--telecom', action='store_true', help='使用苏州家宽教学 SOP，与 Wiki 实验共享文档')
parser.add_argument('--offline', action='store_true', help='离线按相邻字符匹配，只展示原文，不调用模型')
parser.add_argument('--query', type=str, default=None, help='单次提问（不传则进入交互模式）')
parser.add_argument('--top_k', type=int, default=3, help='检索返回的块数')
parser.add_argument('--rebuild', action='store_true', help='强制重建索引')
parser.add_argument('--model', type=str, default=os.getenv("MODEL"),
                    help='生成模型（默认读环境变量 MODEL）')
parser.add_argument('--api_key', type=str, default=None,
                    help='API密钥（默认使用环境变量API_KEY）')
parser.add_argument('--base_url', type=str, default=os.getenv("API_BASE"),
                    help='API基础URL（默认读环境变量 API_BASE）')


# ===== 1. 文档清洗与切块 =====
def clean_html(raw: str) -> str:
    """去掉 HTML 标签与实体，保留纯文本"""
    text = re.sub(r'<[^>]+>', ' ', raw)
    text = html.unescape(text)
    return re.sub(r'\s+', ' ', text).strip()


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP):
    """滑动窗口切块：按句号优先断句，凑够 size 左右出一块"""
    sentences = re.split(r'(?<=。)|(?<=！)|(?<=？)', text)
    chunks, buf = [], ""
    for s in sentences:
        if len(buf) + len(s) > size and buf:
            chunks.append(buf)
            buf = buf[-overlap:] + s if overlap else s
        else:
            buf += s
    if buf.strip():
        chunks.append(buf)
    return [c for c in chunks if len(c.strip()) >= 50]  # 丢弃过短的碎片


def load_corpus(telecom=False):
    if telecom:
        # Markdown 条款各自成块。目录页供 Wiki 导航，不参与相似度排名。
        pages = sorted((TELECOM_DIR / "kb").glob("SOP-*.md"))
        if not pages:
            raise FileNotFoundError("未找到 telecom_demo/kb/SOP-*.md")
        return ([p.read_text(encoding="utf-8").strip() for p in pages],
                [p.relative_to(ROOT).as_posix() for p in pages])

    with open(CORPUS_PATH, encoding="utf-8") as f:
        docs = json.load(f)
    chunks, chunk_urls = [], []
    for doc in docs:
        text = clean_html(doc.get("content", ""))
        if not text:
            continue
        for c in chunk_text(text):
            chunks.append(c)
            chunk_urls.append(doc.get("url", ""))
    return chunks, chunk_urls


# ===== 2. 向量化与索引缓存 =====
def embed_texts(client, texts):
    """批量调用 embedding 接口"""
    vecs = []
    for i in range(0, len(texts), EMBED_BATCH):
        batch = texts[i:i + EMBED_BATCH]
        resp = client.embeddings.create(model=EMBED_MODEL, input=batch, encoding_format="float")
        vecs.extend([d.embedding for d in resp.data])
        print(f"{GRAY}  向量化进度: {min(i + EMBED_BATCH, len(texts))}/{len(texts)}{RESET}")
    return np.array(vecs, dtype=np.float32)


def build_index(client, chunks, urls, cache_dir, force=False):
    index_path = cache_dir / "rag_index.npz"
    meta_path = cache_dir / "rag_index_meta.json"
    # 比较实际送入 embedding 的文本，避免改了 SOP 却命中昨天的缓存。
    meta = {"chunks": chunks, "urls": urls, "embed_model": EMBED_MODEL}
    if not force and index_path.exists() and meta_path.exists():
        if json.loads(meta_path.read_text(encoding="utf-8")) == meta:
            with np.load(index_path) as data:
                vecs = data["vecs"]
            print(f"{GRAY}[索引] 从缓存加载: {len(chunks)} 块, 维度 {vecs.shape[1]}{RESET}")
            return vecs
        print(f"{GRAY}[索引] 语料或向量模型已变化，重新构建。{RESET}")

    print(f"{GRAY}[索引] 清洗切块完成: {len(chunks)} 块，开始向量化（模型 {EMBED_MODEL}）...{RESET}")
    vecs = embed_texts(client, chunks)
    # L2 归一化，之后余弦相似度可用点积直接算
    vecs = vecs / np.linalg.norm(vecs, axis=1, keepdims=True)
    np.savez_compressed(index_path, vecs=vecs)
    meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print(f"{GRAY}[索引] 构建完成并已缓存: {index_path}{RESET}")
    return vecs


# ===== 3. 检索 =====
def retrieve(client, query: str, vecs, chunks, urls, top_k: int):
    q = client.embeddings.create(model=EMBED_MODEL, input=[query], encoding_format="float")
    qv = np.array(q.data[0].embedding, dtype=np.float32)
    qv = qv / np.linalg.norm(qv)
    scores = vecs @ qv  # 已归一化，点积即余弦相似度
    top_idx = np.argsort(scores)[::-1][:top_k]
    return [(chunks[i], urls[i], float(scores[i])) for i in top_idx]


def lexical_search(query, chunks, urls, top_k):
    """离线对照实验。用问题中相邻字符对的命中比例排序，不需要向量模型。"""
    def pairs(text):
        text = re.sub(r"\W+", "", text.casefold())
        return set(zip(text, text[1:]))

    target = pairs(query)
    if not target:
        return []
    hits = []
    for chunk, url in zip(chunks, urls):
        overlap = target & pairs(chunk)
        if overlap:
            hits.append((chunk, url, len(overlap) / len(target)))
    return sorted(hits, key=lambda hit: hit[2], reverse=True)[:top_k]


# ===== 4. 生成 =====
SYSTEM_PROMPT = """你是一个阿里云运维助手。请严格依据【参考资料】回答用户问题：
- 资料中有答案时，给出具体操作步骤，并在末尾列出参考链接；
- 资料中没有答案时，明确说"资料中未找到相关内容"，不要编造。"""

TELECOM_PROMPT = """你是苏州家宽报障课堂的坐席助理。只能依据给出的教学 SOP 回答。
逐项核对用户提供的事实与规则，在结论旁标注已检索到的 SOP 编号。
不要把正文里的链接当作已读条款。缺少必要事实时列出待查项，不能假装查过业务系统。
没有依据时明确说明“资料中未找到相关内容”。不得承诺修复时间或声称已派单。"""


def generate(client, args, query: str, hits) -> str:
    context = "\n\n".join(f"[{url}]（相关度{score:.3f}）\n{chunk}" for chunk, url, score in hits)
    # stream=True：回答逐 token 生成，边收边打印，避免长回答下干等完整响应
    stream = client.chat.completions.create(
        model=args.model,
        messages=[
            {"role": "system", "content": TELECOM_PROMPT if args.telecom else SYSTEM_PROMPT},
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


def answer(client, args, query, vecs, chunks, urls):
    if args.offline:
        print("[离线检索] 显示原文和字符对命中率，不调用向量或生成模型。")
        hits = lexical_search(query, chunks, urls, args.top_k)
        for chunk, url, score in hits:
            print(f"\n[{url}] 命中率 {score:.1%}\n{chunk}")
        if not hits:
            print("没有匹配的字符对，请换用两个字以上的关键词。")
        return
    hits = retrieve(client, query, vecs, chunks, urls, args.top_k)
    print(f"\n{GRAY}[检索结果]{RESET}")
    for i, (chunk, url, score) in enumerate(hits):
        preview = " ".join(chunk[:60].split())
        print(f"{GRAY}  #{i + 1} 相关度 {score:.3f} | {preview}... | {url[:70]}{RESET}")
    print(f"\n{GRAY}[生成回答]{RESET}")
    return generate(client, args, query, hits)


# ===== 5. 主流程 =====
if __name__ == "__main__":
    args = parser.parse_args()
    if args.top_k < 1:
        parser.error("--top_k 应为正整数")
    if args.offline and args.rebuild:
        parser.error("--offline 不使用向量索引，请去掉 --rebuild")

    chunks, urls = load_corpus(args.telecom)
    client = vecs = None
    if not args.offline:
        # 家宽实验与受理、工具调用共用默认端点。旧 ECS 实验保留原配置。
        if args.telecom:
            args.model = args.model or "Pro/deepseek-ai/DeepSeek-V3"
            args.base_url = args.base_url or "https://api.siliconflow.cn/v1"
            EMBED_MODEL = os.getenv("EMBED_MODEL") or "BAAI/bge-m3"
        else:
            args.model = args.model or "qwen3.6-27b"
            args.base_url = args.base_url or "https://dashscope.aliyuncs.com/compatible-mode/v1"
        client = OpenAI(api_key=args.api_key or os.getenv("API_KEY"), base_url=args.base_url)
        cache_dir = TELECOM_DIR if args.telecom else ROOT
        vecs = build_index(client, chunks, urls, cache_dir, force=args.rebuild)

    if args.query:
        answer(client, args, args.query, vecs, chunks, urls)
    else:
        print(f"\n{GRAY}进入交互模式（输入问题提问，直接回车退出）{RESET}\n")
        while True:
            q = input("问题> ").strip()
            if not q:
                break
            answer(client, args, q, vecs, chunks, urls)
            print()
