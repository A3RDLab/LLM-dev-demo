"""复现第十轮仍在收集结果时丢失总结的问题，无需 Docker 或模型。"""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import app


def response(content="", calls=None):
    message = SimpleNamespace(content=content, tool_calls=calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class SummaryTests(unittest.TestCase):
    def exercise(self, final):
        client = MagicMock()
        complete = client.chat.completions.create
        tool = SimpleNamespace(name="run_code", arguments='{"lang":"python","code":"print(1)"}')
        complete.side_effect = [
            response(calls=[SimpleNamespace(function=tool, id=str(i))]) for i in range(10)
        ] + [final]
        with (
            patch.object(app, "st"),
            patch.object(app, "get_client", return_value=client),
            patch.object(app, "copy_file_to_sandbox", return_value="ok"),
            patch.object(app, "run_code", side_effect=[f"result{i}" for i in range(10)]) as run,
            patch.object(app, "log_model_request"),
            patch.object(app, "log_model_response"),
            patch.object(app, "log_tool_result"),
        ):
            try:
                return app.run_agent("写周报", str(app.classroom_workbook()), SimpleNamespace(model="mock"))
            finally:
                self.assertEqual(run.call_count, 10)
                self.assertEqual(complete.call_count, 11)
                for call in complete.call_args_list[:-1]:
                    self.assertIn("tools", call.kwargs)
                last = complete.call_args.kwargs
                self.assertNotIn("tools", last)
                self.assertNotIn("tool_choice", last)
                evidence = [m for m in last["messages"] if isinstance(m, dict) and m.get("role") == "tool"]
                self.assertEqual([m["content"] for m in evidence], [f"result{i}" for i in range(10)])

    def test_last_tool_result_reaches_summary(self):
        self.assertEqual(self.exercise(response("周报已汇总")), "周报已汇总")

    def test_no_eleventh_tool_round(self):
        with self.assertRaises(app.SummaryError):
            self.exercise(response(calls=[SimpleNamespace(id="extra")]))

    def test_final_request_missing_content(self):
        with self.assertRaises(app.SummaryError):
            self.exercise(response())


if __name__ == "__main__":
    unittest.main()
