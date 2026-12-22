# 家宽报障复盘 · Excel 与 Docker

用实验 9 同源的工作簿复查 SZ-001。课堂目标是解释为什么报障次数、涉及户数和实际故障影响范围不能混用。

## 准备

所有命令均从仓库根目录启动。用本项目独立环境安装依赖，模型配置位于仓库根目录 `.env`。

```bash
python -m venv .venv-excel
source .venv-excel/bin/activate
python -m pip install -r function_call_and_agent_demo/excel-process/requirements.txt
python prepare_data.py --xlsx
streamlit run function_call_and_agent_demo/excel-process/app.py
```

Windows PowerShell 使用 `.venv-excel\Scripts\Activate.ps1` 激活。页面默认读取 `output/broadband.xlsx`，缺失时会按共享数据重新生成。也可上传同结构的课堂副本。仅使用模拟文件，勿上传生产来话、账号或内部工单。

## 先核对，再问模型

1. 在侧栏切换 `calls` 和 `access`，按账号关联两表。只统计已核验、能定位到端口的来话。全周和受理窗口都要排除缺失、空字符串及纯空白的 `pon_id`。只有 `public_stats` 使用公开汇总，其他五张表均为教学模拟。
2. 点击「本地核对统计口径」，用固定 pandas 代码重算，无需 Docker 或模型。SZ-001 受理窗口应有 4 次有效报障、3 户，整份样本有 230 次有效报障、184 户。
3. 启动 Docker Desktop，配置 `API_KEY`、`API_BASE` 和 `MODEL`。点击「运行沙箱分析」，展开模型生成的代码。核对它是否排除未核验来话、恰好纳入 19:40 的记录并避免读取 20:11 的未来来话。
4. 追加任务“按天对比有效报障次数与去重户数，画双柱图。为什么日去重户数相加会高估全期户数？”取回的文件放在根目录 `output/charts/`。

可在 `streamlit run function_call_and_agent_demo/excel-process/app.py --` 后附加 `--model`、`--base_url` 或 `--api_key`。优先使用根目录 `.env` 避免在命令历史中留下密钥。

## 独立验证

```bash
# 核对固定统计，并在内存中模拟缺失端口，无需 Docker 或模型
python function_call_and_agent_demo/excel-process/test_excel.py

# Docker 验证，不调用模型
python function_call_and_agent_demo/excel-process/verify_sandbox_sharing.py
python function_call_and_agent_demo/excel-process/test_sandbox.py

# 在线选做，会产生模型费用，并将容器内生成的图表复制回本地
python function_call_and_agent_demo/excel-process/test_e2e_headless.py
```

跨会话验证依次创建两个容器，第一个复制完整工作簿，第二个读取并核算 230 次、184 户。首次运行可能需要联网拉取 Docker 镜像和安装容器依赖。生成代码在 Docker 内执行，工作簿与结果可能保留在本机模板镜像中，工具日志位于本子项目 `logs/`。详见[代码解读](代码解读.md)。

## 工具调用上限

最多开放 10 轮工具调用。若第 10 轮仍在执行分析或取回附件，应用会将结果回填，再请求一次不含工具的总结。只根据成功返回的结果写周报，缺少证据的内容要标为未完成。可运行 `python function_call_and_agent_demo/excel-process/test_summary.py` 验证这一边界。
