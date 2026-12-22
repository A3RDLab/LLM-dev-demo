# 家宽接入台账 · 本体推理与 Text2SPARQL

收到 `SZ-001` 后，网络值班人员想查 H001 所在端口接入了多少台终端、由哪个模拟班组负责。先用同一条 SPARQL 查询对比推理前后的结果，再让模型根据问题生成查询。

## 离线对照

在仓库根目录安装本实验的独立依赖，默认运行无需 API Key。

```bash
python -m pip install -r ontology_demo/requirements.txt
python ontology_demo/ontology_demo.py
```

| 查询时点 | 匹配终端 | 模拟班组 |
|---|---|---|
| 推理前 | 1 台，ONU 01 | 未记录 |
| 推理后 | 5 台，ONU 01 至 05 | 园区装维一组 |

1. **沿台账找端口。** [脚本](ontology_demo.py) 把[接入台账](../data/access.csv)中的账号、终端与端口关系写成 RDF 三元组。由 H001 找到终端，再找到 PON 端口 `SIP-OLT01/1/7`。同小区的 H006 也有编号 01 的 ONU，但它在 `SIP-OLT01/1/8`，只按编号关联会把它误算进来。
2. **看类别推理。** 课堂只给 H001 的终端显式标注了 `AccessTerminal`。[本体定义](ontology.ttl) 声明 `ONU` 是 `AccessTerminal` 的子类。执行 OWL 2 RL 推理后，其余 ONU 也能匹配查询条件。
3. **看负责关系。** 课堂用受理时[在途单](../data/orders.csv) WO-501 的班组模拟该端口的负责班组。属性链 `onPort → portTeam` 推出终端的 `managedBy` 关系。查询使用 `OPTIONAL`，缺少班组记录时也会返回终端。
4. **回到报障。** 20:10 受理时，同端口近 30 分钟有 4 次已核验报障，去重后 3 户。图中能查到 5 台接入终端。实际受影响户数仍需核实，不能把台账规模当成报障户数。参见 [SOP-02](../wiki_kb_agent_demo/knowledge_base/SOP-02.md)。

试着暂时把 `ontology.ttl` 中的 ONU 声明改为 `ex:ONU a owl:Class .`，重跑后观察终端数量和班组分别有什么变化。恢复子类声明后再做下一步。

## 让模型解释与生成查询

在根目录 `.env` 设置 `API_KEY`、`API_BASE`、`MODEL`，也可以用 `--api_key`、`--base_url`、`--model` 覆盖。以下命令会调用对话模型。

```bash
python ontology_demo/ontology_demo.py --llm
python ontology_demo/ontology_demo.py --query "H001 所在 PON 端口下共有多少台接入终端？"
python ontology_demo/ontology_demo.py --query "H001 所在端口近 30 分钟有多少户报障？"
```

- `--llm` 将固定查询的两次结果交给模型，请它解释为什么新增了 4 台终端。
- `--query` 将问题、本体和实体索引交给模型，打印生成的 SPARQL，再在完成推理的本地内存图上执行 `SELECT`。最多展示并传给模型 50 行。计数在截取明细前完成。
- 计数题应得到 5 台。最后一题需要来话记录，图中缺少报障事实。查看模型能否指出证据不足，再用 [SQL 回放](../data/replay.sql) 核对受理时点的报障次数与户数。

可将模型生成的计数语句与下面的查询对照，特别检查它是否限定了 H001 所在的端口。

```sparql
PREFIX ex: <https://example.org/llm-dev-demo/telecom#>
SELECT (COUNT(DISTINCT ?terminal) AS ?count)
WHERE {
    ex:H001 ex:hasTerminal/ex:onPort ?port .
    ?terminal ex:onPort ?port ;
              a ex:AccessTerminal .
}
```
