"""实验 6 · 家宽查询服务。默认 Streamable HTTP，加 --stdio 供子进程自测。"""
import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from data.domain import DEFAULT_CASE, get_case
from function_call_and_agent_demo.broadband_tools import TOOLS, restrict


def make_server(allowed_case):
    get_case(allowed_case)
    server = FastMCP("suzhou-broadband", host="127.0.0.1", port=8000, log_level="WARNING")
    for name, (function, description) in TOOLS.items():
        server.add_tool(restrict(function, allowed_case), name=name,
                        description=f"{description} 仅限 {allowed_case}。")
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="家宽报障 MCP 工具，仅监听本机。")
    parser.add_argument("--case", default=DEFAULT_CASE, help="仅允许查询此报障编号")
    parser.add_argument("--stdio", action="store_true", help="作为 stdio 服务端运行")
    args = parser.parse_args()
    try:
        server = make_server(args.case)
    except ValueError as error:
        parser.error(str(error))
    if not args.stdio:
        print(f"正在启动 http://127.0.0.1:8000/mcp，仅查询 {args.case}。按 Ctrl+C 停止。", flush=True)
    server.run(transport="stdio" if args.stdio else "streamable-http")
