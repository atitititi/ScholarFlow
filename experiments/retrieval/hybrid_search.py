"""用 RRF 融合 BM25 和 Dense 的候选块。"""

import argparse
import json
from pathlib import Path

if __package__:
    from . import bm25_search, dense_search
else:
    import bm25_search
    import dense_search


def rrf_fusion(rankings: list[list[dict]], k: int = 60) -> list[dict]:
    """排名从 1 开始。前两路依次为 BM25、Dense，缺失的排名和分数为 None。"""
    if k < 0:
        raise ValueError("k 不能为负数")
    sources = ["bm25", "dense"] + [f"source_{i}" for i in range(3, len(rankings) + 1)]
    defaults = {f"{name}_{field}": None for name in sources for field in ("rank", "score")}
    merged = {}
    for name, hits in zip(sources, rankings):
        seen = set()
        for rank, hit in enumerate(hits, start=1):
            chunk_id = hit["chunk_id"]
            if chunk_id in seen:
                continue
            seen.add(chunk_id)
            if chunk_id not in merged:
                merged[chunk_id] = {**hit, **defaults, "score": 0.0}
            result = merged[chunk_id]
            result[f"{name}_rank"] = rank
            result[f"{name}_score"] = hit["score"]
            result["score"] += 1.0 / (k + rank)
    return sorted(merged.values(), key=lambda hit: (-hit["score"], hit["chunk_id"]))


def hybrid_search(query: str, index, model, embeddings, chunks: list[dict],
                  candidate_k: int = 20, top_k: int = 5) -> list[dict]:
    """两路独立召回，合并后按 RRF 分数截取最终结果。"""
    if not query.strip() or candidate_k <= 0 or top_k <= 0:
        return []
    sparse = bm25_search.search(query, index, chunks, top_k=candidate_k)
    dense = dense_search.search(query, model, embeddings, chunks, top_k=candidate_k)
    return rrf_fusion([sparse, dense])[:top_k]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="BM25 + Dense 混合检索")
    parser.add_argument("query")
    parser.add_argument("--candidate-k", type=int, default=20, help="每路候选数")
    parser.add_argument("--top-k", type=int, default=5, help="最终返回数")
    args = parser.parse_args()
    chunks = json.loads(Path(__file__).with_name("chunks.json").read_text(encoding="utf-8"))
    index = bm25_search.build_index(chunks)
    model = dense_search.load_model()
    embeddings = dense_search.build_embeddings(chunks, model)
    hits = hybrid_search(args.query, index, model, embeddings, chunks,
                         candidate_k=args.candidate_k, top_k=args.top_k)
    print(json.dumps(hits, ensure_ascii=False, indent=2))
