"""Reading state is independent of the current search index."""
import re
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from .models import Document, ImportSource, Job, Page, Publication, Reading, ShelfPreference, Version

State = Literal["unread", "reading", "read"]
Selection = Literal["all", "unread", "reading", "read"]


class Mark(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: State


class Position(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: int = Field(ge=1, le=2147483647, strict=True)
    paragraph: int = Field(ge=0, le=2147483647, strict=True)


def blocks(saved):
    body = re.sub(r"^\s*\[PDF 第 \d+ 页 / 共 \d+ 页\]\([^\n]*\)\s*", "", saved.markdown).strip()
    return [{"id": f"{saved.version_id}-{saved.page}-{i}", "text": part}
            for i, part in enumerate(re.split(r"\n\s*\n", body), 1) if part]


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
    def shelf(selection: Selection | None = None, offset: int = Query(0, ge=0),
              limit: int = Query(50, ge=1, le=100), user=Depends(current_user), db=Depends(session)):
        pref = db.get(ShelfPreference, user.id)
        choice = selection or (pref.selection if pref else "all")
        count = (select(func.count(Page.page)).where(Page.version_id == Version.id)
                 .correlate(Version).scalar_subquery())
        state = func.coalesce(Reading.state, "unread")
        stmt = (owned(user.id).outerjoin(Reading, Reading.version_id == Version.id)
                .add_columns(Reading, func.coalesce(ImportSource.page_count, count))
                .where((Job.state == "done") | Publication.version_id.is_not(None))
                .order_by(Reading.updated_at.desc().nullslast(), Version.id))
        if choice != "all":
            stmt = stmt.where(state == choice)
        items = [dict(doc_id=d.id, version=v.id, filename=d.filename, page_count=n,
                      state=r.state if r else "unread", page=r.page if r else None,
                      paragraph=r.paragraph if r else None, indexed=pub is not None,
                      has_source=source is not None)
                 for d, v, source, _, pub, r, n in db.execute(stmt.offset(offset).limit(limit))]
        return dict(selection=choice, items=items)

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
