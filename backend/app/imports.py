"""Private import, persistent idempotency and task ownership for DEV-02."""
from datetime import datetime, timezone
import hashlib
import json
import os
from .shelf import blocks as page_blocks, readable
from pathlib import Path, PureWindowsPath
import subprocess
import sys
from tempfile import NamedTemporaryFile
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, UploadFile
from pydantic import BaseModel
from fastapi.responses import FileResponse
from sqlalchemy import select

from .models import Document, ImportSource, Job, Page, Publication, RequestKey, RetiredKey, User, Version

LIMIT = 50 * 1024 * 1024
KEY = Annotated[str, Header(alias="Idempotency-Key", pattern=r"^\S{1,100}$")]


class Status(BaseModel):
    doc_id: UUID
    filename: str
    version: UUID
    job_id: UUID
    kind: str = "import"
    state: str
    error: str | None
    page_count: int
    textless_pages: list[int]


class DocumentStatus(Status):
    indexed: bool


def storage_root():
    return Path(os.environ.get("SCHOLARFLOW_STORAGE", Path.home() / ".scholarflow" / "private"))


def storage(uid):
    return storage_root() / str(uid)


def key_digest(action, key):
    return hashlib.sha256((action + ":" + key).encode()).hexdigest()


def inspect_upload(file, target):
    digest = hashlib.sha256()
    while block := file.file.read(1024 * 1024):
        if target.tell() + len(block) > LIMIT:
            raise HTTPException(413, "too_large")
        if not target.tell() and not block.startswith(b"%PDF-"):
            raise HTTPException(422, "invalid_pdf")
        digest.update(block)
        target.write(block)
    if not target.tell():
        raise HTTPException(422, "invalid_pdf")
    target.flush()
    os.fsync(target.fileno())
    return digest.hexdigest()


def probe(path):
    try:
        result = subprocess.run([sys.executable, "-B", "-m", "backend.app.pdf_probe", str(path)],
                                capture_output=True, timeout=30, check=True)
        meta = json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "pdf_check_timeout") from None
    except (subprocess.CalledProcessError, ValueError):
        raise HTTPException(422, "unreadable_pdf") from None
    if "error" in meta:
        raise HTTPException(413 if meta["error"] == "too_many_pages" else 422, meta["error"])
    return meta


def locked_owner(db, uid):
    # Serialize only the short write phase per owner, across API processes.
    db.execute(select(User.id).where(User.id == uid).with_for_update()).scalar_one()


def scoped(uid):
    return (select(Document, Version, ImportSource, Job)
            .join(Version, Version.document_id == Document.id)
            .join(ImportSource, ImportSource.version_id == Version.id)
            .join(Job, Job.version_id == Version.id)
            .where(Document.owner_id == uid, Document.deleted_at.is_(None)))


def find_job(db, uid, job_id, lock=False):
    stmt = scoped(uid).where(Job.id == job_id)
    row = db.execute(stmt.with_for_update() if lock else stmt).one_or_none()
    if row is None:
        raise HTTPException(404, "not_found")
    return row


def describe(doc, version, source, job):
    state = "ready" if job.state == "done" else job.state
    error = job.error_code
    if state == "running" and job.lease_until <= datetime.now(timezone.utc):
        state, error = "failed", "worker_interrupted"
    return Status(doc_id=doc.id, filename=doc.filename, version=version.id,
                  job_id=job.id, state=state, error=error, page_count=source.page_count,
                  textless_pages=json.loads(source.textless_pages))


def replay(db, uid, action, key, fingerprint):
    record = db.get(RequestKey, (uid, action, key))
    if record and record.fingerprint != fingerprint:
        raise HTTPException(409, "key_conflict")
    return record


def save(db, uid, key, digest, path, name, meta):
    locked_owner(db, uid)
    if db.get(RetiredKey, (uid, key_digest("upload", key))):
        raise HTTPException(409, "retired_upload")
    previous = replay(db, uid, "upload", key, digest)
    found = db.scalar(select(Version).where(Version.owner_id == uid, Version.sha256 == digest)
                      .order_by(Version.id).limit(1))
    if found:
        version = found
        doc = db.get(Document, version.document_id, with_for_update=True)
        if doc.deleted_at:
            raise HTTPException(409, "deleted_version")
    else:
        doc = Document(owner_id=uid, filename=name)
        db.add(doc)
        db.flush()
        version = Version(document_id=doc.id, owner_id=uid, sha256=digest, parser_version="pdf-v1")
        db.add(version)
        db.flush()
    source = db.get(ImportSource, version.id)
    if not source:
        pub = db.get(Publication, doc.id)
        state = "done" if pub and pub.version_id == version.id else "pending"
        job = Job(version_id=version.id, state=state)
        db.add(job)
        db.flush()
        source = ImportSource(version_id=version.id, job_id=job.id, page_count=meta["pages"],
                              textless_pages=json.dumps(meta["empty"]))
        db.add(source)
    else:
        job = db.get(Job, source.job_id)
    if not previous:
        db.add(RequestKey(owner_id=uid, action="upload", key=key, fingerprint=digest, job_id=job.id))
    db.flush()
    # Filename is display-only. A retry after a crash reuses the same physical path.
    final = path.parent / (digest + ".pdf")
    if not final.exists():
        path.replace(final)
    return describe(doc, version, source, job)


