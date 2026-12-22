"""只用课堂数据验证交接包，不需要真实审批文件或在线模型。"""
import sys
import unittest
from copy import deepcopy
from pathlib import Path

from agent_harness_demo import validate_handoff

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from data.dataset import read_csv
from data.export import case_packet


def simulated_packet(case_id):
    return dict(case_packet(case_id), review="approve", draft="")


class HandoffTests(unittest.TestCase):
    def test_all_cases(self):
        for row in read_csv("reference"):
            case_id = row["case_id"]
            packet = simulated_packet(case_id)
            with self.subTest(case_id=case_id):
                if row["expected_action"] == "MANUAL":
                    with self.assertRaises(ValueError):
                        validate_handoff(packet, case_id)
                else:
                    # 无在途单、无回访时，完整包中对应的空列表也可以交接。
                    validate_handoff(packet, case_id)

    def test_missing_fields(self):
        with self.assertRaises(ValueError):
            validate_handoff({"case": {"case_id": "SZ-001"}, "review": "approve"}, "SZ-001")
        sample = simulated_packet("SZ-001")
        for path in [("case", "received_at"), ("review",), ("decision",), ("sop_text",),
                     ("decision", "action"), ("decision", "sop"), ("decision", "evidence"),
                     ("decision", "evidence", "access", "pon_id"),
                     ("decision", "evidence", "outage", "households"),
                     ("decision", "evidence", "open_orders", 0, "order_id"),
                     ("callbacks",), ("callbacks", 0, "outcome")]:
            packet = deepcopy(sample)
            parent = packet
            for field in path[:-1]:
                parent = parent[field]
            del parent[path[-1]]
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate_handoff(packet, "SZ-001")

    def test_mismatch_and_rejection(self):
        packet = simulated_packet("SZ-001")
        with self.assertRaises(ValueError):
            validate_handoff(packet, "SZ-002")
        with self.assertRaises(ValueError):
            validate_handoff(dict(packet, review="reject"), "SZ-001")
        packet["decision"]["evidence"]["intake"]["case_id"] = "SZ-002"
        with self.assertRaises(ValueError):
            validate_handoff(packet, "SZ-001")


if __name__ == "__main__":
    unittest.main()
