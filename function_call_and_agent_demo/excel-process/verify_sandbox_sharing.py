"""先复制家宽工作簿，再用独立 Docker 会话读取同一文件。不调用模型。"""

from app import classroom_workbook, copy_file_to_sandbox, run_code


def main():
    sandbox_file = "/sandbox/broadband.xlsx"
    print("第一会话 · 复制工作簿并提交模板")
    result = copy_file_to_sandbox(str(classroom_workbook()), sandbox_file)
    print(result)
    if result.startswith("复制文件失败"):
        raise SystemExit(1)

    print("第二会话 · 重新读取并按账号核对")
    code = f"""
import pandas as pd
sheets = pd.read_excel("{sandbox_file}", sheet_name=["calls", "access"])
calls = sheets["calls"]
valid = calls[calls.verified == 1].merge(sheets["access"], on="account")
valid = valid.loc[valid["pon_id"].astype("string").str.strip().ne("").fillna(False)]
print("valid_calls", len(valid), "households", valid.account.nunique())
"""
    result = run_code("python", code, ["pandas", "openpyxl"])
    print(result)
    if "valid_calls 230 households 184" not in result:
        raise SystemExit("工作簿共享失败或数据与课堂样本不同")
    print("通过 · 两个独立会话读到同一份家宽数据")


if __name__ == "__main__":
    main()