def routes(current_user, session):
    router = APIRouter(tags=["imports"])

    @router.post("/documents", status_code=202)
    def upload(file: UploadFile, key: KEY, user=Depends(current_user), db=Depends(session)) -> Status:
        uid = user.id
        db.commit()  # Do not keep an auth transaction open during PDF inspection.
        name = PureWindowsPath(file.filename or "paper.pdf").name
        if not name or len(name) > 255 or any(ord(c) < 32 for c in name):
            raise HTTPException(422, "invalid_filename")
        folder = storage(uid)
        try:
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            tmp = NamedTemporaryFile(dir=folder, delete=False, suffix=".pdf.part")
            path = Path(tmp.name)
            try:
                with tmp as out:
                    digest = inspect_upload(file, out)
                meta = probe(path)
                with db.begin():
                    return save(db, uid, key, digest, path, name, meta)
            finally:
                path.unlink(missing_ok=True)
        except OSError:
            raise HTTPException(503, "storage_unavailable") from None

    @router.get("/documents")
    def documents(offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100),
                  user=Depends(current_user), db=Depends(session)) -> list[Status]:
        stmt = scoped(user.id).where(Job.id == ImportSource.job_id).order_by(Document.id, Version.id)
        return [describe(*r) for r in db.execute(stmt.offset(offset).limit(limit))]

    @router.get("/documents/{doc_id}")
    def document(doc_id: UUID, user=Depends(current_user), db=Depends(session)) -> DocumentStatus:
        row = db.execute(scoped(user.id).where(Document.id == doc_id, Job.id == ImportSource.job_id)).first()
        if not row:
            raise HTTPException(404, "not_found")
        pub = db.get(Publication, doc_id)
        return DocumentStatus(**describe(*row).model_dump(), indexed=bool(pub and pub.version_id == row[1].id))

    @router.get("/documents/{doc_id}/pages/{page}")
    def read_page(doc_id: UUID, version: UUID, page: int, user=Depends(current_user), db=Depends(session)):
        source = readable(db, user.id, doc_id, version).ImportSource
        if not 1 <= page <= (source.page_count if source else 2147483647):
            raise HTTPException(404, "not_found")
        saved = db.get(Page, (version, page))
        if not saved:
            raise HTTPException(404, "missing_page")
        blocks = page_blocks(saved)
        warning = "empty_ocr" if not blocks else "no_text_layer" if source and page in json.loads(source.textless_pages) else None
        return dict(version=version, page=page, blocks=blocks, warning=warning)

    @router.get("/documents/{doc_id}/original")
    def original(doc_id: UUID, version: UUID, user=Depends(current_user), db=Depends(session)):
        v = readable(db, user.id, doc_id, version).Version
        path = storage(user.id) / (v.sha256 + ".pdf")
        if not path.is_file():
            raise HTTPException(404, "source_unavailable")
        return FileResponse(path, media_type="application/pdf", filename="paper.pdf", content_disposition_type="inline")

    @router.get("/jobs/{job_id}")
    def status(job_id: UUID, user=Depends(current_user), db=Depends(session)):
        from . import translations
        translation = translations.find(db, user.id, job_id)
        if translation:
            return translations.describe(*translation)
        return describe(*find_job(db, user.id, job_id))

    @router.post("/jobs/{job_id}/cancel")
    def cancel(job_id: UUID, user=Depends(current_user), db=Depends(session)) -> Status:
        row = find_job(db, user.id, job_id, lock=True)
        job = row.Job
        if job.state not in ("pending", "running", "cancelled"):
            raise HTTPException(409, "already_finished")
        job.state, job.lease_token, job.lease_until = "cancelled", None, None
        result = describe(*row)
        db.commit()
        return result

    @router.post("/jobs/{job_id}/retry", status_code=202)
    def retry(job_id: UUID, key: KEY, user=Depends(current_user), db=Depends(session)) -> Status:
        uid = user.id
        locked_owner(db, uid)
        doc, version, source, job = find_job(db, uid, job_id, lock=True)
        old = replay(db, uid, "retry", key, str(job_id))
        if old:
            return describe(*find_job(db, uid, old.job_id))
        status = describe(doc, version, source, job)
        if source.job_id != job_id or status.state not in ("cancelled", "failed"):
            raise HTTPException(409, "not_retryable")
        if job.state == "running":
            job.state, job.error_code = "failed", "worker_interrupted"
            job.lease_token = job.lease_until = None
        new = Job(version_id=version.id)
        db.add(new)
        db.flush()
        source.job_id = new.id
        db.add(RequestKey(owner_id=uid, action="retry", key=key, fingerprint=str(job_id), job_id=new.id))
        result = describe(doc, version, source, new)
        db.commit()
        return result

    return router
