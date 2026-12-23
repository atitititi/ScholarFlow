"""DB-01. Source pages belong to versions, retrieval chunks belong to index batches."""
from datetime import datetime
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import (CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint,
                        UniqueConstraint, text)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def primary_id():
    return mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))


class User(Base):
    __tablename__ = "users"
    id: Mapped[UUID] = primary_id()
    username: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str | None] = mapped_column(deferred=True)
    auth_version: Mapped[int] = mapped_column(server_default="1")


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[UUID] = primary_id()
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    filename: Mapped[str]
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("owner_id", "id"),)


class Version(Base):
    __tablename__ = "document_versions"
    id: Mapped[UUID] = primary_id()
    owner_id: Mapped[UUID]
    document_id: Mapped[UUID]
    sha256: Mapped[str]
    parser_version: Mapped[str]
    publication_year: Mapped[int | None]
    glossary: Mapped[str] = mapped_column(server_default="{}")
    term_revision: Mapped[int] = mapped_column(server_default="0")
    __table_args__ = (
        ForeignKeyConstraint(["owner_id", "document_id"], ["documents.owner_id", "documents.id"]),
        UniqueConstraint("owner_id", "sha256", "parser_version"),
        UniqueConstraint("document_id", "id"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'"),
    )


class Page(Base):
    __tablename__ = "pages"
    version_id: Mapped[UUID] = mapped_column(ForeignKey("document_versions.id"), primary_key=True)
    page: Mapped[int] = mapped_column(primary_key=True)
    markdown: Mapped[str]
    __table_args__ = (CheckConstraint("page > 0"),)


class Reading(Base):
    # A private version has exactly one owner, enforced by Version's composite FK.
    __tablename__ = "reading_progress"
    version_id: Mapped[UUID] = mapped_column(ForeignKey("document_versions.id", ondelete="CASCADE"), primary_key=True)
    state: Mapped[str] = mapped_column(server_default="unread")
    page: Mapped[int | None]
    paragraph: Mapped[int | None]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    __table_args__ = (
        ForeignKeyConstraint(["version_id", "page"], ["pages.version_id", "pages.page"], ondelete="CASCADE"),
        CheckConstraint("state IN ('unread','reading','read')"),
        CheckConstraint("(page IS NULL AND paragraph IS NULL) OR "
                        "(page IS NOT NULL AND page > 0 AND paragraph IS NOT NULL AND paragraph >= 0)"),
    )


class ShelfPreference(Base):
    __tablename__ = "shelf_preferences"
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    selection: Mapped[str]
    __table_args__ = (CheckConstraint("selection IN ('all','unread','reading','read')"),)


class Batch(Base):
    __tablename__ = "index_batches"
    id: Mapped[UUID] = primary_id()
    version_id: Mapped[UUID] = mapped_column(ForeignKey("document_versions.id"))
    model: Mapped[str]
    chunker_version: Mapped[str]
    __table_args__ = (UniqueConstraint("version_id", "id"),)


class Chunk(Base):
    __tablename__ = "chunks"
    id: Mapped[UUID] = primary_id()
    version_id: Mapped[UUID]
    batch_id: Mapped[UUID]
    chunk_index: Mapped[int]
    heading: Mapped[str]
    content: Mapped[str]
    caption: Mapped[str]
    chunk_type: Mapped[str]
    embedding = mapped_column(Vector(1024), nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(["version_id", "batch_id"], ["index_batches.version_id", "index_batches.id"]),
        UniqueConstraint("batch_id", "chunk_index"),
        UniqueConstraint("version_id", "id"),
        CheckConstraint("chunk_index >= 0"),
    )


class ChunkPage(Base):
    __tablename__ = "chunk_pages"
    chunk_id: Mapped[UUID] = mapped_column(primary_key=True)
    version_id: Mapped[UUID]
    page: Mapped[int] = mapped_column(primary_key=True)
    __table_args__ = (
        ForeignKeyConstraint(["version_id", "chunk_id"], ["chunks.version_id", "chunks.id"]),
        ForeignKeyConstraint(["version_id", "page"], ["pages.version_id", "pages.page"]),
    )


class Publication(Base):
    """One active batch per document. Switch only after checking completeness."""
    __tablename__ = "publications"
    document_id: Mapped[UUID] = mapped_column(primary_key=True)
    version_id: Mapped[UUID]
    batch_id: Mapped[UUID]
    __table_args__ = (
        ForeignKeyConstraint(["document_id", "version_id"], ["document_versions.document_id", "document_versions.id"]),
        ForeignKeyConstraint(["version_id", "batch_id"], ["index_batches.version_id", "index_batches.id"]),
    )


class Job(Base):
    __tablename__ = "processing_jobs"
    id: Mapped[UUID] = primary_id()
    version_id: Mapped[UUID] = mapped_column(ForeignKey("document_versions.id"))
    state: Mapped[str] = mapped_column(server_default="pending", index=True)
    lease_token: Mapped[UUID | None]
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None]
    __table_args__ = (
        CheckConstraint("state IN ('pending','running','done','failed','cancelled')"),
        UniqueConstraint("version_id", "id", name="uq_job_version_id"),
        CheckConstraint("(state = 'running' AND lease_token IS NOT NULL AND lease_until IS NOT NULL)"
                        " OR (state <> 'running' AND lease_token IS NULL AND lease_until IS NULL)"),
    )


