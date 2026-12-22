"""python -m unittest discover -s tests -p test_knowledge.py  # 不调用外部服务"""

import os
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np

import mini_rag_demo as rag
from wiki_kb_agent_demo.kb_agent import ENTRY_PAGE, KB_DIR, make_tool_handlers


class KnowledgeTests(unittest.TestCase):
    def test_embedding_model_follows_effective_endpoint(self):
        silicon = "https://api.siliconflow.cn/v1"
        bailian = "https://dashscope.aliyuncs.com/compatible-mode/v1"
        enterprise = "https://example.cn-beijing.maas.aliyuncs.com:443/v1"
        for base, override, explicit, expected in [
            ("", None, "", "BAAI/bge-m3"),
            (bailian, None, "", "qwen3.7-text-embedding"),
            (bailian, silicon, "", "BAAI/bge-m3"),
            (silicon, enterprise, "", "qwen3.7-text-embedding"),
            (silicon, enterprise, "custom-embedding", "custom-embedding"),
            (silicon, "https://proxy.example/dashscope.aliyuncs.com", "", "BAAI/bge-m3"),
        ]:
            with self.subTest(base=base, override=override, explicit=explicit), patch.dict(
                os.environ, API_BASE=base, EMBED_MODEL=explicit
            ):
                args = rag.parse_args(["--base_url", override] if override else [])
                self.assertEqual(args.base_url, override or base or silicon)
                self.assertEqual(args.embed_model, expected)

    def test_wiki_and_rag_share_the_same_sops(self):
        self.assertEqual(rag.KB_DIR, KB_DIR)
        tools = make_tool_handlers(KB_DIR)
        read = tools["read_page"]
        links = re.findall(r"\]\(([^)]+\.md)\)", read(ENTRY_PAGE))
        chunks, paths = rag.load_corpus()
        self.assertEqual(links, [f"SOP-{i:02d}.md" for i in range(1, 7)])
        self.assertEqual(links, [Path(p).name for p in paths])
        self.assertCountEqual(tools["list_pages"]().splitlines(), [ENTRY_PAGE, *links])
        self.assertIn("SOP-02.md", tools["grep_kb"]("活动告警"))
        self.assertEqual(chunks, [read(page).strip() for page in links])
        for chunk in chunks:
            for link in re.findall(r"\]\(([^)]+\.md)\)", chunk):
                self.assertIn(link, links)
        self.assertIn("路径非法", read("../data/calls.csv"))

    def test_offline_search(self):
        chunks, paths = rag.load_corpus()
        hits = rag.lexical_search("同一 PON 端口疑似共障，能重复派单吗？", chunks, paths, 1)
        self.assertEqual(len(hits), 1)
        self.assertEqual(Path(hits[0][1]).name, "SOP-02.md")
        self.assertEqual(rag.lexical_search("退费比例", chunks, paths, 3), [])

    def test_rebuild_after_text_or_embedding_model_change(self):
        client = Mock()
        embed = client.embeddings.create
        embed.return_value.data = [Mock(embedding=[3, 4])]
        self.assertEqual(rag.CACHE_DIR, rag.ROOT / "output")
        with TemporaryDirectory() as tmp:
            cache = Path(tmp) / "output"

            def index(text, model="embedding-v1"):
                return rag.build_index(client, [text], ["SOP-02.md"], cache, model)

            np.testing.assert_allclose(index("原文"), [[0.6, 0.8]])
            index("原文")
            self.assertEqual(embed.call_count, 1)
            index("修订版")
            self.assertEqual(embed.call_count, 2)
            vecs = index("修订版", "embedding-v2")
            self.assertEqual(embed.call_count, 3)
            self.assertEqual(embed.call_args.kwargs["model"], "embedding-v2")
            rag.retrieve(client, "复报", vecs, ["修订版"], ["SOP-02.md"], 1, "embedding-v2")
            self.assertEqual(embed.call_args.kwargs["model"], "embedding-v2")
