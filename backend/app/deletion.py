"""Revoke a private document, then remove the original with a durable retry record."""
from datetime import datetime, timezone
import hashlib
import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .imports import key_digest, locked_owner, storage, storage_root
from .models import (Batch, Chunk, ChunkPage, Comparison, Document, FileCleanup,
                     ImportSource, Job, Page, Publication, RequestKey, ResearchTurn,
                     RetiredKey, Version)


def root_id():
    return hashlib.sha256(str(storage_root().absolute()).encode()).hexdigest()


def cleanup(engine, uid, digest):
    """Serialize file removal with upload so a fresh import cannot lose its PDF."""
    with Session(engine) as db, db.begin():
        locked_owner(db, uid)
        task = db.get(FileCleanup, (uid, digest, root_id()), with_for_update=True)
        if not task:
            return True
        if not re.fullmatch("[0-9a-f]{64}", digest):
            return False
        live = db.scalar(select(Version.id).where(Version.owner_id == uid, Version.sha256 == digest))
        if live is None:
            folder = storage(uid)
            try:
                if folder.resolve() != folder.parent.resolve() / str(uid):
                    return False
                (folder / (digest + ".pdf")).unlink(missing_ok=True)
            except OSError:
                return False
        db.delete(task)
        return True


def retry_files(engine):
    with Session(engine) as db:
        tasks = db.execute(select(FileCleanup.owner_id, FileCleanup.digest)
                           .where(FileCleanup.root_id == root_id())).all()
    return sum(not cleanup(engine, uid, digest) for uid, digest in tasks)


def revoke(db, uid, doc_id, version):
    locked_owner(db, uid)
    doc = db.scalar(select(Document).where(Document.id == doc_id, Document.owner_id == uid,
                                          Document.deleted_at.is_(None)).with_for_update())
    if not doc:
        raise HTTPException(404, "not_found")
    versions = dict(db.execute(select(Version.id, Version.sha256).where(
        Version.document_id == doc_id, Version.owner_id == uid)).all())
    pub = db.get(Publication, doc_id)
    if version not in versions or (pub and pub.version_id != version):
        raise HTTPException(409, "stale_version")

    doc.deleted_at = datetime.now(timezone.utc)
    doc.filename = ""
    db.flush()
    ids = list(versions)
    jobs = select(Job.id).where(Job.version_id.in_(ids))
    keys = db.scalars(select(RequestKey.key).where(RequestKey.owner_id == uid,
                       RequestKey.action == "upload", RequestKey.job_id.in_(jobs))).all()
    for key in keys:
        db.execute(insert(RetiredKey).values(owner_id=uid, key_digest=key_digest("upload", key))
                   .on_conflict_do_nothing())
    db.execute(delete(RequestKey).where(RequestKey.owner_id == uid, RequestKey.job_id.in_(jobs)))
    # Both snapshots contain only serialized IDs. Never match arbitrary question or answer text.
    marker = f'"{doc_id}"'
    retired = db.scalars(delete(ResearchTurn).where(ResearchTurn.owner_id == uid,
                         ResearchTurn.scope_snapshot.contains(marker)).returning(ResearchTurn.key)).all()
    if retired:
        db.execute(insert(RetiredKey).on_conflict_do_nothing(),
                   [dict(owner_id=uid, key_digest=key_digest("research", key)) for key in retired])
    db.execute(delete(Comparison).where(Comparison.owner_id == uid, Comparison.document_ids.contains(marker)))
    # Page deletion cascades to translations, keys and reading progress. Batch deletion
    # also removes the single-paper chat turns referencing that exact batch.
    for model in (Publication, ChunkPage, Chunk, Batch, ImportSource, Job, Page):
        db.execute(delete(model).where(model.version_id.in_(ids)))
    db.execute(delete(Version).where(Version.id.in_(ids)))
    digests = set(versions.values())
    for digest in digests:
        db.execute(insert(FileCleanup).values(owner_id=uid, digest=digest, root_id=root_id())
                   .on_conflict_do_nothing())
    db.commit()
    return digests


def routes(current_user, session):
    router = APIRouter(tags=["imports"])

    @router.delete("/documents/{doc_id}", status_code=204)
    def remove(doc_id: UUID, version: UUID, user=Depends(current_user), db=Depends(session)):
        uid = user.id
        digests = revoke(db, uid, doc_id, version)
        pending = sum(not cleanup(db.get_bind(), uid, digest) for digest in digests)
        return Response(status_code=204, headers={"X-File-Cleanup": "pending" if pending else "done"})

    return router
