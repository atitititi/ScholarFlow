"""BGE-M3 稠密检索。通过本机 vLLM 服务批量编码。"""

import argparse
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

import numpy as np

if __package__:
    from .bm25_search import valid_chunks
    from .chunker import retrieval_text
else:
    from bm25_search import valid_chunks
    from chunker import retrieval_text


MODEL_NAME = "BAAI/bge-m3"
CACHE_DIR = Path(__file__).with_name(".dense_cache")


class _Encoder:
    def __init__(self, name):
        self.name = name
        self.cache_key = (name, "5617a9f61b028005a4858fdac845db406aefb181", "vllm-cls-v1")
        self.client = build_opener(ProxyHandler({}))

    def encode(self, texts, batch_size):
        vectors = []
        for start in range(0, len(texts), batch_size):
            batch = texts[start:start + batch_size]
            payload = {"model": self.name, "input": batch, "encoding_format": "float"}
            request = Request("http://127.0.0.1:8001/v1/embeddings",
                              data=json.dumps(payload).encode(),
                              headers={"Content-Type": "application/json"})
            try:
                with self.client.open(request, timeout=120) as response:
                    rows = json.load(response)["data"]
            except HTTPError as exc:
                raise RuntimeError(exc.read().decode(errors="replace")) from exc
            except URLError as exc:
                raise RuntimeError("无法连接本机 vLLM，请先启动 serve_bge.sh") from exc
            rows.sort(key=lambda row: row["index"])
            if [row["index"] for row in rows] != list(range(len(batch))):
                raise ValueError("vLLM 批次返回的向量编号不完整")
            vectors.extend(row["embedding"] for row in rows)
        return vectors


def load_model(model_name: str = MODEL_NAME):
    """模型由 vLLM 加载，首次编码时连接本机服务。"""
    return _Encoder(model_name)


def _normalize(vectors):
    matrix = np.asarray(vectors, dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    if not np.all(np.isfinite(norms)) or np.any(norms == 0):
        raise ValueError("模型输出包含零向量或非有限值")
    return matrix / norms


def build_embeddings(chunks: list[dict], model, *, batch_size=4, cache_dir=CACHE_DIR):
    """返回原始块编号和单位向量矩阵。缓存按模型名称、编号和检索文本区分。"""
    if batch_size < 1:
        raise ValueError("batch_size 必须为正整数")
    docs = [(i, retrieval_text(chunk)) for i, chunk in valid_chunks(chunks)]
    ids = np.array([i for i, _ in docs], dtype=np.int64)
    if not docs:
        return ids, np.empty((0, 0), dtype=np.float32)

    key = json.dumps([model.cache_key, docs], ensure_ascii=False).encode()
    path = Path(cache_dir) / (hashlib.sha256(key).hexdigest() + ".npy")
    if path.is_file():
        try:
            vectors = np.load(path, allow_pickle=False)
            if (vectors.ndim == 2 and len(vectors) == len(ids)
                    and np.allclose(np.linalg.norm(vectors, axis=1), 1)):
                return ids, vectors
        except (ValueError, EOFError):
            pass

    vectors = _normalize(model.encode([text for _, text in docs], batch_size=batch_size))
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        np.save(tmp, vectors, allow_pickle=False)
    os.replace(tmp.name, path)
    return ids, vectors


def search(query: str, model, embeddings, chunks: list[dict], top_k: int = 5) -> list[dict]:
    """单位向量的点积即余弦相似度，同分时保留原始顺序。"""
    ids, vectors = embeddings
    if not query.strip() or top_k <= 0 or not len(ids):
        return []
    q = _normalize(model.encode([query], batch_size=1))[0]
    scores = vectors @ q
    hits = []
    for row in np.argsort(-scores, kind="stable")[:top_k]:
        i = int(ids[row])
        chunk = chunks[i]
        hits.append(dict(chunk_id=i, score=float(scores[row]), heading=chunk["heading"],
                         page=chunk.get("page"), content=chunk["content"],
                         caption=chunk.get("caption", "")))
    return hits


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="使用 BGE-M3 检索同目录的 chunks.json")
    parser.add_argument("query")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--batch-size", type=int, default=4)
    args = parser.parse_args()
    chunks = json.loads(Path(__file__).with_name("chunks.json").read_text(encoding="utf-8"))
    model = load_model()
    embeddings = build_embeddings(chunks, model, batch_size=args.batch_size)
    print(json.dumps(search(args.query, model, embeddings, chunks, args.top_k),
                     ensure_ascii=False, indent=2))
