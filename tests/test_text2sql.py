"""使用真实练习库和模拟的流式响应，验证家宽问数与纠错。"""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

from data.dataset import DATA
from data.export import write_database
from text2sql_demo import QUESTION, execute_sql, get_schema, run


def event(**values):
    fields = {"content": None, "tool_calls": None, **values}
    return SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(**fields))])


def stream_query(call_id, query):
    arguments = json.dumps({"sql": query})
    start = SimpleNamespace(index=0, id=call_id, function=SimpleNamespace(
        name="execute_sql", arguments=arguments[:7]))
    end = SimpleNamespace(index=0, id=None, function=SimpleNamespace(
        name=None, arguments=arguments[7:]))
    return [event(tool_calls=[start]), event(tool_calls=[end])]


class Text2SQLTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "broadband.sqlite"
        write_database(self.db)

    def test_stream_repair_and_replay(self):
        model = Mock()
        complete = model.chat.completions.create
        reference = (DATA / "replay.sql").read_text(encoding="utf-8").split("\n", 1)[1]
        complete.side_effect = [
            stream_query("bad", "SELECT nonexistent FROM calls"),
            stream_query("fixed", reference),
            [event(content="收到结果")],
        ]
        schema = get_schema(self.db)
        self.assertIn("calls(", schema)
        self.assertEqual(run(model, "mock", QUESTION, schema, self.db), "收到结果")
        messages = complete.call_args.kwargs["messages"]
        self.assertIn("verified=1", messages[0]["content"])
        results = {m["tool_call_id"]: m["content"] for m in messages if m["role"] == "tool"}
        self.assertIn("nonexistent", results["bad"])
        self.assertEqual(json.loads(results["fixed"])["rows"], [["SIP-OLT01/1/7", 4, 3]])

    def test_readonly_limit_and_full_aggregation(self):
        page = json.loads(execute_sql("SELECT account FROM calls", self.db))
        self.assertTrue(page["truncated"])
        self.assertEqual(len(page["rows"]), 20)
        self.assertIn("错误", execute_sql("WITH t AS (SELECT 1) DELETE FROM calls", self.db))
        sql = "SELECT count(*), count(distinct account) FROM calls JOIN access USING(account) WHERE verified=1"
        totals = json.loads(execute_sql(sql, self.db))
        self.assertEqual(totals["rows"], [[230, 184]])
        self.assertFalse(totals["truncated"])
