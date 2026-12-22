"""离线验证主案与全样本口径。异常数据只在内存中构造。"""

from io import BytesIO

from openpyxl import load_workbook

from app import classroom_workbook, reference_counts


def test_workbook():
    counts = reference_counts(classroom_workbook())
    assert counts == {
        "受理窗口编号": ["SZ-007", "SZ-008", "SZ-009", "SZ-001"],
        "受理窗口次数": 4, "受理窗口户数": 3,
        "全样本有效次数": 230, "全样本有效户数": 184,
    }, counts
    print(counts)


def without_port(account, value):
    workbook = load_workbook(classroom_workbook())
    sheet = workbook["access"]
    columns = [cell.value for cell in sheet[1]]
    row = next(row for row in sheet.iter_rows(min_row=2)
               if row[columns.index("account")].value == account)
    row[columns.index("pon_id")].value = value
    stream = BytesIO()
    workbook.save(stream)
    workbook.close()
    stream.seek(0)
    return stream


def test_missing_port():
    for empty in (None, "   "):
        counts = reference_counts(without_port("H002", empty))
        assert counts == {
            "受理窗口编号": ["SZ-008", "SZ-009", "SZ-001"],
            "受理窗口次数": 3, "受理窗口户数": 2,
            "全样本有效次数": 229, "全样本有效户数": 183,
        }, counts
    try:
        reference_counts(without_port("H001", None))
    except ValueError as error:
        assert "SZ-001" in str(error)
    else:
        raise AssertionError("缺失主案端口时不可生成统计")
    print("通过 · 缺失端口、纯空白端口和主案无法定位")


if __name__ == "__main__":
    test_workbook()
    test_missing_port()
