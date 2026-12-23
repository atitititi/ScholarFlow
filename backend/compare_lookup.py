"""Controlled DEV-10 experiment. Only the verified Baselines text may be sent."""
import argparse
import hashlib
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from experiments import config
from .app import chat
from .app.search import Search, retrieve
from .indexer import publish
from .tests.test_imports import Imports, ROOT
from .worker import run_one

QUESTION = "这篇论文的对比实验都对比了什么？请按论文原有的文档重排序方法类别整理。"
DIGEST = "a6171b7f0b175added7d2f1e789a4c92a2050d43407b796b78d9ded0f0a7ed54"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.parse_args()
    md = Path("output_ppstructure/paper_paged.md").read_text("utf8")
    text = next(p.strip() for p in md.split("\n\n") if p.strip().startswith("Baselines."))
    if (hashlib.sha256(text.encode()).hexdigest() != DIGEST or
            (config.BASE_URL, config.MODEL) != ("https://budgetai.cc/v1", "gpt-6.2-sol")):
        raise RuntimeError("Unexpected sample or model")
    pieces = text.replace(" The second category", "\n\nThe second category", 1)
    generate = chat.generate
    calls = 0

    def limited(payload, **options):
        nonlocal calls
        if (calls >= 3 or payload["question"] != QUESTION or payload["previous"] is not None
                or any(v not in text for v in payload["evidence"].values())
                or any(payload.get("headings", {}).values())):
            raise RuntimeError("Outside comparison bounds")
        calls += 1
        return generate(payload, **options)

    Imports.setUpClass()
    t = Imports("test_reader")
    try:
        t.setUp()
        item = t.upload().raise_for_status().json()
        raw = '<a id="pdf-page-1"></a>\n\n[PDF 第 1 页 / 共 1 页](./source.pdf#page=1)\n\n' + pieces
        run_one(t.engine, lambda data, n: raw, UUID(item["job_id"]))
        if publish(t.engine, UUID(item["version"])) != 2:
            raise RuntimeError("Expected two chunks")
        request = Search(query=QUESTION, doc_id=item["doc_id"], version=item["version"], top_k=2)
        with Session(t.engine) as db:
            seed = [h for h in retrieve(db, t.ids[0], request)
                    if h["quote"].strip() == pieces.split("\n\n")[0]]
        if len(seed) != 1:
            raise RuntimeError("First candidate mismatch")
        with patch("backend.app.chat.retrieve", return_value=seed), patch("backend.app.chat.generate", limited):
            for agent in (False, True):
                body = dict(doc_id=item["doc_id"], version=item["version"], query=QUESTION,
                            allow_external=True, allow_lookup=agent)
                r = t.c.post(ROOT+"/chat", json=body, headers={**t.a, "Idempotency-Key":uuid4().hex})
                result = r.raise_for_status().json()
                print("agent" if agent else "fixed", {k:result[k] for k in
                      ("status","answer","stop","lookups","model_calls","elapsed_ms","usage")}, flush=True)
                print([(c["evidence"], c["quote"]) for c in result["citations"]], flush=True)
    finally:
        t.doCleanups()
        Imports.doClassCleanups()


if __name__ == "__main__":
    main()
