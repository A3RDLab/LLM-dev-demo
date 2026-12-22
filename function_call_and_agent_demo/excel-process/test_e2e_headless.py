"""在线端到端实操，使用实际模型、Docker 与本地家宽工作簿。"""

from uuid import uuid4

from app import CHARTS, classroom_workbook, model_args, run_agent


def main():
    # 使用唯一文件名，避免把上次演示的图误当本次产物。
    filename = f"broadband-{uuid4().hex[:10]}.png"
    task = f"""统计样本中每天的有效报障次数、去重账号数，再对比全周期合计与去重户数。
按天画两组柱状图，英文标签，保存到 /sandbox/{filename}。
调用 copy_file_from_sandbox，local_path 填 {filename}，并说明日去重户数为何不能直接相加。"""
    run_agent(task, str(classroom_workbook()), model_args())
    image = CHARTS / filename
    if not image.is_file() or image.stat().st_size < 1000:
        raise SystemExit(f"没有收到有效图表，请检查工具日志和 Docker。预期路径 {image}")
    print(f"图表已取回 {image}")


if __name__ == "__main__":
    main()
