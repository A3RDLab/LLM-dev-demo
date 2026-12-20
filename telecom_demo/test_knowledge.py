"""python -m unittest telecom_demo.test_knowledge  # 不调用外部服务"""

import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np

import mini_rag_demo as rag
from wiki_kb_agent_demo.kb_agent import ENTRY_PAGE, TELECOM_KB, make_tool_handlers


class KnowledgeTests(unittest.TestCase):
    def test_wiki_and_rag_share_the_same_sops(self):
        read = make_tool_handlers(TELECOM_KB)["read_page"]
        links = re.findall(r"\]\(([^)]+\.md)\)", read(ENTRY_PAGE))
        chunks, paths = rag.load_corpus(telecom=True)
        self.assertEqual(links, [f"SOP-{i:02d}.md" for i in range(1, 7)])
        self.assertEqual(links, [Path(p).name for p in paths])
        self.assertEqual(chunks, [read(page).strip() for page in links])
        for chunk in chunks:
            for link in re.findall(r"\]\(([^)]+\.md)\)", chunk):
                self.assertIn(link, links)
        self.assertIn("路径非法", read("../data/calls.csv"))

    def test_offline_search(self):
        chunks, paths = rag.load_corpus(telecom=True)
        hits = rag.lexical_search("同一 PON 端口疑似共障，能重复派单吗？", chunks, paths, 1)
        self.assertEqual(len(hits), 1)
        self.assertEqual(Path(hits[0][1]).name, "SOP-02.md")
        self.assertEqual(rag.lexical_search("退费比例", chunks, paths, 3), [])

    def test_rebuild_after_text_or_embedding_model_change(self):
        client = Mock()
        embed = client.embeddings.create
        embed.return_value.data = [Mock(embedding=[3, 4])]
        with TemporaryDirectory() as tmp:
            def index(text):
                return rag.build_index(client, [text], ["SOP-02.md"], Path(tmp))

            np.testing.assert_allclose(index("原文"), [[0.6, 0.8]])
            index("原文")
            self.assertEqual(embed.call_count, 1)
            index("修订版")
            self.assertEqual(embed.call_count, 2)
            with patch.object(rag, "EMBED_MODEL", rag.EMBED_MODEL + "-v2"):
                index("修订版")
                self.assertEqual(embed.call_count, 3)
