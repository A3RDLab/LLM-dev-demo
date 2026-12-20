"""实验 6 · 同一组报障查询，从进程内函数变为 MCP 工具。

python -m telecom_demo.mcp_demo --case SZ-001           # stdio 自测，无需模型
python -m telecom_demo.mcp_demo --case SZ-001 --serve   # 供原 MCP Agent 连接
"""
import argparse
import asyncio
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import FastMCP

from .agent import TOOLS
from .domain import DEFAULT_CASE, get_case

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def make_server(allowed_case):
    server = FastMCP("suzhou-broadband", host="127.0.0.1", port=8000, log_level="WARNING")

    def restrict(function):
        def query(case_id: str) -> dict:
            # 服务端独立校验。客户端换了工单号，也不能跨单查询。
            if case_id != allowed_case:
                return {"code": 403, "message": "只允许查询当前报障"}
            return function(case_id)
        return query

    for name, (function, description) in TOOLS.items():
        server.add_tool(restrict(function), name=name, description=f"{description} 仅限 {allowed_case}。")
    return server


@asynccontextmanager
async def stdio_session(case_id):
    # 子进程在标准输入输出上交换 MCP 消息，不占 TCP 端口。
    params = StdioServerParameters(
        command=sys.executable, cwd=ROOT,
        args=["-m", "telecom_demo.mcp_demo", "--stdio", "--case", case_id],
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            info = await session.initialize()
            print(f"[握手] {info.serverInfo.name}，协议版本 {info.protocolVersion}")
            yield session


async def self_check(case_id):
    async with stdio_session(case_id) as session:
        names = [tool.name for tool in (await session.list_tools()).tools]
        print("[工具清单]", ", ".join(names))
        if set(names) != set(TOOLS):
            raise RuntimeError("服务端与实验 4 的工具清单不一致")
        for name in names:
            reply = await session.call_tool(name, {"case_id": case_id})
            if reply.isError:
                raise RuntimeError(f"{name} 调用失败，{reply.content}")
            value = json.loads(reply.content[0].text)
            function, _ = TOOLS[name]
            if value != function(case_id):
                raise RuntimeError(f"{name} 与本地查询结果不一致")
            print(f"[{name}] {json.dumps(value, ensure_ascii=False)}")
    print(f"[{case_id}] 三项 MCP 返回值均与本地查询一致。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="家宽报障 MCP 工具。默认自测，无需模型。")
    parser.add_argument("--case", default=DEFAULT_CASE, help="仅允许查询此报障编号")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--serve", action="store_true", help="启动 http://127.0.0.1:8000/mcp")
    mode.add_argument("--stdio", action="store_true", help="作为 stdio 服务端运行")
    args = parser.parse_args()
    try:
        get_case(args.case)
    except ValueError as error:
        parser.error(str(error))
    if args.serve or args.stdio:
        if args.serve:
            print(f"正在启动 http://127.0.0.1:8000/mcp，仅查询 {args.case}。按 Ctrl+C 停止。", flush=True)
        make_server(args.case).run(transport="streamable-http" if args.serve else "stdio")
    else:
        asyncio.run(self_check(args.case))
