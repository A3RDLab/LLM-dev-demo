"""实验 6 · 家宽报障 MCP 客户端。默认 HTTP + 模型，--offline 做 stdio 自测。"""
import argparse
import asyncio
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage
from langchain_mcp_adapters.tools import load_mcp_tools
from langchain_openai import ChatOpenAI
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from data.domain import get_case, lookup_access
from function_call_and_agent_demo.broadband_tools import TOOLS, add_common_args
from function_call_and_agent_demo.langgraph_demo.langgraph_agent_scaffold import build_prebuilt


@asynccontextmanager
async def stdio_session(case_id):
    # 子进程在标准输入输出上交换 MCP 消息，不占 TCP 端口。
    params = StdioServerParameters(
        command=sys.executable, cwd=ROOT,
        args=[str(Path(__file__).with_name("mcp_server_demo.py")), "--stdio", "--case", case_id],
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            info = await session.initialize()
            print(f"[握手] {info.serverInfo.name}，协议版本 {info.protocolVersion}")
            yield session


async def call_query(session, name, case_id):
    reply = await session.call_tool(name, {"case_id": case_id})
    if reply.isError:
        raise RuntimeError(f"{name} 调用失败，{reply.content}")
    return json.loads(reply.content[0].text)


async def self_check(case_id):
    async with stdio_session(case_id) as session:
        names = [tool.name for tool in (await session.list_tools()).tools]
        print("[工具清单]", ", ".join(names))
        if set(names) != set(TOOLS):
            raise RuntimeError("服务端与实验 4 的工具清单不一致")
        for name in names:
            value = await call_query(session, name, case_id)
            function, _ = TOOLS[name]
            if value != function(case_id):
                raise RuntimeError(f"{name} 与本地查询结果不一致")
            print(f"[{name}] {json.dumps(value, ensure_ascii=False)}")
    print(f"[{case_id}] 三项 MCP 返回值均与本地查询一致。")


async def online(args):
    # 与 stdio 自测对照，这次让模型通过远端工具查询本次报障。
    access = lookup_access(args.case)
    if "code" in access:
        print(json.dumps(access, ensure_ascii=False))
        return
    if not args.api_key:
        raise ValueError("请配置根目录 .env 的 API_KEY，或加 --offline 做 stdio 自测。")
    async with streamablehttp_client(args.mcp_url) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await load_mcp_tools(session)
            print("已加载远端工具", [tool.name for tool in tools])
            if {tool.name for tool in tools} != set(TOOLS):
                raise RuntimeError("远端工具与本地家宽实验不一致，请检查 MCP 服务端。")
            # 先用客户端指定的编号查验。两端不一致时，不把服务端工具描述交给模型。
            remote = await call_query(session, "lookup_access", args.case)
            if remote != access:
                print(json.dumps({"code": 403, "message": "服务端未授权本次查询或接入信息不一致，请核对两端来话编号。"},
                                 ensure_ascii=False))
                return
            model = ChatOpenAI(model=args.model, api_key=args.api_key, base_url=args.base_url, temperature=0)
            agent = build_prebuilt(model, tools)
            result = await agent.ainvoke(
                {"messages": [HumanMessage(content=f"当前报障 {args.case}。{args.query}")]},
                config={"recursion_limit": 12},
            )
            for message in result["messages"]:
                message.pretty_print()
            print("仅供坐席核对证据，未派单、未发送消息。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="MCP 家宽报障取证")
    add_common_args(parser, with_intake=False)
    parser.add_argument("--mcp_url", default="http://127.0.0.1:8000/mcp", help="Streamable HTTP 服务端地址")
    parser.add_argument("--offline", action="store_true", help="自动启动 stdio 子进程，比对三项本地查询")
    args = parser.parse_args()
    try:
        get_case(args.case)
        asyncio.run(self_check(args.case) if args.offline else online(args))
    except (ValueError, RuntimeError) as exc:
        parser.error(str(exc))
