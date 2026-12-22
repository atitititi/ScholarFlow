"""Publish complete local BGE-M3 indexes for parsed private versions."""
import argparse
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from experiments.retrieval import bm25_search, chunker, dense_search
from .app.db import create_db_engine
from .app.models import Batch, Chunk, ChunkPage, Document, ImportSource, Job, Page, Publication, Version
from .app.search import encode


def pending():
    return (select(Version.id, Document.id, ImportSource.page_count)
            .join(Document, Document.id == Version.document_id)
            .join(ImportSource, ImportSource.version_id == Version.id)
            .join(Job, Job.id == ImportSource.job_id)
            .outerjoin(Publication, Publication.document_id == Document.id)
            .where(Document.deleted_at.is_(None), Job.state == "done", Publication.document_id.is_(None)))


def publish(engine, version, encoder=encode):
    stmt = pending().where(Version.id == version)
    with Session(engine) as db:
        source = db.execute(stmt).first()
        if not source:
            return 0
        pages = db.execute(select(Page.page, Page.markdown).where(Page.version_id == version)
                           .order_by(Page.page)).all()
    if [n for n, _ in pages] != list(range(1, source.page_count + 1)):
        raise ValueError("incomplete pages")
    pieces = []
    for n, markdown in pages:
        # Physical page comes from the DB, never from anchor text inside a PDF.
        sections = chunker.split_by_heading(markdown)
        for _, c in bm25_search.valid_chunks(chunker.split_into_chunks(sections)):
            pieces.append((n, c))
    if not pieces:
        raise ValueError("no searchable text")
    vectors = encoder([chunker.retrieval_text(c) for _, c in pieces])
    with Session(engine) as db, db.begin():
        row = db.execute(stmt.with_for_update(of=Document)).first()
        if not row or db.get(Publication, row[1]):
            return 0
        batch = Batch(version_id=version, model=dense_search.MODEL_NAME, chunker_version="page-v1")
        db.add(batch)
        db.flush()
        rows = [Chunk(version_id=version, batch_id=batch.id, chunk_index=i,
                      heading=c["heading"], content=c["content"], caption=c.get("caption", ""),
                      chunk_type=c["type"], embedding=v)
                for i, ((_, c), v) in enumerate(zip(pieces, vectors, strict=True))]
        db.add_all(rows)
        db.flush()
        db.add_all(ChunkPage(version_id=version, chunk_id=r.id, page=n)
                   for r, (n, _) in zip(rows, pieces, strict=True))
        db.flush()
        db.add(Publication(document_id=row[1], version_id=version, batch_id=batch.id))
    return len(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", type=UUID)
    args = parser.parse_args()
    engine = create_db_engine()
    with Session(engine) as db:
        ids = [args.version] if args.version else db.scalars(pending()).all()
    failures = 0
    for vid in ids:
        try:
            print(vid, publish(engine, vid), "chunks published")
        except (ValueError, OSError, RuntimeError, KeyError, IndexError, TypeError) as exc:
            failures += 1
            print(vid, "not published", type(exc).__name__)
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
