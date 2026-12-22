"""不用 Docker 或 API Key，在原始工作簿重算主案和全样本口径。"""

from app import classroom_workbook, reference_counts


def test_workbook():
    counts = reference_counts(classroom_workbook())
    assert counts == {
        "受理窗口编号": ["SZ-007", "SZ-008", "SZ-009", "SZ-001"],
        "受理窗口次数": 4, "受理窗口户数": 3,
        "全样本有效次数": 230, "全样本有效户数": 184,
    }, counts
    print(counts)


if __name__ == "__main__":
    test_workbook()
