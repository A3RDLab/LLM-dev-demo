"""
Text2SQL 示例：自然语言查询数据库
====================================
演示现代 Text2SQL 的轻量主流路线（无需 Vanna 训练）：

    1. 自动内省数据库 schema（DDL）注入系统提示词——模型"看得见"表结构
    2. 模型以原生 function calling 发起 execute_sql 工具调用
    3. 工具执行 SQL 并回填结果；SQL 报错时把错误信息回传，模型自我修复重试
    4. 模型基于查询结果用自然语言回答

数据库：Chinook.sqlite（音乐商店示例库，11 张表：Customer/Invoice/Track/...）
安全约束：只允许只读查询（SELECT/WITH），数据库以 read-only 模式打开

用法：
    python text2sql_demo.py                                     # 默认示例问题
    python text2sql_demo.py --telecom [--offline]                # 苏州家宽，先运行 python -m telecom_demo
    python text2sql_demo.py --query "每个国家客户的总消费是多少？按降序取前5"
"""

import os
import json
import sqlite3
import argparse
from contextlib import closing
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

# ===== 配置 =====
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
# 加载项目根目录 .env（API_KEY / API_BASE / MODEL，见 .env.example）
load_dotenv(Path(SCRIPT_DIR) / ".env")
DB_PATH = os.path.join(SCRIPT_DIR, "Chinook.sqlite")

# 终端颜色：过程信息（轮次/SQL/查询结果）灰色，最终回答用终端默认色
GRAY = "\033[90m"
RESET = "\033[0m"

parser = argparse.ArgumentParser(description='Text2SQL 示例')
parser.add_argument('--query', help='自然语言问题')
source = parser.add_mutually_exclusive_group()
source.add_argument('--db', help='SQLite 数据库路径')
source.add_argument('--telecom', action='store_true', help='使用苏州家宽练习库和业务口径')
parser.add_argument('--offline', action='store_true', help='仅在 --telecom 下执行本地参考 SQL')
parser.add_argument('--model', type=str, default=os.getenv("MODEL"),
                    help='模型名称（默认读环境变量 MODEL）')
parser.add_argument('--api_key', type=str, default=None,
                    help='API密钥（默认使用环境变量API_KEY）')
parser.add_argument('--base_url', type=str, default=os.getenv("API_BASE"),
                    help='API基础URL（默认读环境变量 API_BASE）')
args = parser.parse_args()

if args.offline and (not args.telecom or args.query):
    parser.error("--offline 只用于 --telecom 的固定参考查询，不支持 --query")
if args.telecom:
    from telecom_demo.dataset import DB
    args.model = args.model or "Pro/deepseek-ai/DeepSeek-V3"
    args.base_url = args.base_url or "https://api.siliconflow.cn/v1"
    args.db = str(DB)
    if not DB.is_file():
        parser.error("先在仓库根目录运行 python -m telecom_demo 生成练习库")
    args.query = args.query or "SZ-001 受理时，同一 PON 端口近 30 分钟有几次有效报障，涉及几户？"
    context = """这是家宽教学数据。calls 为报障来话，access 是账号与端口的映射，按 account 关联。
有效报障须 verified=1 且有接入映射。按 account 去重统计户数，用 pon_id 区分端口。
以指定来话的 received_at 为统计时点，时间窗口包含两端。活动告警与在途维修单采用左闭右开区间，
结束时间为空表示尚未结束。callbacks 是事后回访，不能作为受理时的证据。
只有 public_stats 是公开统计（万户），按 scope 和 metric 区分口径。其他表均为合成样本。"""
else:
    context = "请查询指定的 SQLite 数据库。" if args.db else "请查询 Chinook 音乐商店数据库。"
    args.model = args.model or "qwen3.6-27b"
    args.base_url = args.base_url or "https://dashscope.aliyuncs.com/compatible-mode/v1"
    args.db = args.db or DB_PATH
    args.query = args.query or '哪个国家的客户总消费最高？金额是多少？顺便列出消费前3名的客户'


# ===== 1. Schema 内省：让模型"看得见"表结构 =====
def get_schema(db_path: str) -> str:
    """生成紧凑的 DDL 描述：表名 + 列名/类型/主键"""
    # read-only 模式打开，从连接层面杜绝写操作
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    cur = conn.cursor()
    tables = [r[0] for r in cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    lines = []
    for t in tables:
        cols = cur.execute(f"PRAGMA table_info('{t}')").fetchall()
        col_desc = ", ".join(
            f"{c[1]} {c[2]}{' PK' if c[5] else ''}" for c in cols)
        count = cur.execute(f"SELECT COUNT(*) FROM '{t}'").fetchone()[0]
        lines.append(f"{t}({col_desc})  -- {count}行")
    conn.close()
    return "\n".join(lines)


# ===== 2. 工具定义与执行 =====
TOOLS = [{
    "type": "function",
    "function": {
        "name": "execute_sql",
        "description": "在当前 SQLite 数据库上执行只读 SQL 查询并返回结果。SQL 语法错误时会返回错误信息，可修正后重试。",
        "parameters": {
            "type": "object",
            "properties": {
                "sql": {"type": "string", "description": "要执行的 SELECT 语句"}
            },
            "required": ["sql"]
        }
    }
}]


def execute_sql(sql: str) -> str:
    """只读执行 SQL，返回格式化结果或错误信息（错误回传给模型以实现自修复）"""
    s = sql.strip().lower()
    if not (s.startswith("select") or s.startswith("with")):
        return "错误：出于安全考虑只允许 SELECT/WITH 查询"
    try:
        with closing(sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)) as conn:
            cur = conn.execute(sql)
            rows = cur.fetchmany(21)
            columns = [d[0] for d in cur.description] if cur.description else []
        result = {"truncated": len(rows) > 20, "columns": columns, "rows": rows[:20],
                  "row_count_returned": min(len(rows), 20)}
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return f"SQL 执行错误: {e}。请检查表名/列名是否正确，修正后重试。"


