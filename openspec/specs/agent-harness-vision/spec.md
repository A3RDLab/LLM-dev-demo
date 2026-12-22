# Spec: agent-harness-vision

## Purpose

agent_harness_demo 的多模态读图能力：主模型为多模态模型（默认百炼 `qwen3.8-max`）时，内置 `read_file` 读取图片返回图像内容（base64 content block），agent 能直接"看图"并按任务要求产出描述或结构化结果，无需额外工具。

## Requirements

### Requirement: 多模态主模型默认配置

`agent_harness_demo.py` 的默认模型 SHALL 为 `qwen3.8-max`，默认端点 SHALL 取 `DASHSCOPE_BASE_URL` 环境变量（缺失时兜底 `https://dashscope.aliyuncs.com/compatible-mode/v1`），默认 Key SHALL 优先取 `DASHSCOPE_API_KEY`（缺失时退回 `API_KEY`）；`--model/--base_url/--api_key` 命令行参数 SHALL 保持可覆盖。

#### Scenario: 无参数启动即用百炼多模态模型

- **WHEN** 已生成审核通过的家宽交接包，用户在已配置 `DASHSCOPE_API_KEY`（及可选 `DASHSCOPE_BASE_URL`）的环境下直接运行 `python agent_harness_demo.py`
- **THEN** agent 使用 `qwen3.8-max` 与百炼 OpenAI 兼容端点运行，无需任何命令行参数

#### Scenario: 显式切回其他平台

- **WHEN** 用户运行时传入 `--model <纯文本模型> --base_url <其他兼容端点> --api_key <key>`
- **THEN** agent 按传入参数运行（读图能力依赖多模态模型，文档已声明该限制）

### Requirement: 关闭思考模式

构建 `ChatOpenAI` 时 SHALL 通过 `extra_body` 传入 `enable_thinking: False`，以适配 qwen3.5–3.8 系列默认开启思考的行为，保证 agent 工具循环的响应速度与输出整洁。

#### Scenario: 思考模式关闭生效

- **WHEN** agent 向 `qwen3.8-max` 发起请求
- **THEN** 请求体携带 `enable_thinking=False`，模型不返回思考过程（实测端点接受该参数）

### Requirement: read_file 图像读取可用

主模型为多模态模型时，agent SHALL 能通过内置 `read_file` 工具读取 backend 根目录内的图片文件（`.jpg/.png/.webp` 等）并"看到"图像内容（deepagents 以 base64 image content block 返回，不经过任何转写文本的中间层）。

#### Scenario: 对照报障快照和交接材料

- **WHEN** 用户要求核对 `data/SZ-001-evidence.jpeg` 与已审交接包
- **THEN** agent 通过 read_file 读取截图，比较端口、报障次数、户数和在途单。图中看不到的事后回访应标明来自交接包

### Requirement: 家宽交接默认任务

默认任务 SHALL 根据指定编号的已审材料输出交接摘要，按需读取 Skill 指令和回访核对表。安装能力与文件后端继续可用。

#### Scenario: 缺少审核材料

- **WHEN** 没有实验 5 的已审包
- **THEN** 在调用模型前退出，提示重新执行模拟审批，不编造回访记录
