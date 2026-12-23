"""Local, resumable PDF parser. Run separately from FastAPI."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import re
import time
from uuid import uuid4

import httpx
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .app.db import create_db_engine
from .app.deletion import retry_files
from .app.imports import storage
from .app.models import Document, ImportSource, Job, Page, Version

LEASE = timedelta(minutes=6)


def now():
    return datetime.now(timezone.utc)


def decode(raw, number, total):
    marker = f'<a id="pdf-page-{number}"></a>'
    lines = raw.strip().splitlines()
    if (len(lines) < 3 or lines[0] != marker or lines[1]
            or not re.fullmatch(rf"\[PDF 第 {number} 页 / 共 {total} 页\]\(\./[^#]+#page={number}\)", lines[2])
            or raw.count('<a id="pdf-page-') != 1 or "\x00" in raw):
        raise ValueError("invalid OCR page")
    return "\n".join(lines[3:]).strip()


def run_one(engine, recognize, job_id=None, *, index=False):
    active = (select(Job, Version, ImportSource)
              .join(Version, Version.id == Job.version_id)
              .join(Document, Document.id == Version.document_id)
              .join(ImportSource, ImportSource.version_id == Version.id)
              .where(Document.deleted_at.is_(None), ImportSource.job_id == Job.id))
    token = uuid4()
    with Session(engine) as db, db.begin():
        stmt = active.where(Job.state == "pending")
        if job_id:
            stmt = stmt.where(Job.id == job_id)
        row = db.execute(stmt.order_by(Job.id).limit(1).with_for_update(skip_locked=True)).first()
        if not row:
            return False
        job, version, source = row
        jid, vid, total = job.id, version.id, source.page_count
        digest = version.sha256
        path = storage(version.owner_id) / (digest + ".pdf")
        existing = set(db.scalars(select(Page.page).where(Page.version_id == vid)))
        job.state, job.lease_token, job.lease_until = "running", token, now() + LEASE

    def record(number=None, body=None, error=None):
        with Session(engine) as db, db.begin():
            current = db.scalar(active.where(Job.id == jid).with_for_update())
            if not current or current.lease_token != token or current.lease_until <= now():
                return False
            if number is not None:
                db.add(Page(version_id=vid, page=number, markdown=body))
                current.lease_until = now() + LEASE
            else:
                current.state = "failed" if error else "done"
                current.error_code = error
                current.lease_token = current.lease_until = None
            return True

    try:
        payload = path.read_bytes()
        if hashlib.sha256(payload).hexdigest() != digest:
            return record(error="source_changed")
        for n in range(1, total + 1):
            if n not in existing:
                body = decode(recognize(payload, n), n, total)
                if not record(n, body):
                    return True
    except OSError:
        record(error="source_unavailable")
    except httpx.HTTPError:
        record(error="ocr_unavailable")
    except ValueError:
        record(error="invalid_ocr_page")
    else:
        if record() and index:
            from .indexer import publish
            try:
                publish(engine, vid)
            except (ValueError, OSError, RuntimeError, KeyError, IndexError, TypeError) as exc:
                print("OCR complete, index pending:", vid, type(exc).__name__, flush=True)
    return True


DESKTOP_LOCK = 81230093


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--index", action="store_true", help="Index each newly parsed PDF locally")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--cleanup-only", action="store_true")
    args = parser.parse_args()
    engine = create_db_engine()
    if args.cleanup_only:
        print("pending files:", retry_files(engine))
        return
    if engine.url.database == "scholarflow_local" and not args.once:
        with engine.connect() as guard:
            if not guard.scalar(text("select pg_try_advisory_lock(:k)"), {"k": DESKTOP_LOCK}):
                raise SystemExit("Desktop worker already running")
            guard.commit()
            try:
                consume(engine, args)
            finally:
                guard.execute(text("select pg_advisory_unlock(:k)"), {"k": DESKTOP_LOCK})
    else:
        consume(engine, args)


def consume(engine, args):
    with httpx.Client(base_url="http://127.0.0.1:8081", trust_env=False, timeout=300) as client:
        def recognize(data, n):
            return client.post("/ocr/pdf", params={"start_page": n, "end_page": n},
                               files={"file": ("source.pdf", data, "application/pdf")}).raise_for_status().text

        while True:
            retry_files(engine)
            try:
                online = client.get("/health", timeout=3).raise_for_status().json()["backend"] == "paddleocr"
            except (httpx.HTTPError, ValueError, KeyError):
                online = False
            worked = online and run_one(engine, recognize, index=args.index)
            if args.once:
                print("processed" if worked else "idle" if online else "OCR offline")
                return
            if not worked:
                time.sleep(5)


if __name__ == "__main__":
    main()