# ===== 3. Agent 循环：决策 → 执行 → 回填 → 再决策 =====
def stream_chat(messages):
    """流式接收一轮模型输出，累积成一条完整的 assistant 消息。

    流式要点：content 片段逐字打印（最终回答打字机效果）；
    tool_calls 片段按 index 归位——首个片段携带 id 与函数名，
    后续片段只是 arguments 的文本碎片，逐个拼接。
    """
    stream = client.chat.completions.create(
        model=args.model, messages=messages, tools=TOOLS, temperature=0.1, stream=True)
    content_parts = []
    tool_calls = {}  # index -> 累积中的工具调用
    answer_started = False

    for chunk in stream:
        delta = chunk.choices[0].delta if chunk.choices else None
        if delta is None:
            continue
        if delta.content:
            if not answer_started:  # 首个片段到达才打标签，避免工具轮日志接在标签后
                print(f"{GRAY}[最终回答]{RESET}")
                answer_started = True
            print(delta.content, end="", flush=True)
            content_parts.append(delta.content)
        for tc in delta.tool_calls or []:
            acc = tool_calls.setdefault(tc.index, {"id": "", "function": {"name": "", "arguments": ""}})
            if tc.id:
                acc["id"] = tc.id
            if tc.function and tc.function.name:
                acc["function"]["name"] = tc.function.name
            if tc.function and tc.function.arguments:
                acc["function"]["arguments"] += tc.function.arguments

    if answer_started:  # 流式回答结束补个换行
        print()
    return {
        "content": "".join(content_parts),
        "tool_calls": [dict(tool_calls[i], type="function") for i in sorted(tool_calls)] or None,
    }


def run(query: str, schema: str, max_rounds: int = 5):
    messages = [
        {"role": "system", "content": f"""你是数据分析师，负责把用户的自然语言问题转换为 SQL 查询。{context}
数据库 Schema（表名(列名 类型[ PK])）：
{schema}

工作方式：使用 execute_sql 工具执行查询；拿到结果后用中文总结回答用户问题。
每次最多返回 20 行，truncated 为 true 时请说明截断。统计时直接在 SQL 中聚合。
如果 SQL 报错，根据错误信息修正后重试。不要编造数据。"""},
        {"role": "user", "content": query},
    ]

    for round_no in range(1, max_rounds + 1):
        print(f"\n{GRAY}── 第 {round_no} 轮 ──{RESET}")
        msg = stream_chat(messages)

        if not msg["tool_calls"]:
            return msg["content"]  # 最终回答已在 stream_chat 内逐字流式打印

        # 把 assistant 的工具调用消息追加回历史（保持消息序列合法）
        messages.append({"role": "assistant", "content": msg["content"],
                         "tool_calls": msg["tool_calls"]})

        for tc in msg["tool_calls"]:
            sql = json.loads(tc["function"]["arguments"])["sql"]
            print(f"{GRAY}[执行 SQL] {sql}{RESET}")
            result = execute_sql(sql)
            print(f"{GRAY}[查询结果] {result[:300]}{'...' if len(result) > 300 else ''}{RESET}")
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": result})

    raise RuntimeError(f"超过 {max_rounds} 轮仍未得到最终回答")


if __name__ == "__main__":
    schema = get_schema(args.db)
    print(f"{GRAY}[Schema 内省结果]{RESET}")
    print(f"{GRAY}{schema}{RESET}")
    print(f"\n{GRAY}[用户问题] {args.query}{RESET}")
    if args.offline:
        sql = (Path(SCRIPT_DIR) / "telecom_demo" / "replay.sql").read_text(encoding="utf-8")
        sql = "\n".join(line for line in sql.splitlines() if not line.startswith("--"))
        print(f"[参考 SQL，未调用模型]\n{sql}")
        result = execute_sql(sql)
        if result.startswith(("SQL 执行错误", "错误")):
            parser.exit(1, result)
        print(result)
    else:
        client = OpenAI(api_key=args.api_key or os.getenv("API_KEY"), base_url=args.base_url)
        run(args.query, schema)
