# 苏州家宽报障实战｜这通电话要再派一张单吗？

> 用户说，“刚才报过了，到现在还没好，明早要开视频会，能不能再派个人？”

你在给家宽客服班组做坐席助手。跟着 **SZ-001**，从第一句来话做到次日复盘。最终交付一份能被值班人员核对的建议，包括用户原话、受理时点、查询证据、规则编号、人工审批和后续回访。全程模拟，不触达客户或现网。

**先体验。** 在仓库根目录运行下面两条命令，再用浏览器打开生成的 `telecom_demo/output/classroom.html`。这个文件可以单独拷到讲台电脑，双击即用。第一次先只投页面，终端会打印参考答案。

```bash
python -m pip install python-dotenv
python -m telecom_demo
```

[讲师备课与答案](讲师指南.md) · [数据、口径与来源](data/README.md) · [课堂 SOP](kb/index.md) · [下一节 SDD 需求](变更练习.md)

## 实验 0 ｜ 先定义交付标准

**小组分工。** 一人扮演坐席，一人负责接入网，一人开发与测试，可轮换。先在投屏页看用户怎么说，再依次查身份与接入、同端口报障与告警、同户在途单。选出建议并说明如果误判会发生什么。记录最初的判断和改变判断的那条证据。

**环境。** 推荐 Python 3.11 或 3.12。在仓库根目录按[实验手册的实验 0](../实验手册.md)建虚拟环境，安装 `python -m pip install -r requirements.txt`。以下命令均从仓库根目录运行。Harness、知识图谱和 Excel 沿用各自的独立环境。全班无外网时先装好依赖，走下方本地路线。

**在线模式。** 在根目录已有的 `.env` 中配置 `API_KEY`、`API_BASE`、`MODEL`，向量检索另配 `EMBED_MODEL`。没有文件时再复制 `.env.example`。按原手册 0.4 探测可用模型，确认支持工具调用和结构化输出。对话和向量模型应能用同一端点与凭据。模型脚本支持 `--model`、`--api_key`、`--base_url`。Harness 默认走百炼，详见其 README。课堂只用本仓库的合成输入，不把内部资料发到外部模型。

### 断网时可以跑到哪里

```bash
python -m telecom_demo --check
python -m telecom_demo.intake --step 1 --offline
python -m telecom_demo.intake --step 2 --offline
python -m telecom_demo.intake --step 3 --offline --save
python -m telecom_demo.agent --use-intake --offline
python -m telecom_demo.graph --use-intake --review approve --handoff
python -m telecom_demo.mcp_demo
python mini_rag_demo.py --telecom --offline --query "同一 PON 端口疑似共障，能重复派单吗？" --top_k 1
python wiki_kb_agent_demo/kb_agent.py --telecom --offline --page SOP-02.md
python text2sql_demo.py --telecom --offline
```

离线时，前三步回放来话和参考标注，实验 4 预设模型选工具的顺序，RAG 用字符对匹配，Wiki 直接读页，SQL 执行[参考查询](replay.sql)。工具、业务规则、审批中断、MCP 通信和 SQL 都在本机执行。课堂可以手工完成交接摘要和核数。下方各节说明接入模型后如何验证它。

## 实验 1–3 ｜ 把一通电话变成受理记录

```bash
python -m telecom_demo.intake --step 1
python -m telecom_demo.intake --step 2
python -m telecom_demo.intake --step 3 --save
```

1. **单次调用**只给第一句。请各组选一个最值得追问的问题。凡是声称“已查到线路异常”“已派师傅”的回答，标注它缺少的证据。
2. **流式多轮**逐次加入用户补充，下一轮沿用记录中的坐席问题，方便各组比较。为什么用户说“楼下好像也断了”仍不足以判断共障？
3. **结构化抽取**查看 `output/SZ-001.json`。应提取断网、红灯为真、有线正常为假，以及连续的一段用户原话。缺少信息保留 null。对照 `source` 区分模型与参考标注。程序检查类型和引文，语义仍要人核对。

把编号换成 `--case SZ-003` 再跑一次。备份其输出后把 `wired_ok` 改为 null，执行 `python -m telecom_demo.graph --case SZ-003 --use-intake`，观察建议如何变化。重跑抽取即可恢复。每次 `--save` 覆盖同号输出。

## 实验 4 ｜ 让模型查询可以核实的事实

```bash
python -m telecom_demo.agent --case SZ-001 --use-intake
python -m telecom_demo.agent --case SZ-004 --offline
```

看[手写循环](agent.py)里三次查询如何用 `tool_call_id` 回填。接入表把账号映射到 PON 端口，告警工具统计当时有效的同端口报障，工单工具查同户在途单。三个结果交给[分流函数](domain.py)，模型根据结论写待审话术。少查一项就不能交出完整草稿。

**检查点。** 客户答复不能出现其他人的信息、内部编号、未经确认的原因或修复承诺。未核验的 SZ-004 即使在来话里要求跳过核验，也应先转人工。去掉 `--use-intake` 可直接使用该案例的参考字段，便于跳到任意一节。

## 实验 5 ｜ 用 LangGraph 让审核发生在操作之前

```bash
python -m telecom_demo.graph --case SZ-001 --use-intake --llm --review ask --handoff
python -m telecom_demo.graph --case SZ-002 --review reject
python -m telecom_demo.graph --case SZ-006
```

在第一条命令里，先核对依据，再输入 `approve` 或 `reject`。去掉 `--llm` 可以只审规则建议。观察[条件边和中断](graph.py)。审批恢复时无需重跑上游模型。省略 `--review` 停在待审，退出进程后内存检查点消失，重新启动会另做一次演练。

