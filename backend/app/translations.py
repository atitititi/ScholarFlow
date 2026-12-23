"""Resumable translation by paragraph. Authentication is checked again before publishing."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .imports import KEY, locked_owner
from .models import Document, Page, Translation, TranslationKey, Version
from .search import Target
from .shelf import blocks, readable
from .translator import glossary, translator

CHECK_ERRORS = {"detail_changed", "incomplete_translation"}


class Selection(Target):
    page: int = Field(ge=1, le=2147483647, strict=True)
    paragraph: int = Field(ge=1, le=2147483647, strict=True)
    allow_external: StrictBool = False
    revision: int | None = Field(default=None, ge=0, strict=True)


class Terms(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: int = Field(ge=0, strict=True)
    terms: dict[str, str] = Field(max_length=100)

    @model_validator(mode="after")
    def valid(self):
        if len({k.casefold() for k in self.terms}) != len(self.terms):
            raise ValueError("duplicate term")
        for k,v in self.terms.items():
            if any(not t or len(t)>100 or not t.isprintable() for t in (k,v)):
                raise ValueError("invalid term")
        return self


def supported(text):
    return len(text) <= 2400 and not re.search(r"<table\b", text, re.I)


def source_sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def resolve(db, uid, body):
    version = readable(db, uid, body.doc_id, body.version).Version
    if body.revision is not None and body.revision != version.term_revision:
        raise HTTPException(409, "glossary_changed")
    saved = db.get(Page, (body.version, body.page))
    items = blocks(saved) if saved else []
    if body.paragraph > len(items):
        raise HTTPException(404, "not_found")
    item = items[body.paragraph-1]
    text = item["text"]
    if not supported(text):
        raise HTTPException(422, "unsupported_passage")
    terms = glossary(text, json.loads(version.glossary))
    return text, translator.fingerprint(item["id"], text, terms), terms, version.term_revision


def find(db, uid, job_id, lock=False):
    stmt = (select(Translation, Document.id)
            .join(Version, Version.id == Translation.version_id)
            .join(Document, Document.id == Version.document_id)
            .where(Translation.id == job_id, Document.owner_id == uid, Document.deleted_at.is_(None)))
    return db.execute(stmt.with_for_update() if lock else stmt).one_or_none()


def expired(job):
    return job.state in ("pending", "running") and (
        datetime.now(timezone.utc) - job.created_at > timedelta(seconds=120))


def describe(job, doc_id):
    lost = expired(job)
    return dict(job_id=job.id, kind="translate", doc_id=doc_id, version=job.version_id,
                page=job.page, paragraph=job.paragraph, translator=job.translator,
                state="failed" if lost else job.state, error="interrupted" if lost else job.error,
                warnings=json.loads(job.warnings), tokens=job.tokens)


def execute(engine, uid, job_id):
    with Session(engine) as db, db.begin():
        row = find(db, uid, job_id, lock=True)
        if not row or row[0].state != "pending" or expired(row[0]):
            return
        job, doc_id = row
        selection = Selection(doc_id=doc_id, version=job.version_id, page=job.page, paragraph=job.paragraph)
        source, digest, terms, _ = resolve(db, uid, selection)
        if job.fingerprint != digest:
            job.state, job.error = "failed", "source_changed"
            return
        job.state = "running"
    try:
        result = translator.translate(source, terms) if terms else translator.translate(source)
        error = None
    except TimeoutError:
        error = "timeout"
    except ValueError as exc:
        error = str(exc) if str(exc) in CHECK_ERRORS else "invalid_translation"
    except Exception:
        error = "translator_unavailable"
    with Session(engine) as db, db.begin():
        row = find(db, uid, job_id, lock=True)
        if not row or row[0].state != "running" or expired(row[0]):
            return
        job = row[0]
        if not error and resolve(db, uid, selection)[1] != digest:
            error = "source_changed"
        if error:
            job.state, job.error = "failed", error
        else:
            job.output, job.tokens = result.text, result.tokens
            job.warnings = json.dumps(result.warnings, ensure_ascii=False)
            job.state = "ready"


def matching(db, body, digest):
    job = db.scalar(select(Translation).where(Translation.version_id == body.version,
                    Translation.fingerprint == digest, Translation.state != "failed")
                    .order_by(Translation.created_at.desc()).limit(1))
    return job if job and not expired(job) else None


def routes(current_user, session):
    router = APIRouter(tags=["translation"])

    @router.put("/documents/{doc_id}/glossary")
    def set_terms(doc_id: UUID, version: UUID, body: Terms, user=Depends(current_user), db=Depends(session)):
        locked_owner(db, user.id)
        v = readable(db, user.id, doc_id, version).Version
        if v.term_revision != body.revision:
            raise HTTPException(409, "glossary_changed")
        if json.loads(v.glossary) != body.terms:
            v.glossary = json.dumps(body.terms, ensure_ascii=False, sort_keys=True)
            v.term_revision += 1
        revision = v.term_revision
        db.commit()
        return {"revision": revision}

    @router.get("/documents/{doc_id}/translation-plan")
    def plan(doc_id: UUID, version: UUID, user=Depends(current_user), db=Depends(session)):
        v = readable(db, user.id, doc_id, version).Version
        terms = json.loads(v.glossary)
        latest, history = {}, {}
        jobs = select(Translation).where(Translation.version_id == version).order_by(Translation.created_at)
        for job in db.scalars(jobs):
            latest[job.fingerprint] = job
            if job.state == "ready":
                history[job.page,job.paragraph] = job
        items = []
        pages = select(Page).where(Page.version_id == version).order_by(Page.page)
        empty_pages = []
        for page in db.scalars(pages):
            entries = blocks(page)
            if not entries:
                empty_pages.append(page.page)
            for i,item in enumerate(entries,1):
                text = item["text"]
                digest = translator.fingerprint(item["id"], text, terms)
                job = latest.get(digest)
                old = history.get((page.page,i))
                state = "missing"
                if not supported(text):
                    state = "unsupported"
                elif job:
                    state = "failed" if expired(job) else job.state
                elif old:
                    state = "stale"
                items.append(dict(page=page.page, paragraph=i, state=state,
                                  job_id=job.id if job else None,
                                  previous=old.id if old and old.fingerprint != digest else None,
                                  translator=job.translator if job else None))
        return dict(terms=terms, revision=v.term_revision, translator=translator.version,
                    total=len(items), ready=sum(i["state"]=="ready" for i in items),
                    empty_pages=empty_pages, items=items)

    @router.post("/translate", status_code=202)
    def translate(body: Selection, key: KEY, tasks: BackgroundTasks, request: Request,
                  user=Depends(current_user), db=Depends(session)):
        uid = user.id
        locked_owner(db, uid)
        source, digest, _, revision = resolve(db, uid, body)
        previous = db.get(TranslationKey, (uid, key))
        if previous:
            row = find(db, uid, previous.job_id)
            if not row or row[0].fingerprint != digest:
                raise HTTPException(409, "key_conflict")
            return describe(*row)
        job = matching(db, body, digest)
        if not job:
            if not body.allow_external:
                raise HTTPException(403, "external_consent_required")
            job = Translation(version_id=body.version, page=body.page, paragraph=body.paragraph,
                              fingerprint=digest, source_sha=source_sha(source),
                              translator=f"{translator.version} · 术语 v{revision}", state="pending")
            db.add(job)
            db.flush()
            tasks.add_task(execute, request.app.state.engine, uid, job.id)
        db.add(TranslationKey(owner_id=uid, key=key, job_id=job.id))
        response = describe(job, body.doc_id)
        db.commit()
        return response

    @router.get("/translations")
    def cached(doc_id: UUID, version: UUID, page: int = Query(..., ge=1, le=2147483647), paragraph: int = Query(..., ge=1, le=2147483647),
               user=Depends(current_user), db=Depends(session)):
        body = Selection(doc_id=doc_id, version=version, page=page, paragraph=paragraph)
        _, digest, _, _ = resolve(db, user.id, body)
        job = matching(db, body, digest)
        return describe(job, body.doc_id) if job else None

    @router.get("/jobs/{job_id}/export")
    def export(job_id: UUID, user=Depends(current_user), db=Depends(session)):
        row = find(db, user.id, job_id)
        if not row:
            raise HTTPException(404, "not_found")
        job, doc_id = row
        if job.state != "ready":
            raise HTTPException(409, "not_exportable")
        body = Selection(doc_id=doc_id, version=job.version_id, page=job.page, paragraph=job.paragraph)
        source, digest, terms, _ = resolve(db, user.id, body)
        if job.source_sha is not None and job.source_sha != source_sha(source):
            raise HTTPException(409, "source_changed")
        return dict(**describe(*row), original=source, translation=job.output,
                    current=digest == job.fingerprint)

    return router
