"""仅检查 Docker 沙箱执行能力，无需模型或工作簿。"""

from app import run_code


def test_python_sandbox():
    result = run_code("python", "print('SZ-001', len({'H001', 'H002', 'H003', 'H001'}))")
    assert "SZ-001 3" in result, result
    print(result)


if __name__ == "__main__":
    test_python_sandbox()
