"""对 chunks.json 进行 BM25 检索，chunk_id 是原始数组的零基下标。"""

import argparse
import json
import math
import re
from collections import Counter, defaultdict
from html import unescape
from pathlib import Path

if __package__:
    from .chunker import retrieval_text
else:
    from chunker import retrieval_text


_TAG = re.compile(r"<!--.*?-->|</?[a-zA-Z][^>]*>", re.S)
# 中文按字切分。保留 BGE-Reranker-Large、Qwen3-8B、17.6 等完整词项。
# OCR 可能漏掉句号后的空格，仅在两侧都是数字时保留句点。
_TOKEN = re.compile(
    r"[\u3400-\u9fff]|[a-z0-9]+(?:(?:[-_]|(?<=\d)\.(?=\d))[a-z0-9]+)*(?:\+\+|#|%)?"
)


def tokenize(text: str) -> list[str]:
    """用空格分隔 HTML 单元格，避免相邻数值粘连。"""
    return _TOKEN.findall(unescape(_TAG.sub(" ", text)).lower())


def valid_chunks(chunks: list[dict]):
    """两种检索方式共用正文过滤规则和原始编号。"""
    for chunk_id, chunk in enumerate(chunks):
        if tokenize(chunk["content"]):
            yield chunk_id, chunk


def build_index(chunks: list[dict]) -> dict[str, dict[int, float]]:
    """预计算各词项对原始块的 BM25 得分，使用正值 IDF。"""
    k1, b = 1.5, 0.75
    postings = defaultdict(dict)
    lengths = {}
    for chunk_id, chunk in valid_chunks(chunks):
        terms = tokenize(retrieval_text(chunk))
        lengths[chunk_id] = len(terms)
        for term, frequency in Counter(terms).items():
            postings[term][chunk_id] = frequency

    n = len(lengths)
    if not n:
        return {}
    avg_length = sum(lengths.values()) / n
    for docs in postings.values():
        df = len(docs)
        idf = math.log1p((n - df + 0.5) / (df + 0.5))
        for chunk_id, tf in docs.items():
            norm = 1 - b + b * lengths[chunk_id] / avg_length
            docs[chunk_id] = idf * tf * (k1 + 1) / (tf + k1 * norm)
    return dict(postings)


def search(query: str, index, chunks: list[dict], top_k: int = 5) -> list[dict]:
    """仅返回命中词项的块。同分时按原始块编号升序排列。"""
    if top_k <= 0:
        return []
    scores = defaultdict(float)
    for term in tokenize(query):
        for chunk_id, weight in index.get(term, {}).items():
            scores[chunk_id] += weight

    ranked = sorted(scores, key=lambda i: (-scores[i], i))
    results = []
    for i in ranked[:top_k]:
        chunk = chunks[i]
        results.append({
            "chunk_id": i,
            "score": scores[i],
            "heading": chunk["heading"],
            "page": chunk.get("page"),
            "content": chunk["content"],
            "caption": chunk.get("caption", ""),
        })
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="检索同目录的 chunks.json")
    parser.add_argument("query")
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()
    chunks = json.loads(Path(__file__).with_name("chunks.json").read_text(encoding="utf-8"))
    hits = search(args.query, build_index(chunks), chunks, args.top_k)
    print(json.dumps(hits, ensure_ascii=False, indent=2))
