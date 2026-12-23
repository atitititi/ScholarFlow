import unittest
from unittest.mock import patch

from experiments.retrieval import hybrid_search as hybrid


class TestHybrid(unittest.TestCase):
    def test_fusion(self):
        a = dict(chunk_id=8, page=7, content="table", score=99)
        b = dict(chunk_id=2, score=0.2)
        hits = hybrid.rrf_fusion([[a, b], [b, dict(a, score=0.8)]], k=10)
        self.assertEqual([h["chunk_id"] for h in hits], [2, 8])
        result = hits[1]
        self.assertAlmostEqual(result["score"], 1 / 11 + 1 / 12)
        self.assertEqual((result["bm25_rank"], result["dense_rank"]), (1, 2))
        self.assertEqual((result["bm25_score"], result["dense_score"]), (99, 0.8))
        self.assertEqual(result["page"], 7)
        self.assertEqual(a["score"], 99)

    def test_empty_and_duplicate(self):
        a = dict(chunk_id=0, score=1)
        self.assertEqual(hybrid.rrf_fusion([[], []]), [])
        for rankings, missing in [([[a, a], []], "dense"), ([[], [a]], "bm25")]:
            hit, = hybrid.rrf_fusion(rankings)
            self.assertAlmostEqual(hit["score"], 1 / 61)
            self.assertIsNone(hit[missing + "_rank"])
            self.assertIsNone(hit[missing + "_score"])

    def test_candidate_depth_and_cutoff(self):
        rows = [dict(chunk_id=i, score=20 - i) for i in range(20)]
        with patch.object(hybrid.bm25_search, "search", return_value=rows) as sparse, \
             patch.object(hybrid.dense_search, "search", return_value=[rows[-1]]) as dense:
            hits = hybrid.hybrid_search("EM", "index", "model", "vectors", [])
            sparse.assert_called_once_with("EM", "index", [], top_k=20)
            dense.assert_called_once_with("EM", "model", "vectors", [], top_k=20)
            self.assertEqual([h["chunk_id"] for h in hits], [19, 0, 1, 2, 3])
