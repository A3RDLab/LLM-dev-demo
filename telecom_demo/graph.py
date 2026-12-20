"""实验 5 · LangGraph 人审。默认本地演练，加 --llm 复用实验 4 的模型取证。

python -m telecom_demo.graph --case SZ-001
python -m telecom_demo.graph --case SZ-001 --review approve
"""
import argparse
import json
from pathlib import Path
from typing import TypedDict

from dotenv import load_dotenv
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .agent import add_common_args, make_client, read_intake, run_agent
from .domain import decide

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


class State(TypedDict, total=False):
    case_id: str
    intake: dict | None
    decision: dict
    draft: str
    review: str
    status: str


def human_review(state):
    # resume 会从本节点开头重新执行。把模型取证放在上游，避免重复调用。
    verdict = interrupt({
        "case_id": state["case_id"],
        "decision": state["decision"],
        "draft": state["draft"],
    })
    if verdict not in ("approve", "reject"):
        raise ValueError("仅接受 approve 或 reject")
    return {"review": verdict}


def build_graph(client=None, model=None):
    def assess(state):
        case_id, intake = state["case_id"], state.get("intake")
        if client is not None:
            return run_agent(case_id, client, model, intake)
        return {"decision": decide(case_id, intake=intake), "draft": ""}

    graph = StateGraph(State)
    graph.add_node("assess", assess)
    graph.add_node("manual", lambda state: {"status": "转人工核验，停止自动处理"})
    graph.add_node("review_gate", human_review)
    graph.add_node("approve", lambda state: {"status": "模拟审核通过，仅保留处理建议"})
    graph.add_node("reject", lambda state: {"status": "模拟驳回，退回坐席补充证据"})

    graph.add_edge(START, "assess")
    graph.add_conditional_edges(
        "assess", lambda state: state["decision"]["action"] == "MANUAL",
        {True: "manual", False: "review_gate"},
    )
    graph.add_conditional_edges("review_gate", lambda state: state["review"], ["approve", "reject"])
    for node in ("manual", "approve", "reject"):
        graph.add_edge(node, END)
    return graph.compile(checkpointer=InMemorySaver())


def run(args):
    graph = build_graph(make_client(args) if args.llm else None, args.model)
    config = {"configurable": {"thread_id": args.case}}
    state = graph.invoke({"case_id": args.case, "intake": read_intake(args)}, config)
    if args.handoff:
        from .export import HARNESS, write_handoff
        previous = HARNESS / "data" / "telecom" / f"{args.case}.json"
        if previous.is_file():
            print("已有上轮交接文件。本次审批通过后才会更新，未更新时请勿作为本轮材料。")
    if "__interrupt__" in state:
        print("[待审] 请核对证据、建议和话术。空话术表示未启用模型。")
        print(json.dumps(state["__interrupt__"][0].value, ensure_ascii=False, indent=2))
        if args.review is None:
            print("本次演练暂停。重跑时加 --review approve 或 --review reject 模拟恢复。")
            return
        review = args.review
        if review == "ask":
            review = input("审批结果 [approve / reject] > ").strip()
        state = graph.invoke(Command(resume=review), config)
    else:
        print(json.dumps(state["decision"], ensure_ascii=False, indent=2))
    print(f"[{args.case}] {state['status']}。未发送消息、未派单。")
    if args.handoff:
        if state.get("review") == "approve":
            print(f"模拟交接材料（含事后回访）已写入 {write_handoff(state)}")
        else:
            print("本次未通过审批，不写入交接材料。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="模拟人审。每次启动独立演练，检查点仅保留在内存中。")
    add_common_args(parser)
    parser.add_argument("--llm", action="store_true", help="启用实验 4 在线取证及话术生成")
    parser.add_argument("--review", choices=["ask", "approve", "reject"], help="ask 现场输入，也可预设审批结果")
    parser.add_argument("--handoff", action="store_true", help="模拟审批通过后写入 Harness 本地交接材料")
    args = parser.parse_args()
    try:
        run(args)
    except (ValueError, FileNotFoundError, RuntimeError) as exc:
        parser.error(str(exc))