class ImportSource(Base):
    __tablename__ = "import_sources"
    version_id: Mapped[UUID] = mapped_column(ForeignKey("document_versions.id"), primary_key=True)
    job_id: Mapped[UUID]
    page_count: Mapped[int]
    textless_pages: Mapped[str]
    __table_args__ = (
        ForeignKeyConstraint(["version_id", "job_id"], ["processing_jobs.version_id", "processing_jobs.id"]),
        CheckConstraint("page_count > 0"),
    )


class FileCleanup(Base):
    __tablename__ = "pending_file_cleanup"
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    digest: Mapped[str] = mapped_column(primary_key=True)
    root_id: Mapped[str] = mapped_column(primary_key=True)
    __table_args__ = (CheckConstraint("digest ~ '^[0-9a-f]{64}$'"),)


class RetiredKey(Base):
    # Physical name retained from migration 0009. Digests include the operation namespace.
    __tablename__ = "retired_upload_keys"
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    key_digest: Mapped[str] = mapped_column(primary_key=True)


class Comparison(Base):
    __tablename__ = "comparisons"
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    key: Mapped[str] = mapped_column(primary_key=True)
    document_ids: Mapped[str] = mapped_column(server_default="[]")
    fingerprint: Mapped[str]
    result: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class ResearchTurn(Base):
    __tablename__ = "research_turns"
    id: Mapped[UUID] = primary_id()
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    key: Mapped[str]
    fingerprint: Mapped[str]
    scope_snapshot: Mapped[str]
    previous: Mapped[UUID | None]
    question: Mapped[str]
    result: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    __table_args__ = (UniqueConstraint("owner_id", "key"),)


class ChatTurn(Base):
    __tablename__ = "chat_turns"
    id: Mapped[UUID] = primary_id()
    owner_id: Mapped[UUID]
    document_id: Mapped[UUID]
    version_id: Mapped[UUID]
    batch_id: Mapped[UUID]
    parent_id: Mapped[UUID | None]
    key: Mapped[str]
    fingerprint: Mapped[str]
    question: Mapped[str]
    result: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    __table_args__ = (
        ForeignKeyConstraint(["owner_id", "document_id"], ["documents.owner_id", "documents.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["document_id", "version_id"], ["document_versions.document_id", "document_versions.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["version_id", "batch_id"], ["index_batches.version_id", "index_batches.id"], ondelete="CASCADE"),
        UniqueConstraint("owner_id", "key"),
    )


class Translation(Base):
    __tablename__ = "translations"
    id: Mapped[UUID] = primary_id()
    version_id: Mapped[UUID]
    page: Mapped[int]
    paragraph: Mapped[int]
    fingerprint: Mapped[str] = mapped_column(index=True)
    translator: Mapped[str]
    source_sha: Mapped[str | None]
    state: Mapped[str]
    output: Mapped[str | None]
    error: Mapped[str | None]
    warnings: Mapped[str] = mapped_column(server_default="[]")
    tokens: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    __table_args__ = (
        ForeignKeyConstraint(["version_id","page"], ["pages.version_id","pages.page"], ondelete="CASCADE"),
        CheckConstraint("paragraph > 0"),
        CheckConstraint("state IN ('pending','running','ready','failed')"),
    )


class TranslationKey(Base):
    __tablename__ = "translation_keys"
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    key: Mapped[str] = mapped_column(primary_key=True)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("translations.id", ondelete="CASCADE"))


class RequestKey(Base):
    __tablename__ = "import_requests"
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    action: Mapped[str] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(primary_key=True)
    fingerprint: Mapped[str]
    job_id: Mapped[UUID] = mapped_column(ForeignKey("processing_jobs.id"))
