"""One optional read-only lookup. The model never supplies a document or user ID."""
from time import monotonic
from typing import Literal, TypedDict
from uuid import UUID

from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select

from .models import Chunk, Document, Publication
from .search import Search, retrieve, with_locations


class Lookup(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    tool: Literal["neighbors", "section", "search"]
    target: str = Field(min_length=1, max_length=160, pattern=r"^[^\x00-\x1f]+$")


def lookup(db, uid, q, batch, action, sources):
    if action.tool == "search":
        request = Search(doc_id=q.doc_id, version=q.version, query=action.target, top_k=10)
        return retrieve(db, uid, request), action.target

    stmt = (select(Document.id.label("doc_id"), Document.filename, Chunk.version_id.label("version"),
                   Chunk.id.label("chunk_id"), Chunk.heading, Chunk.content, Chunk.chunk_index)
            .select_from(Document).join(Publication, Publication.document_id == Document.id)
            .join(Chunk, Chunk.batch_id == Publication.batch_id)
            .where(Document.owner_id == uid, Document.id == q.doc_id, Document.deleted_at.is_(None),
                   Publication.version_id == q.version, Publication.batch_id == batch))
    label = action.target
    if action.tool == "neighbors":
        anchor = sources.get(action.target)
        if not anchor:
            raise ValueError("unknown anchor")
        center = db.execute(stmt.where(Chunk.id == UUID(str(anchor["chunk_id"])))).one_or_none()
        if not center:
            raise ValueError("stale anchor")
        index = center.chunk_index
        # Chunk numbers can have holes. Take the nearest non-empty chunk on each side.
        rows = [db.execute(stmt.where(Chunk.chunk_index > index).order_by(Chunk.chunk_index).limit(1)).first(),
                db.execute(stmt.where(Chunk.chunk_index < index).order_by(Chunk.chunk_index.desc()).limit(1)).first()]
        label = f"第 {anchor['page']} 页 · {action.target}"
    else:
        rows = db.execute(stmt.where(Chunk.heading.icontains(action.target, autoescape=True))
                          .order_by(Chunk.chunk_index).limit(10)).all()
    return with_locations(db, [dict(row._mapping) for row in rows if row]), label


class State(TypedDict, total=False):
    sources: dict
    facts: list
    gap: str | None
    action: Lookup | None
    calls: int
    trace: list
    usage: dict
    stop: str


def run(sources, *, ask, read, check, excerpt, deadline, cancelled=lambda: False):
    """Acyclic graph. Only the first pass is allowed to propose a tool."""
    def interrupt():
        if cancelled():
            return "cancelled"
        if monotonic() >= deadline:
            return "deadline"
        return None

    def model(state):
        first = state["calls"] == 0
        if reason := interrupt():
            return {"stop": reason, "action": None}
        try:
            raw, usage = ask(state["sources"], first)
        except HTTPException:
            raise
        except Exception:
            if reason := interrupt():
                return dict(stop=reason, calls=state["calls"]+1, action=None)
            if first:
                raise
            return {"stop": "model_failed", "calls": 2, "action": None}
        totals = dict(state["usage"])
        for k, v in usage.items():
            if isinstance(v, int):
                totals[k] = totals.get(k, 0) + v
        change = dict(usage=totals, calls=state["calls"]+1, action=None)
        if reason := interrupt():
            return dict(change, stop=reason)
        facts, gap, action = check(raw, state["sources"])
        if not first and (not facts or gap in ("invalid_format", "invalid_citation", "invalid_tool")):
            return dict(change, stop=gap or "missing_evidence")
        change.update(facts=facts, gap=gap)
        if not action or gap != "missing_evidence":
            return dict(change, stop=gap or "complete")
        if not first:
            return dict(change, stop="lookup_limit")
        if totals.get("total_tokens", 0) >= 12000:
            return dict(change, stop="token_limit")
        return dict(change, action=action)

    def tool(state):
        action = state["action"]
        if reason := interrupt():
            return {"stop": reason}
        label = action.target
        try:
            rows, label = read(action, state["sources"])
        except HTTPException as exc:
            if exc.status_code != 503:
                raise
            return {"stop": "lookup_failed", "trace": [dict(tool=action.tool, target=label, count=0)]}
        except (ValidationError, ValueError):
            return {"stop": "invalid_tool"}
        if reason := interrupt():
            return {"stop": reason}
        seen = {str(h["chunk_id"]) for h in state["sources"].values()}
        extra = []
        for row in rows:
            cid = str(row["chunk_id"])
            if cid not in seen:
                extra.append(row)
                seen.add(cid)
            if len(extra) == 2:
                break
        trace = [dict(tool=action.tool, target=label, count=len(extra))]
        if not extra:
            return dict(trace=trace, stop="no_new_evidence")
        # Keep all initial IDs stable for the final check, even when ranks change.
        return dict(trace=trace, sources={**state["sources"], **excerpt(extra, start=6)}, stop="")

    graph = StateGraph(State)
    graph.add_node("assess", model)
    graph.add_node("lookup", tool)
    graph.add_node("synthesize", model)
    graph.add_edge(START, "assess")
    graph.add_conditional_edges("assess", lambda s: "lookup" if s.get("action") else END)
    graph.add_conditional_edges("lookup", lambda s: END if s["stop"] else "synthesize")
    graph.add_edge("synthesize", END)
    return graph.compile().invoke(dict(sources=sources, facts=[], gap="missing_evidence",
                                       usage={}, trace=[], calls=0, stop=""))
