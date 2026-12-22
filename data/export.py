"""把受理时点与事后回访分开，保证投屏页、数据库、分析表和交接材料可交叉核对。"""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .domain import decide, get_case, snapshot

HERE = Path(__file__).resolve().parent
KB = HERE.parent / "wiki_kb_agent_demo" / "knowledge_base"
HARNESS = HERE.parent / "function_call_and_agent_demo" / "agent_harness_demo"
TABLES = ("calls", "access", "alarms", "orders", "callbacks", "public_stats")


def case_packet(case_id, decision=None):
    if decision is None:
        decision = decide(case_id)
    sop = KB / (decision["sop"] + ".md")
    callbacks = snapshot().execute(
        "SELECT contacted_at, outcome, note FROM callbacks WHERE case_id=? ORDER BY contacted_at", (case_id,))
    return {"case": get_case(case_id), "decision": decision, "sop_text": sop.read_text(encoding="utf-8"),
            "callbacks": [dict(row) for row in callbacks] if decision["action"] != "MANUAL" else []}


def write_classroom(packets, output):
    template = (HERE / "classroom.html").read_text(encoding="utf-8")
    data = json.dumps(packets, ensure_ascii=False).replace("<", r"\u003c")
    output.write_text(template.replace("__TELECOM_DATA__", data), encoding="utf-8")


def write_database(path):
    with closing(sqlite3.connect(path)) as target:
        snapshot().backup(target)


def write_handoff(state, directory=HARNESS / "data" / "telecom"):
    if state.get("review") != "approve" or state["decision"]["action"] == "MANUAL":
        raise ValueError("仅允许交接本次人工审核通过的建议")
    packet = case_packet(state["case_id"], state["decision"])
    packet.update(review=state["review"], draft=state["draft"])
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (packet["case"]["case_id"] + ".json")
    path.write_text(json.dumps(packet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # 条款有相对链接，连同目录一起复制，方便交接时回查依据。
    for page in KB.glob("*.md"):
        (directory / page.name).write_text(page.read_text(encoding="utf-8"), encoding="utf-8")
    return path


def write_excel(path):
    # 仅选做的实验 10 使用 excel-process 环境的 openpyxl。
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = Workbook()
    book.remove(book.active)
    book.properties.title = "苏州家宽报障｜课堂模拟（public_stats 为公开汇总）"
    for table in TABLES:
        sheet = book.create_sheet(table)
        cursor = snapshot().execute(f"SELECT * FROM {table}")
        columns = [field[0] for field in cursor.description]
        sheet.append(columns)
        for row in cursor:
            sheet.append(tuple(row))
        for index, name in enumerate(columns, start=1):
            width = {"transcript": 64, "note": 54, "source": 46, "metric": 30}.get(name, 22)
            sheet.column_dimensions[get_column_letter(index)].width = width
            cell = sheet.cell(1, index)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="006D73" if table == "public_stats" else "163D66")
        sheet.freeze_panes = "B2"
        sheet.auto_filter.ref = sheet.dimensions
        sheet.row_dimensions[1].height = 24
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                if cell.data_type == "f":
                    cell.data_type = "s"  # 来话中的等号只应作为文字
                if cell.column == len(columns) and table == "calls" and "\n" in cell.value:
                    cell.alignment = Alignment(wrap_text=True)
                    sheet.row_dimensions[cell.row].height = 96
    book.save(path)
