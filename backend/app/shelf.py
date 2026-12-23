"""Reading state is independent of the current search index."""
import re
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert

from .models import Document, ImportSource, Job, Page, Publication, Reading, ShelfPreference, Version

State = Literal["unread", "reading", "read"]
Selection = Literal["all", "unread", "reading", "read"]


class Mark(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: State


class PublicationYear(BaseModel):
    model_config = ConfigDict(extra="forbid")
    year: int | None = Field(strict=True, ge=1000, le=date.today().year)


class Position(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: int = Field(ge=1, le=2147483647, strict=True)
    paragraph: int = Field(ge=0, le=2147483647, strict=True)


def blocks(saved):
    body = re.sub(r"^\s*\[PDF 第 \d+ 页 / 共 \d+ 页\]\([^\n]*\)\s*", "", saved.markdown).strip()
    return [{"id": f"{saved.version_id}-{saved.page}-{i}", "text": part}
            for i, part in enumerate(re.split(r"\n\s*\n", body), 1) if part]


def availability():
    """Use the same import state for the picker and the research snapshot."""
    return case(
        (Publication.version_id.is_not(None), "indexed"),
        (Job.state == "failed", "parse_failed"),
        ((Job.state == "running") & (Job.lease_until <= func.now()), "parse_failed"),
        (Job.state == "cancelled", "parse_cancelled"),
        (Job.state == "running", "parsing"),
        (Job.state == "pending", "queued"),
        else_="unindexed",
    ).label("availability")


def owned(uid):
    return (select(Document, Version, ImportSource, Job, Publication)
            .join(Version, Document.id == Version.document_id)
            .outerjoin(ImportSource, ImportSource.version_id == Version.id)
            .outerjoin(Job, Job.id == ImportSource.job_id)
            .outerjoin(Publication, Publication.version_id == Version.id)
            .where(Document.owner_id == uid, Document.deleted_at.is_(None)))


def readable(db, uid, doc_id, version):
    row = db.execute(owned(uid).where(Document.id == doc_id, Version.id == version)).one_or_none()
    if not row:
        raise HTTPException(404, "not_found")
    if not row.Publication and (not row.Job or row.Job.state != "done"):
        raise HTTPException(409, "not_parsed")
    return row


def routes(current_user, session):
    router = APIRouter(tags=["reading"])

    @router.get("/shelf")
    def shelf(selection: Selection | None = None, include_unavailable: bool = False, offset: int = Query(0, ge=0),
              limit: int = Query(50, ge=1, le=100), user=Depends(current_user), db=Depends(session)):
        pref = db.get(ShelfPreference, user.id)
        choice = selection or (pref.selection if pref else "all")
        count = (select(func.count(Page.page)).where(Page.version_id == Version.id)
                 .correlate(Version).scalar_subquery())
        state = func.coalesce(Reading.state, "unread")
        stmt = (owned(user.id).outerjoin(Reading, Reading.version_id == Version.id)
                .add_columns(Reading, func.coalesce(ImportSource.page_count, count))
                .add_columns(availability(), count)
                .order_by(Reading.updated_at.desc().nullslast(), Version.id))
        if not include_unavailable or choice != "all":
            stmt = stmt.where((Job.state == "done") | Publication.version_id.is_not(None))
        if choice != "all":
            stmt = stmt.where(state == choice)
        items = [dict(doc_id=d.id, version=v.id, filename=d.filename, page_count=n,
                      publication_year=v.publication_year,
                      state=r.state if r else "unread", page=r.page if r else None,
                      paragraph=r.paragraph if r else None, indexed=pub is not None,
                      has_source=source is not None, parsed_pages=processed, **({"availability":stage} if include_unavailable else {}))
                 for d, v, source, _, pub, r, n, stage, processed in db.execute(stmt.offset(offset).limit(limit))]
        return dict(selection=choice, items=items)

    @router.put("/documents/{doc_id}/year")
    def set_year(doc_id: UUID, version: UUID, body: PublicationYear,
                 user=Depends(current_user), db=Depends(session)):
        from .imports import locked_owner
        locked_owner(db, user.id)
        row = readable(db, user.id, doc_id, version)
        row.Version.publication_year = body.year
        db.commit()
        return {"publication_year": body.year}

    @router.put("/shelf/filter")
    def set_filter(selection: Selection, user=Depends(current_user), db=Depends(session)):
        stmt = insert(ShelfPreference).values(owner_id=user.id, selection=selection)
        db.execute(stmt.on_conflict_do_update(index_elements=["owner_id"], set_={"selection": selection}))
        db.commit()
        return {"selection": selection}

    @router.patch("/documents/{doc_id}/reading")
    def update(doc_id: UUID, version: UUID, change: Mark | Position,
               user=Depends(current_user), db=Depends(session)):
        from .imports import locked_owner
        locked_owner(db, user.id)
        readable(db, user.id, doc_id, version)
        if isinstance(change, Position):
            saved = db.get(Page, (version, change.page))
            if not saved:
                raise HTTPException(422, "invalid_position")
            size = len(blocks(saved))
            if not (1 <= change.paragraph <= size or size == change.paragraph == 0):
                raise HTTPException(422, "invalid_position")
        values = change.model_dump()
        stmt = insert(Reading).values(version_id=version, **values)
        db.execute(stmt.on_conflict_do_update(index_elements=["version_id"],
                                              set_={**values, "updated_at": func.now()}))
        db.commit()
        return values

    return router
