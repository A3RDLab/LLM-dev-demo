"""苏州家宽报障课堂入口。无需模型，默认生成离线投屏页和 SQLite 练习库。"""
import argparse
from pathlib import Path

from dotenv import load_dotenv

from data.dataset import DB, OUTPUT, read_csv
from data.domain import DEFAULT_CASE, snapshot
from data.export import case_packet, write_classroom, write_database, write_excel

load_dotenv(Path(__file__).resolve().parent / ".env")


def check(packets):
    expected = {r["case_id"]: r["expected_action"] for r in read_csv("reference")}
    if expected.keys() != {p["case"]["case_id"] for p in packets}:
        raise ValueError("案例与参考集的编号不一致")
    mismatches = 0
    for packet in packets:
        case_id = packet["case"]["case_id"]
        action = packet["decision"]["action"]
        gold = expected[case_id]
        mismatches += action != gold
        print(f"{case_id}  {action:13}  " + ("✓" if action == gold else f"预期 {gold}"))
    print(f"规则回归 {len(packets)-mismatches}/{len(packets)} 符合标注（未评测大模型）")
    return mismatches == 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default=DEFAULT_CASE, help="复盘的来话编号")
    parser.add_argument("--check", action="store_true", help="对照固定标注回归所有课堂案例")
    parser.add_argument("--xlsx", action="store_true", help="用 Excel 子项目环境导出六张表")
    args = parser.parse_args()
    try:
        packet = case_packet(args.case)
    except (ValueError, FileNotFoundError) as exc:
        parser.error(str(exc))
    rows = snapshot().execute("SELECT case_id FROM calls WHERE case_id LIKE 'SZ-%' ORDER BY case_id")
    packets = [case_packet(row[0]) for row in rows]
    OUTPUT.mkdir(exist_ok=True)
    write_database(DB)
    write_classroom(packets, OUTPUT / "classroom.html")
    print("苏州家宽报障｜离线教学模拟 · 未派单、未通知客户")
    print(f"投屏页  {OUTPUT / 'classroom.html'}\n练习库  {DB}")
    if args.xlsx:
        try:
            write_excel(OUTPUT / "broadband.xlsx")
        except ImportError:
            parser.error("--xlsx 需 openpyxl，请在 excel-process 虚拟环境运行")
        print(f"分析表  {OUTPUT / 'broadband.xlsx'}")
    if args.check:
        if not check(packets):
            raise SystemExit(1)
        return

    case, decision = packet["case"], packet["decision"]
    print(f"\n{args.case}  {case['received_at']}  {case['channel']}\n{case['transcript']}")
    ev = decision["evidence"]
    if ev:
        outage = ev["outage"]
        alarms = ", ".join(a["alarm_id"] for a in outage["active_alarms"]) or "无"
        orders = ", ".join(o["order_id"] for o in ev["open_orders"]) or "无"
        print(f"\n受理时点  {ev['access']['pon_id']}  {outage['calls']} 次有效报障 / {outage['households']} 户"
              f"  活动告警 {alarms}  在途单 {orders}")
    print(f"分流建议  {decision['sop']}  {decision['action']}  {decision['reason']}")
    for callback in packet["callbacks"]:
        print(f"事后回访  {callback['contacted_at']}  {callback['outcome']}  {callback['note']}")


if __name__ == "__main__":
    main()
