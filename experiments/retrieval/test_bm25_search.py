import unittest

from experiments.retrieval.bm25_search import build_index, search, tokenize


class TestBM25(unittest.TestCase):
    def setUp(self):
        self.chunks = [
            dict(heading="EM", content="<div> </div>"),
            dict(heading="Results", page=7, caption="Exact Match (EM)",
                 content="<table><td>BGE-Reranker-Large</td><td>17.6</td></table>"),
            dict(heading="Results", page=8, content="EM"),
            dict(heading="Results", page=9, content="EM"),
        ]
        self.index = build_index(self.chunks)

    def test_tokenize(self):
        self.assertEqual(tokenize("<td>Qwen3-8B</td><td>17.6</td>&nbsp;EM中文"),
                         ["qwen3-8b", "17.6", "em", "中", "文"])

    def test_ocr_missing_spaces(self):
        self.assertEqual(
            tokenize("rerankers.The documents.This 17.6.Next Qwen2.5-7B"),
            ["rerankers", "the", "documents", "this", "17.6", "next", "qwen2.5-7b"],
        )

    def test_caption_and_original_id(self):
        hits = search("exact match", self.index, self.chunks)
        self.assertEqual([h["chunk_id"] for h in hits], [1])
        for key in ("content", "heading", "page", "caption"):
            self.assertEqual(hits[0][key], self.chunks[1][key])

    def test_order_and_limit(self):
        hits = search("em", self.index, self.chunks)
        self.assertEqual([h["chunk_id"] for h in hits], [2, 3, 1])
        self.assertGreater(hits[0]["score"], hits[-1]["score"])
        self.assertEqual(search("EM", self.index, self.chunks, 2), hits[:2])

    def test_empty(self):
        for query in ("", "???", "unmatched"):
            self.assertEqual(search(query, self.index, self.chunks), [])
        self.assertEqual(search("EM", self.index, self.chunks, 0), [])
        self.assertEqual(search("EM", build_index([]), []), [])
