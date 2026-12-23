import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import numpy as np

from experiments.retrieval.bm25_search import build_index
from experiments.retrieval.dense_search import build_embeddings, load_model, search


class Encoder:
    cache_key = "fake-v1"

    def __init__(self):
        self.calls = []

    def encode(self, texts, batch_size):
        self.calls.append((texts, batch_size))
        return [[3, 4] if "EM" in text else [100, 0] for text in texts]


class TestDense(unittest.TestCase):
    def setUp(self):
        self.chunks = [
            dict(heading="Ignored", content="<div></div>"),
            dict(heading="A", page=2, content="other"),
            dict(heading="B", page=7, caption="EM", content="<table>17.6</table>"),
            dict(heading="C", page=8, content="other"),
        ]
        self.model = Encoder()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)

    def build(self):
        return build_embeddings(self.chunks, self.model, batch_size=2, cache_dir=self.cache)

    def test_cosine_and_ids(self):
        ids, vectors = self.build()
        bm25_ids = set().union(*build_index(self.chunks).values())
        self.assertEqual(ids.tolist(), sorted(bm25_ids))
        np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), 1)
        self.assertEqual(self.model.calls[0][1], 2)
        self.assertEqual(self.model.calls[0][0][1], "B\nEM\n<table>17.6</table>")
        hits = search("EM", self.model, (ids, vectors), self.chunks, 2)
        self.assertEqual([h["chunk_id"] for h in hits], [2, 1])
        self.assertEqual(hits[0]["page"], 7)
        self.assertAlmostEqual(hits[0]["score"], 1)
        self.assertAlmostEqual(hits[1]["score"], 0.6)

    def test_cache(self):
        _, original = self.build()
        self.model = Encoder()
        np.testing.assert_array_equal(self.build()[1], original)
        self.assertFalse(self.model.calls)
        self.chunks[2]["caption"] = "changed"
        self.build()
        self.model.cache_key = "fake-v2"
        self.build()
        self.assertEqual(len(self.model.calls), 2)
        for path in self.cache.glob("*.npy"):
            path.write_bytes(b"broken")
        self.build()
        self.assertEqual(len(self.model.calls), 3)

    def test_empty(self):
        self.chunks = self.chunks[:1]
        self.assertEqual(search("EM", self.model, self.build(), self.chunks), [])
        self.assertFalse(self.model.calls)

    def test_vllm_batches(self):
        model = load_model()
        model.client.open = Mock(side_effect=[
            io.BytesIO(b'{"data":[{"index":1,"embedding":[2]},{"index":0,"embedding":[1]}]}'),
            io.BytesIO(b'{"data":[{"index":0,"embedding":[3]}]}'),
        ])
        self.assertEqual(model.encode(["a", "b", "c"], 2), [[1], [2], [3]])
        batches = [json.loads(call.args[0].data)["input"]
                   for call in model.client.open.call_args_list]
        self.assertEqual(batches, [["a", "b"], ["c"]])
