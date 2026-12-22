"""
Text2SQL 示例：自然语言查询数据库
====================================
演示现代 Text2SQL 的轻量主流路线（无需 Vanna 训练）：

    1. 自动内省数据库 schema（DDL）注入系统提示词——模型"看得见"表结构
    2. 模型以原生 function calling 发起 execute_sql 工具调用
    3. 工具执行 SQL 并回填结果；SQL 报错时把错误信息回传，模型自我修复重试
    4. 模型基于查询结果用自然语言回答

数据库：用家宽实验共享数据生成的 SQLite 练习库。仅允许只读 SELECT/WITH。

用法：
    python text2sql_demo.py
    python text2sql_demo.py --offline
    python text2sql_demo.py --query "按日统计已核验且能定位端口的报障次数和去重户数"
"""

import os
import json
import sqlite3
import argparse
from contextlib import closing
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from data.dataset import DATA, DB
from data.export import write_database

load_dotenv(Path(__file__).resolve().parent / ".env")

QUESTION = "SZ-001 受理时，同一 PON 端口近 30 分钟有几次有效报障，涉及几户？"
CONTEXT = """这是家宽教学数据。calls 为报障来话，access 是账号与端口的映射，按 account 关联。
有效报障须 verified=1 且能关联到接入映射，要求 trim(pon_id) <> ''。按 account 去重统计户数，用 pon_id 区分端口。
以指定来话的 received_at 为统计时点，时间窗口包含两端。活动告警与在途维修单采用左闭右开区间，
结束时间为空表示尚未结束。callbacks 是事后回访，不能作为受理时的证据。
只有 public_stats 是公开统计（万户），按 scope 和 metric 区分口径。其他表均为合成样本。"""
GRAY = "\033[90m"
RESET = "\033[0m"


def readonly(db_path):
    return sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)


# ===== 1. Schema 内省：让模型"看得见"表结构 =====
def get_schema(db_path: str) -> str:
    """生成紧凑的 DDL 描述：表名 + 列名/类型/主键"""
    # read-only 模式打开，从连接层面杜绝写操作
    conn = readonly(db_path)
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


def execute_sql(sql: str, db_path=DB) -> str:
    """只读执行 SQL，返回格式化结果或错误信息（错误回传给模型以实现自修复）"""
    s = sql.strip().lower()
    if not (s.startswith("select") or s.startswith("with")):
        return "错误：出于安全考虑只允许 SELECT/WITH 查询"
    try:
        with closing(readonly(db_path)) as conn:
            cur = conn.execute(sql)
            rows = cur.fetchmany(21)
            columns = [d[0] for d in cur.description] if cur.description else []
        result = {"truncated": len(rows) > 20, "columns": columns, "rows": rows[:20],
                  "row_count_returned": min(len(rows), 20)}
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return f"SQL 执行错误: {e}。请检查表名/列名是否正确，修正后重试。"


# ===== 3. Agent 循环：决策 → 执行 → 回填 → 再决策 =====
def stream_chat(client, model, messages):
    """流式接收一轮模型输出，累积成一条完整的 assistant 消息。

    流式要点：content 片段逐字打印（最终回答打字机效果）；
    tool_calls 片段按 index 归位——首个片段携带 id 与函数名，
    后续片段只是 arguments 的文本碎片，逐个拼接。
    """
    stream = client.chat.completions.create(
        model=model, messages=messages, tools=TOOLS, temperature=0.1, stream=True)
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


def run(client, model, query: str, schema: str, db_path=DB, max_rounds: int = 5):
    messages = [
        {"role": "system", "content": f"""你是数据分析师，负责把用户的自然语言问题转换为 SQL 查询。{CONTEXT}
数据库 Schema（表名(列名 类型[ PK])）：
{schema}

工作方式：使用 execute_sql 工具执行查询；拿到结果后用中文总结回答用户问题。
每次最多返回 20 行，truncated 为 true 时请说明截断。统计时直接在 SQL 中聚合。
如果 SQL 报错，根据错误信息修正后重试。不要编造数据。"""},
        {"role": "user", "content": query},
    ]

    for round_no in range(1, max_rounds + 1):
        print(f"\n{GRAY}── 第 {round_no} 轮 ──{RESET}")
        msg = stream_chat(client, model, messages)

        if not msg["tool_calls"]:
            return msg["content"]  # 最终回答已在 stream_chat 内逐字流式打印

        # 把 assistant 的工具调用消息追加回历史（保持消息序列合法）
        messages.append({"role": "assistant", "content": msg["content"],
                         "tool_calls": msg["tool_calls"]})

        for tc in msg["tool_calls"]:
            sql = json.loads(tc["function"]["arguments"])["sql"]
            print(f"{GRAY}[执行 SQL] {sql}{RESET}")
            result = execute_sql(sql, db_path)
            print(f"{GRAY}[查询结果] {result[:300]}{'...' if len(result) > 300 else ''}{RESET}")
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": result})

    raise RuntimeError(f"超过 {max_rounds} 轮仍未得到最终回答")


def main():
    parser = argparse.ArgumentParser(description="家宽报障 Text2SQL")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--query", default=QUESTION, help="自然语言问题")
    mode.add_argument("--offline", action="store_true", help="只执行 SZ-001 的参考 SQL")
    parser.add_argument("--db", type=Path, default=DB, help="同结构的 SQLite 练习库路径")
    parser.add_argument("--model", default=os.getenv("MODEL", "Pro/deepseek-ai/DeepSeek-V3"))
    parser.add_argument("--api_key", default=os.getenv("API_KEY"))
    parser.add_argument("--base_url", default=os.getenv("API_BASE", "https://api.siliconflow.cn/v1"))
    args = parser.parse_args()
    if not args.offline and not args.api_key:
        parser.error("请在根目录 .env 配置 API_KEY，或用 --offline 查看参考查询")
    if args.db == DB and not DB.exists():
        DB.parent.mkdir(exist_ok=True)
        write_database(DB)
    if not args.db.is_file():
        parser.error(f"找不到练习库 {args.db}")
    schema = get_schema(args.db)
    print(f"{GRAY}[Schema 内省结果]\n{schema}{RESET}")
    print(f"\n{GRAY}[用户问题] {args.query}{RESET}")
    if args.offline:
        sql = (DATA / "replay.sql").read_text(encoding="utf-8")
        sql = "\n".join(line for line in sql.splitlines() if not line.startswith("--"))
        print(f"{GRAY}[参考 SQL，未调用模型]\n{sql}{RESET}")
        result = execute_sql(sql, args.db)
        if result.startswith(("SQL 执行错误", "错误")):
            parser.exit(1, result)
        print(result)
    else:
        client = OpenAI(api_key=args.api_key, base_url=args.base_url)
        run(client, args.model, args.query, schema, args.db)


if __name__ == "__main__":
    main()
