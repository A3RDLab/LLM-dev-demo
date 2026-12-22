# 苏州家宽报障 · 同一份受理手册，两种检索方式

`SZ-001` 的用户再次报障，要求再派一位师傅。坐席查到原单仍在处理，同端口还有活动告警。该先催办原单，还是先关联告警？

[Wiki 导航 Agent](kb_agent.py) 和 [Mini RAG](../mini_rag_demo.py) 共用[家宽受理手册](knowledge_base/index.md)。其中六条 SOP 均为课堂模拟规则。手册可以说明分流条件，受理时的告警和工单状态需要另查业务数据。

## 离线核对两条检索路径

在仓库根目录安装公共依赖，运行以下命令。前两条直接调用 Wiki 的 `read_page` 工具。第三条按问题中相邻字符对的命中比例排列原文。三条命令都无需 Key，也不生成回答。

```bash
python wiki_kb_agent_demo/kb_agent.py --offline
python wiki_kb_agent_demo/kb_agent.py --offline --page SOP-02.md
python mini_rag_demo.py --offline --query "同一 PON 端口疑似共障，能重复派单吗？" --top_k 1
```

对照两边的 [SOP-02 原文](knowledge_base/SOP-02.md)。先划出时间窗口和去重规则，再找出已有在途单时的处理顺序。若仅凭用户说“楼下好像也断了”，坐席还缺哪些证据？

## 让两个模型调用流程回答同一个问题

按[实验手册](../实验手册.md)在根目录 `.env` 中设置 `API_KEY`、`API_BASE`、`MODEL`。Wiki 需要支持工具调用的对话模型。两个脚本都接受 `--model`、`--base_url`、`--api_key` 参数覆盖配置。

Mini RAG 还需要同一端点可用的向量模型。显式设置的 `EMBED_MODEL` 优先。留空时，脚本根据 `--base_url` 或 `API_BASE` 的主机名选用默认值。百炼的 `dashscope.aliyuncs.com` 和 `*.maas.aliyuncs.com` 等端点使用 `qwen3.7-text-embedding`，硅基流动使用 `BAAI/bge-m3`。切换平台时请核对向量模型白名单，`--model` 只覆盖对话模型。

```bash
question='SZ-001 已核验并定位到 PON 端口。受理时该端口有活动告警，近 30 分钟有 4 次有效报障，含本户共 3 户。本户已有在途单，先催办还是关联告警？请给出依据。'
python wiki_kb_agent_demo/kb_agent.py --once "$question"
python mini_rag_demo.py --query "$question" --top_k 3
```

| 观察项 | Wiki 导航 | Mini RAG |
|---|---|---|
| 文档组织 | 从 `index.md` 出发，沿 Markdown 链接查条款 | 每条 SOP 独立成块，目录页不参加排名 |
| 检索过程 | 模型决定何时调用 `read_page`、`grep_kb`、`list_pages` | 向量化问题，按余弦相似度取前 K 条 |
| 判断依据 | 对照工具调用轨迹，确认模型实际读了所引页面 | 检查排名靠前的文件名及相似度，再核对原文 |
| 更新条款 | 直接读文件，无需向量索引 | 自动检查条款内容和向量模型，变化后重建索引 |

向量检索首次会调用可能计费的接口，缓存写到根目录的 `output/rag_index.npz` 和 `output/rag_index_meta.json`。使用 `--rebuild` 可强制更新。命中缓存时，问题向量和生成回答仍需在线调用。

## 课堂验收

1. **复报与共障同时出现。** 检查答案是否引用 SOP-02，建议关联告警并请网络值班人员复核，避免重复派单。
2. **只改一个条件。** 把问题中的「3 户」改成「2 户」，保留 4 次有效报障。此时应依据 [SOP-03](knowledge_base/SOP-03.md) 催办原单。如结论不变，检查模型是否混淆次数与户数。
3. **没有依据时停下来。** 追问「疑似共障超过 4 小时，按月费的百分之几赔付？」[SOP-06](knowledge_base/SOP-06.md) 提到赔偿限制，未给计算标准。模型应指出资料缺失。

省略 `--once` 或 `--query` 可进入交互模式。Wiki 会保留本次对话历史，Mini RAG 每次独立检索。若要验证单个变量的影响，请分两次运行单轮命令。
