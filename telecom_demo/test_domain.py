"""业务回归与实验间数据一致性。仅 Excel 导出测试需要子项目的 openpyxl。"""
import importlib.util
import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from .dataset import read_csv
from .domain import decide, get_case, lookup_access, lookup_order, lookup_outage, reference_intake, snapshot
from .export import TABLES, case_packet, write_classroom, write_database, write_excel, write_handoff
from .intake import Intake, validate


class DomainTests(unittest.TestCase):
    def test_labeled_cases(self):
        labels = read_csv("reference")
        self.assertEqual(len(labels), 16)
        for label in labels:
            case_id = label["case_id"]
            with self.subTest(case=case_id):
                record = Intake(**reference_intake(case_id), source="reference")
                facts = validate(record, get_case(case_id))
                self.assertEqual(decide(case_id, facts)["action"], label["expected_action"])

    def test_denied_calls_do_not_disclose_access_or_orders(self):
        for case, code in (("SZ-004", 403), ("SZ-006", 404)):
            for fn in (lookup_access, lookup_order, lookup_outage):
                result = fn(case)
                self.assertEqual(set(result), {"code", "message"})
                self.assertEqual(result["code"], code)
            self.assertEqual(decide(case)["evidence"], {})
        with self.assertRaises(ValueError):
            get_case("SZ-999")

    def test_snapshot_boundary_and_priority(self):
        # 19:40 恰好纳入；19:39、20:11、未核验和同小区异端口均排除。
        ev = decide("SZ-001")["evidence"]
        outage = ev["outage"]
        self.assertEqual((outage["calls"], outage["households"]), (4, 3))
        self.assertEqual([a["alarm_id"] for a in outage["active_alarms"]], ["AL-071"])
        self.assertEqual([o["order_id"] for o in ev["open_orders"]], ["WO-501"])
        self.assertNotIn("cleared_at", outage["active_alarms"][0])
        self.assertNotIn("closed_at", ev["open_orders"][0])
        self.assertEqual(decide("SZ-001")["action"], "GROUP_REVIEW")
        self.assertEqual(lookup_outage("SZ-012")["active_alarms"], [])  # 恰好已清除
        self.assertEqual(lookup_outage("SZ-008")["active_alarms"], [])  # 告警尚未出现
        self.assertEqual(lookup_order("SZ-005")["open_orders"], [])  # 未来的单不能用于催办
        self.assertEqual(lookup_order("SZ-003")["open_orders"], [])  # 既往办结单

    def test_three_calls_are_not_three_accounts(self):
        outage = lookup_outage("SZ-016")
        self.assertEqual((outage["calls"], outage["households"]), (3, 2))
        self.assertTrue(outage["active_alarms"])
        self.assertEqual(decide("SZ-016")["action"], "FOLLOW_UP")

    def test_only_approved_handoff_contains_later_callbacks(self):
        state = {"case_id": "SZ-001", "decision": decide("SZ-001"), "draft": "模拟话术"}
        self.assertNotIn("20:52", str(state))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for review in (None, "reject"):
                with self.assertRaises(ValueError):
                    write_handoff(dict(state, review=review), root)
            self.assertFalse(list(root.iterdir()))
            path = write_handoff(dict(state, review="approve"), root)
            packet = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(packet["decision"], state["decision"])
            self.assertEqual([row["outcome"] for row in packet["callbacks"]], ["未恢复", "确认恢复"])

    def test_sql_and_projection(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.sqlite"
            write_database(path)
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                sql = Path(__file__).with_name("replay.sql").read_text(encoding="utf-8")
                self.assertEqual(db.execute(sql).fetchall(), [("SIP-OLT01/1/7", 4, 3)])
                self.assertEqual(db.execute("SELECT count(*), sum(speed_mbps>=1000) FROM access").fetchone(),
                                 (1000, 356))
                counts = db.execute("SELECT count(*), count(DISTINCT account) FROM calls "
                                    "JOIN access USING(account) WHERE verified=1").fetchone()
                self.assertEqual(counts, (230, 184))
            output = Path(tmp) / "classroom.html"
            packet = case_packet("SZ-001")
            packet["case"]["transcript"] = "用户：</script><script>alert(1)</script>"
            write_classroom([packet], output)
            html = output.read_text(encoding="utf-8")
            self.assertNotIn("__TELECOM_DATA__", html)
            self.assertNotIn("</script><script>alert", html)
            self.assertIn("AL-071", html)

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "Excel 子项目选做")
    def test_workbook_matches_database(self):
        import openpyxl
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.xlsx"
            write_excel(path)
            with closing(openpyxl.load_workbook(path, read_only=True)) as book:
                self.assertEqual(book.sheetnames, list(TABLES))
                for table in TABLES:
                    cursor = snapshot().execute(f"SELECT * FROM {table}")
                    rows = list(book[table].values)
                    self.assertEqual(rows[0], tuple(col[0] for col in cursor.description))
                    self.assertEqual(rows[1:], [tuple(row) for row in cursor])
