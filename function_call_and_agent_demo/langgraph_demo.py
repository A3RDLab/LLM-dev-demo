"""家宽报障取证的逐步轨迹。并排观察手写 StateGraph 与预构建 Agent。"""
import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from data.domain import lookup_access
from function_call_and_agent_demo.broadband_tools import add_common_args
from function_call_and_agent_demo.langgraph_demo.langgraph_agent_scaffold import (
    build_prebuilt, build_tool_graph, evidence_from, make_model, make_tools, replay, task,
)


def trace(graph, request):
    # stream_mode="values" 每步都会带完整历史。只展示本步新增消息。
    seen = 0
    for state in graph.stream(request, {"recursion_limit": 12}, stream_mode="values"):
        messages = state["messages"]
        for message in messages[seen:]:
            message.pretty_print()
        seen = len(messages)
    return evidence_from(messages)


def compare(args):
    access = lookup_access(args.case)
    if "code" in access:
        print("转人工核验。", access["message"])
        return
    model = make_model(args)
    tools = make_tools(args.case)
    hand = build_tool_graph(model or replay(args.case), tools)
    prebuilt = build_prebuilt(model or replay(args.case), tools)
    print("手写工具循环（Mermaid）")
    print(hand.get_graph().draw_mermaid())
    print("=== 手写 StateGraph 逐步取证 ===")
    first = trace(hand, task(args.case, args.query))
    print("=== 预构建 Agent 逐步取证 ===")
    second = trace(prebuilt, task(args.case, args.query))
    if first != second:
        raise RuntimeError("两种图返回的证据不一致，请检查轨迹。")
    print("两种图的三项证据一致。分流与人审见 langgraph_demo/langgraph_agent_scaffold.py。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="逐步查看家宽报障 Agent 工具调用")
    add_common_args(parser, with_intake=False)
    parser.add_argument("--llm", action="store_true", help="用模型代替离线消息序列")
    args = parser.parse_args()
    try:
        compare(args)
    except (ValueError, RuntimeError) as exc:
        parser.error(str(exc))
