# LLM Wiki 导航 Agent Demo

把一个 **LLM wiki 风格的知识库**（以 `index.md` 为入口、页面间用 Markdown 链接互相引用的
一堆 Markdown 页面）接入智能体。

## 苏州家宽实验 · 拿原单催办，还是先关联告警？

两种检索方法共用[同一套家宽受理手册](../telecom_demo/kb/index.md)。六条 SOP 都是课堂模拟规则。下面的命令在仓库根目录运行，原有 Wiki 保留在 `knowledge_base/`。

**先离线核对原文。** 第一条命令调用 `read_page` 看目录。第二条按目录里的链接读取判断条件。第三条用问题中的相邻字符对匹配条款，观察命中首位的是哪一页。三条命令均无需 Key，也不会生成回答。

```bash
python wiki_kb_agent_demo/kb_agent.py --telecom --offline
python wiki_kb_agent_demo/kb_agent.py --telecom --offline --page SOP-02.md
python mini_rag_demo.py --telecom --offline --query "同一 PON 端口疑似共障，能重复派单吗？" --top_k 1
```

**再对照两种模型回答。** 在根目录 `.env` 配置 `API_KEY`、`API_BASE`、`MODEL`。Wiki 需要支持工具调用的对话模型。向量检索还需要在同一端点可用的 `EMBED_MODEL`。两者均接受 `--model`、`--base_url`、`--api_key` 覆盖。Wiki 也保留原有的连字符写法。

```bash
question='SZ-001 已核验并定位到 PON 端口。受理时该端口有活动告警，近 30 分钟有 4 次有效报障，含本户共 3 户。本户已有在途单，先催办还是关联告警？请给出依据。'
python wiki_kb_agent_demo/kb_agent.py --telecom --once "$question"
python mini_rag_demo.py --telecom --query "$question" --top_k 3
```

核对两个地方。先看 Wiki 实际访问了哪些页面，再看 RAG 的前 3 条资料是否包含 [SOP-02](../telecom_demo/kb/SOP-02.md)。答案应建议关联告警并请网络值班人员复核，避免重复派单。把题中的「3 户」改为「2 户」后，应按 [SOP-03](../telecom_demo/kb/SOP-03.md) 催办原单。若模型仍认为是疑似共障，检查它是否把报障次数当成了户数。

最后问「疑似共障超过 4 小时，具体按月费的百分之几赔付？」资料有赔偿相关措辞，未给计算标准。即使搜到相似段落，坐席也不能引用一个猜测的比例。

Wiki 直接读取文件。向量检索每条 SOP 独立成块，跳过目录页，首次会调用付费接口。向量和元数据分别保存在 `telecom_demo/rag_index.npz`、`telecom_demo/rag_index_meta.json`，与原 ECS 索引分开。条款内容或向量模型变化后会重建，也可用 `--rebuild` 强制更新。

## 为什么不用 embedding？

LLM wiki 本身就是为"LLM 自主阅读"设计的：入口目录页 + 页面间链接构成导航结构。
正确的消费范式是让 Agent **像人翻 wiki 一样迭代查询**，而不是切块做向量检索：

| | Wiki 导航式（本 demo） | Embedding 检索式（传统 RAG） |
|---|---|---|
| 预处理 | **零**，copy 进来即用，永远最新 | 要建索引，换模型要重建 |
| 链接/目录结构 | ✅ 完整利用，顺着链接迭代深入 | ❌ 切块后结构丢失 |
| 可解释性 | 模型的探索路径全程可见 | 相似度黑盒 |
| 代价 | 多几轮工具调用（token/延迟略高） | 检索更快 |
| 适用 | 中小规模、结构良好的 wiki | 海量文档、目录不可信 |

> 知识库规模特别大时，才需要引入向量检索作为补充工具（工具层加一个 `search_wiki` 即可，其余不变）。

## 工作原理

```
你的 Wiki（index.md 入口 + 链接互引的 .md 页面）
      │  零预处理
      ▼
kb_agent.py（function calling 循环）
  LLM ──tool_calls──► read_page('index.md')   读目录页，理解结构
   ▲                  read_page(path)          顺链接迭代深入
   │                  list_pages(subdir)       目录之外浏览结构（兜底）
   │                  grep_kb(pattern)         全文关键词定位（兜底）
   └────tool 结果回填──┘
```

关键设计：
- **系统提示约定导航流程**：先读 `index.md` → 按问题选页面 → 顺链接深入 → 兜底 grep；
- **三个工具分工**：`read_page` 是主力（导航），`list_pages`/`grep_kb` 是目录失灵时的兜底；
- **零依赖、零索引**：直接读原始文件，知识库更新无需任何操作；
- 安全：`read_page` 解析真实路径并限制在知识库目录内，防路径穿越。

## 使用步骤

### 0. 放入你的知识库

省略 `--telecom` 时默认读取 `knowledge_base/`，也可用 `--kb-dir` 指向自己的知识库。
支持任意嵌套子目录。约定入口目录页叫 `index.md`。

### 1. 准备环境

依赖复用仓库根目录的 `requirements.txt`（openai / python-dotenv 已包含，**不再需要 numpy**）。

```bash
# 在仓库根目录配置 Key
cp .env.example .env   # 填入 API_KEY（对话用，如硅基流动）
```

### 2. 启动 Agent 对话

```bash
python kb_agent.py                            # 交互式
python kb_agent.py --once "什么是 RAG？"      # 单轮提问
# 可选参数：--model / --base-url 切换对话模型（默认硅基流动 DeepSeek-V3）
```

终端会实时打印模型每次调用的工具，可以完整看到它的"翻 wiki"路径。

## 常见问题

| 问题 | 处理 |
|---|---|
| 我的 wiki 入口页不叫 index.md | 改 `kb_agent.py` 里的 `ENTRY_PAGE` 常量即可 |
| 探索轮数不够 / 太多 | 调整 `MAX_TOOL_ROUNDS`（默认 10） |
| 知识库很大、导航太慢 | 加一个 embedding 版的 `search_wiki` 工具作为补充（可参考 `mini_rag_demo.py` 的检索实现） |
