# 家宽报障的 LangGraph 取证与人审

苏州工业园区的用户又来电了，想再派一名装维师傅。先让坐席看到同一端口的报障、活动告警和本户在途单，再判断是否需要派人。以下案例、客户、编号和判断门槛均为课堂模拟。

## 从手写工具循环到图

在仓库根目录执行。按[实验手册](../../实验手册.md)安装公共依赖后，下面几条命令不需要密钥。

```bash
python function_call_and_agent_demo/demo-agent-with-tools-arg.py --case SZ-001 --offline
python function_call_and_agent_demo/langgraph_demo.py --case SZ-001
python function_call_and_agent_demo/langgraph_demo/langgraph_agent_scaffold.py --case SZ-001 --compare
```

1. 在[原生循环](../demo-agent-with-tools-arg.py)中找出两轮调用的三个 `tool_call_id`。第一轮查接入，第二轮同时请求告警和在途单。离线模式回放模型消息，工具实际查询本地数据。
2. 在[逐步轨迹](../langgraph_demo.py)中对照手写图和预构建 Agent。观察哪条 `AIMessage` 请求工具、哪条 `ToolMessage` 返回证据。开头的 Mermaid 文本展示手写图结构。
3. 在[人审流程](langgraph_agent_scaffold.py)中，`build_tool_graph` 用 `MessagesState`、`ToolNode` 和 `tools_condition` 构成取证循环。`--compare` 再运行一次预构建 Agent，逐项比较工具返回值。两种图都要取齐证据，才交给[同一份分流规则](../../data/domain.py)。

核对 `SZ-001` 的受理时刻 20:10。近 30 分钟同端口有 4 次已核验来话，去重后是 3 户。告警 `AL-071` 仍有效，本户已有 `WO-501`。建议按 SOP-02 关联疑似共障、交网络值班复核，避免重复派单。

## 带上上一步的受理记录

```bash
python structured_output_demo.py --case SZ-001 --offline --save
python function_call_and_agent_demo/langgraph_demo/langgraph_agent_scaffold.py --case SZ-001 --use-intake --review ask --handoff
```

待审时，终端先展示受理时间和完整来话。对照原话、工具证据和 SOP 建议，检查模型起草的回复，再输入 `approve` 或 `reject`。离线演练的话术为空。只有本轮通过且指定 `--handoff`，才会更新 Harness 的本地交接材料。交接包包含事后回访，取证和审批只能看到受理时点数据。驳回不会更新已有文件。整段操作不接入现网，也不会派单或发送消息。

```mermaid
flowchart LR
  A[核验与映射] -->|缺失| B[转人工核验]
  A -->|通过| C[工具取证]
  C --> D[规则判定]
  D --> E[中断等待审批]
  E -->|approve| F[保留建议]
  E -->|reject| G[退回补证]
```

- 不加 `--review` 时，脚本展示待审信息后退出。检查点仅在当前进程内有效，每次启动都会重新取证。
- `--review ask` 在当前进程用 `interrupt` 等待选择，再用 `Command(resume=...)` 恢复。也可用 `--review approve` 或 `--review reject` 演练固定分支。
- 在 Python 中复用同一个图和 `thread_id` 时，传入新来话会重新核验。上一单的受理记录、证据、话术和审批结果不会带入本轮。可先通过 SZ-001，再传入未核验的 SZ-004，确认只得到转人工提示。
- 不加 `--use-intake` 时使用参考受理记录。试将案例换成 `SZ-003`，思考抽取漏掉“有线正常”会如何影响分流。用 `SZ-004` 测试未核验来话，即使预设通过也应直接转人工。

## 切换到模型

按实验 0 配置根目录 `.env`，使用支持工具调用的模型。两个 LangGraph 入口都可加 `--llm`，并可传入 `--query`、`--model`、`--base_url`、`--api_key`。在线模式的工具调用顺序可能变化。`--compare` 会额外调用一次完整的取证流程。

```bash
python function_call_and_agent_demo/langgraph_demo/langgraph_agent_scaffold.py --case SZ-001 --llm --query "本户已有工单吗？请核对端口告警和报障户数。" --review ask
```

模型仅提供取证请求与待审话术。程序限制可查的来话编号，核对证据，并决定分流。若工具结果缺失，流程会在审批前停止。
