"""Only published, authorized versions participate in either ranking."""
import json
from pathlib import Path
import re
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, tuple_

from experiments.retrieval import bm25_search, dense_search, hybrid_search
from .models import Batch, Chunk, ChunkPage, Document, Page, Publication, Reading, Version
from .shelf import blocks


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_id: UUID
    version: UUID


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=500)
    scope: Literal["current", "selected", "all", "read"] = "current"
    doc_id: UUID | None = None
    version: UUID | None = None
    targets: list[Target] = Field(default_factory=list, max_length=30)
    top_k: int = Field(default=5, ge=1, le=20, strict=True)

    @model_validator(mode="after")
    def validate_scope(self):
        if ((self.scope == "current") != (self.doc_id is not None)
                or (self.scope == "current") != (self.version is not None)
                or (self.scope == "selected") != bool(self.targets)
                or "\x00" in self.query or not bm25_search.tokenize(self.query)):
            raise ValueError("invalid search")
        return self


# Optional lexical hints affect BM25 only, never answer generation or evidence checks.
_aliases = Path(__file__).with_name("search_aliases.json")
TERMS = json.loads(_aliases.read_text("utf8")) if _aliases.is_file() else {}


def expand(query):
    if not TERMS:
        return query
    matches = re.findall("|".join(map(re.escape, TERMS)), query)
    return " ".join([query] + [TERMS[w] for w in matches])


def encode(texts):
    vectors = dense_search.load_model().encode(texts, batch_size=4)
    matrix = dense_search._normalize(vectors)
    if matrix.shape != (len(texts), 1024):
        raise ValueError("wrong embedding shape")
    return matrix


def candidates(uid, body):
    stmt = (select(Document.id.label("doc_id"), Document.filename, Version.id.label("version"),
                   Publication.batch_id)
            .join(Version, Version.document_id == Document.id)
            .outerjoin(Publication, Publication.version_id == Version.id)
            .where(Document.owner_id == uid, Document.deleted_at.is_(None)))
    pairs = {(t.doc_id, t.version) for t in body.targets}
    if body.scope == "current":
        pairs.add((body.doc_id, body.version))
    if pairs:
        stmt = stmt.where(tuple_(Document.id, Version.id).in_(pairs))
    if body.scope == "read":
        stmt = stmt.join(Reading, Reading.version_id == Version.id).where(Reading.state == "read")
    return stmt, pairs


def locate(page, content):
    text = " ".join(content.split())
    matches = [i for i, block in enumerate(blocks(page), 1)
               if text and text in " ".join(block["text"].split())]
    return matches[0] if len(matches) == 1 else None


def retrieve(db, uid, body):
    scope, pairs = candidates(uid, body)
    allowed = db.execute(scope).all()
    if pairs and len(allowed) != len(pairs):
        raise HTTPException(404, "not_found")
    if pairs and any(not row.batch_id for row in allowed):
        raise HTTPException(409, "not_indexed")
    if not any(row.batch_id for row in allowed):
        return []
    db.commit()  # No open transaction during local inference.
    try:
        vector = encode([body.query])[0]
    except (RuntimeError, OSError, ValueError, KeyError, TypeError, IndexError):
        raise HTTPException(503, "embedding_unavailable") from None

    # Reapply the complete scope after inference. Both rankings use one SQL snapshot.
    s = scope.subquery()
    distance = Chunk.embedding.cosine_distance(vector).label("distance")
    stmt = (select(s.c.doc_id, s.c.filename, s.c.version, Chunk.id.label("chunk_id"),
                   Chunk.heading, Chunk.content, Chunk.caption, distance)
            .select_from(s).join(Batch, Batch.id == s.c.batch_id)
            .join(Chunk, Chunk.batch_id == Batch.id)
            .where(Batch.model == dense_search.MODEL_NAME)
            .order_by(s.c.version, Chunk.chunk_index))
    chunks = [dict(row) for row in db.execute(stmt).mappings()]
    if not chunks:
        return []
    sparse = bm25_search.search(expand(body.query), bm25_search.build_index(chunks), chunks, 20)
    sparse = [dict(chunks[r["chunk_id"]], score=r["score"]) for r in sparse]
    dense = [dict(r, score=1-r["distance"]) for r in sorted(chunks, key=lambda r:r["distance"])[:20]]
    hits = hybrid_search.rrf_fusion([sparse, dense])[:body.top_k]
    return with_locations(db, hits)


def with_locations(db, hits):
    positions = (select(ChunkPage.chunk_id, Page)
                 .join(Page, (Page.version_id == ChunkPage.version_id) & (Page.page == ChunkPage.page))
                 .where(ChunkPage.chunk_id.in_([h["chunk_id"] for h in hits])).order_by(Page.page))
    pages = {}
    for cid, page in db.execute(positions):
        pages.setdefault(cid, []).append(page)
    result = []
    for hit in hits:
        sources = pages.get(hit["chunk_id"], [])
        if not sources:
            continue
        locations = [dict(page=p.page, paragraph=locate(p, hit["content"])) for p in sources]
        first = next((x for x in locations if x["paragraph"]), locations[0])
        hit["quote"] = hit.pop("content")
        result.append({**hit, **first, "locations": locations})
    return result


def routes(current_user, session):
    router = APIRouter(tags=["search"])

    @router.post("/search")
    def search(body: Search, user=Depends(current_user), db=Depends(session)):
        return retrieve(db, user.id, body)

    return router
