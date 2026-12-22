# 家宽报障交接 · Agent Harness 与 Skills

晚班坐席接手 SZ-001。20:10 已知什么，20:38 和 20:52 又发生了什么？这节课把实验 5 的模拟已审包交给 DeepAgents，让它在运行中安装交接技能，整理下一班要核实的事项。

## 1. 用根项目环境完成模拟审批

以下命令均从仓库根目录运行。先在已安装根依赖的环境中执行。

```bash
python function_call_and_agent_demo/langgraph_demo/langgraph_agent_scaffold.py --case SZ-001 --review approve --handoff
```

确认本次输出包含“已写入”。交接包保存在本子项目的 `data/telecom/SZ-001.json`，旁边有整套 SOP，回访依据为 `SOP-06.md`。审批被驳回、未完成或转人工核验时，不能把旧文件当成本次新材料。只有核验通过的课堂模拟数据可用于本实验。

脚本在安装技能或调用模型前核对编号、核验与审批结果，并检查受理记录、分流依据、取证结果和回访记录。没有回访时 `callbacks` 为 `[]`。缺少该字段表示资料不全，需重新从实验 5 导出。

## 2. 在独立环境离线观察

```bash
python -m venv .venv-harness
source .venv-harness/bin/activate
python -m pip install -r function_call_and_agent_demo/agent_harness_demo/requirements.txt
# 先在内存里验证完整包、缺字段、驳回和编号错误，无需已有交接文件
python function_call_and_agent_demo/agent_harness_demo/test_handoff.py
python function_call_and_agent_demo/agent_harness_demo/agent_harness_demo.py --offline
```

Windows PowerShell 用 `.venv-harness\Scripts\Activate.ps1` 激活。脚本在临时目录真实调用 `install_skill`，读取返回的技能清单、指令和回访核对表，再显示交接包。临时安装随演练结束自动清除。此模式不需要模型或 Docker，请学员自行写四行交接摘要。

## 3. 在线运行

在仓库根目录 `.env` 配置 `DASHSCOPE_API_KEY`，可选 `DASHSCOPE_BASE_URL`。默认百炼 `qwen3.8-max`。切换平台时同时传入 `--model`、`--api_key` 和 `--base_url`，先按[实验手册](../../实验手册.md)确认模型支持工具调用。

```bash
python function_call_and_agent_demo/agent_harness_demo/agent_harness_demo.py
python function_call_and_agent_demo/agent_harness_demo/agent_harness_demo.py --case SZ-001 --task "限 180 字，按时序列出证据和待确认项。"
```

首次在线运行应看到 `install_skill` 安装 [broadband-handoff](skill_submissions/broadband-handoff/SKILL.md)，再读取 `skills/broadband-handoff/SKILL.md`、交接包、SOP-06 和 [回访核对表](skill_submissions/broadband-handoff/references/callback.md)。检查真实调用轨迹，若缺少工具记录，不能仅凭最后一段话认定已读材料。

第二次运行时，技能已在本地 `skills/` 中，通常可以直接读取指令。安装目录不入库。要重演安装，使用 `--offline` 即可。预置 `skills/xlsx/` 保持原样，默认交接任务无需重算公式或安装 LibreOffice。

## 4. 课堂验收

- 20:10 的受理窗口包含 4 次有效报障、3 户。核对端口和 AL-071，已有 WO-501，优先按 SOP-02 建议复核疑似共障。
- 20:38 用户仍未恢复，20:52 才确认恢复。交接包没有人工关单记录，不能据此声称已关单。
- 再做一次 SZ-002 的模拟审批，带 `--case SZ-002` 执行本脚本。未接通应保持待回访。

[实验指南](实验指南.md)包含代码观察点和对照题。DeepAgents 的 `execute_python` 工具直接在本机运行代码，当前默认任务要求只读取材料并在对话中作答。仅在本地使用可信教学文件和技能，不要交给模型生产数据或系统权限。
