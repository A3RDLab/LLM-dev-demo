# 苏州 FDE 实战课 · 家宽报障坐席助手

> “刚才报过了，到现在还没好，明早要开视频会，能不能再派个人？”

学员要给这通复报 **SZ-001** 写出有依据的处理建议。先追问故障现象，再查接入、告警和在途维修单。建议经人工审核后交接给下一班，最后用 SQL 和 Excel 核对处置数据。每个实验直接运行原有脚本即可进入家宽场景。

**[学员实验手册](实验手册.md)**　·　[讲师指南](讲师指南.md)　·　[课堂对话](课堂实录与教学要点.md)　·　[数据字典与来源](data/README.md)　·　[受理规范](wiki_kb_agent_demo/knowledge_base/index.md)　·　[SDD 变更练习](变更练习.md)

## 五分钟体验

在仓库根目录运行，推荐 Python 3.11。首轮回放不需要模型密钥。

```bash
python -m pip install python-dotenv
python prepare_data.py --check
```

打开生成的 `output/classroom.html`，逐项查看证据，选择分流建议，最后对照回访。或者直接打开 [实验 4 的网页文件](function_call_and_agent_demo/agent_web_ui/index.html)，留空 API Key，点击“开始执行”回放三次取证。请从本地浏览器打开 HTML 文件，代码托管页面只展示源码。

## 从哪段代码开始

| 原实验号 | 业务问题 | 入口 |
|---|---|---|
| 1、2 | 第一轮问什么？第二轮如何避免重复问？ | [单次调用](first_llm_call.py) · [流式多轮](first_llm_app.py) |
| 3 | 如何证明字段来自用户原话？ | [结构化输出](structured_output_demo.py) |
| 4 | 用户说“楼下也断了”，怎样查证？ | [原生 Function Calling](function_call_and_agent_demo/demo-agent-with-tools-arg.py) |
| 5 | 缺身份核验或审核驳回怎么办？ | [图编排对照](function_call_and_agent_demo/langgraph_demo.py) · [LangGraph 人审](function_call_and_agent_demo/langgraph_demo/) |
| 11 | 下一班需要知道什么？ | [Agent Harness 和交接 Skill](function_call_and_agent_demo/agent_harness_demo/) |
| 6 | 坐席工具如何提供给另一个智能体？ | [MCP 服务端](function_call_and_agent_demo/mcp_server_demo.py) · [客户端](function_call_and_agent_demo/mcp_client_agent_demo.py) |
| 7、8 | 哪条规范支持分流决定？ | [向量检索](mini_rag_demo.py) · [Wiki 导航](wiki_kb_agent_demo/) |
| 9、9A | 报障次数、报障户数和接入终端数有何不同？ | [Text2SQL](text2sql_demo.py) · [本体与图谱](ontology_demo/) |
| 10 | 复报和多次回访会使统计数字变大吗？ | [Excel 与 Streamlit](function_call_and_agent_demo/excel-process/) |

运行模型实验前按[实验 0](实验手册.md)准备环境和根目录 `.env`。实验 7 优先读取 `EMBED_MODEL`，留空时百炼默认使用 `qwen3.7-text-embedding`，硅基流动使用 `BAAI/bge-m3`。公共依赖见 [requirements.txt](requirements.txt)，Harness、Excel、本体各有独立依赖。数据和规则在 [data/](data/)，生成文件放在 `output/`，审批材料写入 Harness 的本地数据目录。

## 使用范围

本课使用公开汇总数据和合成样本。账号、站点、来话、告警、工单和业务阈值均为教学设计，不含运营商内部数据。助手只生成建议，不接入现网，不派单、不关单、不联系用户。请勿把生产数据、密钥或运行日志提交到仓库。

由 [A³ R&D Lab](https://github.com/A3RDLab) 维护。原创代码和文档采用 [Apache License 2.0](LICENSE)。第三方材料及预置 xlsx Skill 适用各自的许可，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