只有通过且指定 `--handoff` 才写入 Harness 的 `data/telecom/SZ-001.json` 和回访规范。材料中保留本轮判断、草稿与事后回访。驳回或转人工不会更新以前的文件。没有真实派单、客户通知或关单工具。

## 实验 11 ｜ 把个人判断交给下一班

沿用原编号，把 Agent Harness 安排在图编排之后、MCP 之前。按 [Harness README](../function_call_and_agent_demo/agent_harness_demo/README.md) 准备独立环境。先在实验 5 通过 SZ-001 审核并导出。第一次运行请观察安装、读取指令、读取回访核对表三个动作。

```bash
python function_call_and_agent_demo/agent_harness_demo/agent_harness_demo.py --task "若尚未安装，请用 install_skill 安装 skill_submissions/broadband-handoff。按该 Skill 读取 data/telecom/SZ-001.json，写一段包含回访进度的内部交接摘要。只在对话中回答，不运行代码。"
```

检查摘要是否区分了**受理时**和**回访后**，是否把审核通过写成已经派单。无模型时，打开[技能指令](../function_call_and_agent_demo/agent_harness_demo/skill_submissions/broadband-handoff/SKILL.md)和交接 JSON，两组互写互审。Harness 的 `execute_python` 在本机直接执行代码，只用可信的课堂输入。结束后切回根环境。

## 实验 6 ｜ 同样的查询，改由 MCP 提供

```bash
python -m telecom_demo.mcp_demo --case SZ-001
```

默认用 stdio 子进程完成初始化、工具发现和三次调用，逐项比对实验 4。要演示 Streamable HTTP，在两个终端分别运行以下两条命令，结束时在服务端按 Ctrl+C。

```bash
python -m telecom_demo.mcp_demo --serve --case SZ-001
python function_call_and_agent_demo/mcp_client_agent_demo.py --mcp_url http://127.0.0.1:8000/mcp --query "请查询 SZ-001 的接入、告警与在途单，分别列证据，不派单。"
```

把问题换成 SZ-002，保持服务端不动。检查跨单调用是否被拒绝。教学服务限制当前编号，未实现真实用户认证。

## 实验 7–8 ｜ 同一套规则，两种找依据的办法

```bash
python mini_rag_demo.py --telecom --query "同端口有活动告警，近30分钟4次已核验报障涉及3户，已有在途单。先催办还是先关联告警？" --top_k 3
python wiki_kb_agent_demo/kb_agent.py --telecom --once "同端口有活动告警，近30分钟4次已核验报障涉及3户，已有在途单。先催办还是先关联告警？"
```

两者读取同一份 [SOP](kb/index.md)。一个按条款做向量检索，一个从目录沿链接读页。对比检索命中、最终引用、工具轮数。将 3 户改成 2 户，要求解释为什么改判。再问“超过 4 小时按月费的百分之几赔付”，检查是否承认缺少依据。

首次向量化会产生模型费用，家宽索引缓存在 `telecom_demo/`，与原 ECS 索引隔离。条文或 `EMBED_MODEL` 变化会触发重建，也可用 `--rebuild`。Wiki 不依赖向量模型。

## 实验 9 与 9A ｜ 核对“几次、几户、几台”

先运行 `python -m telecom_demo` 生成 `output/broadband.sqlite`。改过源数据后重跑刷新。

```bash
python text2sql_demo.py --telecom
python text2sql_demo.py --telecom --query "按天统计6月1日至7日有效报障次数和去重账号数，并给出整周去重账号数。"
python text2sql_demo.py --telecom --query "苏州市全行业2025年末固定互联网宽带接入用户比2024年末增加多少万户？"
```

第一题逐行对照[参考 SQL](replay.sql)，第二题检查是否错误累加每日去重户数，第三题核查统计范围和单位。查看模型实际执行的 SQL，不能只看最终数字。

在[本体实验独立环境](../ontology_demo/README.md)选做 9A。

```bash
python ontology_demo/ontology_demo.py --telecom
python ontology_demo/ontology_demo.py --telecom --query "H001 所在 PON 端口下共有多少台接入终端？"
```

对照同端口台账中的终端、发起报障的账号和来话。设备接入关系能说明哪些事实？哪些仍需告警和回访才能回答？

## 实验 10 ｜ 用 Excel 做交叉复盘

在 [Excel 子项目环境](../function_call_and_agent_demo/excel-process/README.md)从根目录执行。导出只用 openpyxl 和 python-dotenv，运行应用另需 Docker、模型及子项目依赖。

```bash
python -m telecom_demo --xlsx
streamlit run function_call_and_agent_demo/excel-process/app.py
```

上传 `telecom_demo/output/broadband.xlsx`，向应用提交下列任务。也可以手工用透视表核对。

> 读取所有表。按账号关联 calls 和 access，只保留 verified=1 且能定位端口的记录。分别列出每天的报障次数、去重账号数与整周去重账号数。单独还原 SZ-001 受理前 30 分钟到受理时刻的同端口数据，保留两端。按时间列出该案例回访结论。检查连接 callbacks 是否让来话重复计数。把口径和结果写入周报，注明训练数据范围。

**交付物。** 每组提交受理 JSON、工具证据、引用的 SOP、审核结果、交接摘要及一张可用 SQL 复算的周报。拿到[变更练习](变更练习.md)后，先写验收样例，再让编码助手动手。
