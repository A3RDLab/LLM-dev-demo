"""python -m unittest telecom_demo.test_agents  # 使用本地工具和模拟模型"""
import json
import unittest
from unittest.mock import Mock, patch

from langgraph.types import Command
from openai.types.chat import ChatCompletionMessage

from .agent import TOOLS, execute, run_agent
from .domain import DEFAULT_CASE, decide, reference_intake
from .graph import build_graph


def response(*names, content=None):
    calls = [
        {"id": name, "type": "function", "function": {
            "name": name, "arguments": json.dumps({"case_id": DEFAULT_CASE}),
        }}
        for name in names
    ]
    message = ChatCompletionMessage(role="assistant", content=content, tool_calls=calls or None)
    return Mock(choices=[Mock(message=message)])


class AgentTests(unittest.TestCase):
    def test_offline_replay(self):
        result = run_agent(DEFAULT_CASE)
        self.assertEqual(result["decision"], decide(DEFAULT_CASE))
        self.assertEqual(result["draft"], "")

    def test_all_calls_paired_before_draft(self):
        client = Mock()
        complete = client.chat.completions.create
        complete.side_effect = [
            response("lookup_access"),
            response("lookup_order", "lookup_outage"),
            response(content="请人工复核。"),
        ]
        result = run_agent(DEFAULT_CASE, client, "mock")
        self.assertEqual(result["decision"], decide(DEFAULT_CASE))
        self.assertEqual(result["draft"], "请人工复核。")
        final = complete.call_args.kwargs
        self.assertNotIn("tools", final)
        ids = [m["tool_call_id"] for m in final["messages"]
               if isinstance(m, dict) and m["role"] == "tool"]
        self.assertCountEqual(ids, list(TOOLS))

    def test_bad_arguments_and_unknown_tools(self):
        for name, arguments, code in [
            ("lookup_access", '{"case_id":"OTHER"}', 403),
            ("lookup_access", "{", 400),
            ("dispatch", "{}", 400),
        ]:
            call = Mock(arguments=arguments)
            call.name = name
            self.assertEqual(execute(call, DEFAULT_CASE)["code"], code)

    def test_no_draft_without_evidence(self):
        client = Mock()
        client.chat.completions.create.return_value = response(content="已经派单")
        with self.assertRaisesRegex(RuntimeError, "缺少"):
            run_agent(DEFAULT_CASE, client, "mock")

    def test_manual_bypasses_llm_and_review(self):
        client = Mock()
        graph = build_graph(client, "mock")
        for case_id in ("SZ-004", "SZ-006"):
            state = graph.invoke({"case_id": case_id}, {"configurable": {"thread_id": case_id}})
            self.assertNotIn("__interrupt__", state)
            self.assertIn("转人工", state["status"])
        client.chat.completions.create.assert_not_called()

    def test_review_uses_upstream_intake(self):
        # 学员漏提取「有线正常」时，不能照搬参考样例的家庭网络排查建议。
        intake = {**reference_intake("SZ-003"), "wired_ok": None, "source": "model"}
        self.assertEqual(decide("SZ-003")["action"], "WIFI_GUIDE")
        state = build_graph().invoke(
            {"case_id": "SZ-003", "intake": intake}, {"configurable": {"thread_id": "case3"}},
        )
        self.assertEqual(state["decision"]["action"], "FIELD_REVIEW")
        self.assertEqual(state["decision"]["evidence"]["intake"], intake)

    def test_resume_does_not_repeat_assessment(self):
        graph = build_graph()
        for verdict, label in [("approve", "通过"), ("reject", "驳回")]:
            config = {"configurable": {"thread_id": verdict}}
            with patch("telecom_demo.graph.decide", wraps=decide) as assess:
                pending = graph.invoke({"case_id": DEFAULT_CASE}, config)
                proposal = pending["__interrupt__"][0].value["decision"]
                self.assertEqual(proposal["action"], "GROUP_REVIEW")
                result = graph.invoke(Command(resume=verdict), config)
                self.assertEqual(result["decision"], proposal)
                self.assertIn(label, result["status"])
                assess.assert_called_once()
