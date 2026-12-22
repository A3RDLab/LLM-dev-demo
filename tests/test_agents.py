"""python -m unittest tests.test_agents  # 使用本地工具和模拟模型"""
import json
from importlib import import_module
import unittest
from unittest.mock import Mock, patch

from langgraph.types import Command
from openai.types.chat import ChatCompletionMessage

from data.domain import DEFAULT_CASE, decide, get_case, reference_intake
from function_call_and_agent_demo.broadband_tools import TOOLS
from function_call_and_agent_demo.langgraph_demo import langgraph_agent_scaffold as scaffold

native = import_module("function_call_and_agent_demo.demo-agent-with-tools-arg")
build_graph = scaffold.build_graph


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
        result = native.run_agent(DEFAULT_CASE)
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
        result = native.run_agent(DEFAULT_CASE, client, "mock")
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
            self.assertEqual(native.execute(call, DEFAULT_CASE)["code"], code)

    def test_no_draft_without_evidence(self):
        client = Mock()
        client.chat.completions.create.return_value = response(content="已经派单")
        with self.assertRaisesRegex(RuntimeError, "缺少"):
            native.run_agent(DEFAULT_CASE, client, "mock")

    def test_manual_bypasses_llm_and_review(self):
        client = Mock()
        graph = build_graph(client)
        for case_id in ("SZ-004", "SZ-006"):
            state = graph.invoke({"case_id": case_id}, {"configurable": {"thread_id": case_id}})
            self.assertNotIn("__interrupt__", state)
            self.assertIn("转人工", state["status"])
        client.bind_tools.assert_not_called()
        client.invoke.assert_not_called()

    def test_review_uses_upstream_intake(self):
        # 学员漏提取「有线正常」时，不能照搬参考样例的家庭网络排查建议。
        intake = {**reference_intake("SZ-003"), "wired_ok": None, "source": "model"}
        self.assertEqual(decide("SZ-003")["action"], "WIFI_GUIDE")
        state = build_graph().invoke(
            {"case_id": "SZ-003", "intake": intake}, {"configurable": {"thread_id": "case3"}},
        )
        self.assertEqual(state["decision"]["action"], "FIELD_REVIEW")
        self.assertEqual(state["decision"]["evidence"]["intake"], intake)

    def test_review_includes_full_transcript(self):
        case = get_case(DEFAULT_CASE)
        pending = build_graph().invoke(
            {"case_id": DEFAULT_CASE}, {"configurable": {"thread_id": "review"}},
        )
        proposal = pending["__interrupt__"][0].value
        self.assertEqual(proposal["received_at"], case["received_at"])
        self.assertEqual(proposal["transcript"], case["transcript"])

    def test_reused_thread_clears_old_evidence_and_approval(self):
        model = scaffold.replay(DEFAULT_CASE)
        model.responses.append(scaffold.AIMessage(content="上一单的待审话术"))
        graph = build_graph(model)
        config = {"configurable": {"thread_id": "same-seat"}}
        graph.invoke({"case_id": DEFAULT_CASE, "intake": reference_intake(DEFAULT_CASE)}, config)
        approved = graph.invoke(Command(resume="approve"), config)
        self.assertEqual(approved["review"], "approve")
        self.assertTrue(approved["draft"])

        refused = graph.invoke({"case_id": "SZ-004"}, config)
        self.assertNotIn("__interrupt__", refused)
        self.assertEqual(refused["decision"], decide("SZ-004"))
        for key in ("evidence", "draft", "review", "intake", "current_case"):
            self.assertFalse(refused.get(key), key)

    def test_reused_thread_does_not_reuse_intake(self):
        graph = build_graph()
        config = {"configurable": {"thread_id": "same-seat"}}
        graph.invoke({"case_id": DEFAULT_CASE, "intake": reference_intake(DEFAULT_CASE)}, config)
        graph.invoke(Command(resume="reject"), config)
        pending = graph.invoke({"case_id": "SZ-002"}, config)
        self.assertEqual(pending["decision"], decide("SZ-002"))
        self.assertIsNone(pending.get("review"))

    def test_resume_does_not_repeat_assessment(self):
        graph = build_graph()
        for verdict, label in [("approve", "通过"), ("reject", "驳回")]:
            config = {"configurable": {"thread_id": verdict}}
            with patch.object(scaffold, "assess", wraps=scaffold.assess) as assess:
                pending = graph.invoke({"case_id": DEFAULT_CASE}, config)
                proposal = pending["__interrupt__"][0].value["decision"]
                self.assertEqual(proposal["action"], "GROUP_REVIEW")
                result = graph.invoke(Command(resume=verdict), config)
                self.assertEqual(result["decision"], proposal)
                self.assertIn(label, result["status"])
                assess.assert_called_once()

    def test_compare_graphs(self):
        state = build_graph(compare=True).invoke(
            {"case_id": DEFAULT_CASE}, {"configurable": {"thread_id": "compare"}},
        )
        self.assertEqual(state["decision"], decide(DEFAULT_CASE))

    def test_tool_node_rejects_wrong_case(self):
        for tool in scaffold.make_tools("SZ-001"):
            result = tool.invoke({"case_id": "SZ-002"})
            self.assertEqual(result["code"], 403)
