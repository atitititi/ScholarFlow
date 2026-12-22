"""API-01: local contract simulator. No database, PDF parser or remote calls."""
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as StarletteError

ROOT = "/api/v1"
LIMIT = 1024 * 1024  # Small fixture limit, not the product upload limit.
TEXT = "The validation score increased from 0.72 to 0.81."
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=100, pattern=r"^\S+$")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Login(Input):
    username: str
    password: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class Document(BaseModel):
    doc_id: UUID
    version: UUID
    filename: str
    state: Literal["pending", "ready", "cancelled", "failed"]
    job_id: UUID


class Target(Input):
    doc_id: UUID
    version: UUID


class Question(Target):
    query: str = Field(min_length=1, max_length=500)


class Selection(Target):
    page: int = Field(ge=1)


class Evidence(Target):
    page: int
    quote: str


class Answer(BaseModel):
    answer: str
    citations: list[Evidence]


class Job(Target):
    job_id: UUID
    kind: Literal["import", "translate"]
    state: Literal["pending", "ready", "cancelled", "failed"]
    error: str | None = None


class Failure(BaseModel):
    code: str
    request_id: str
    retryable: bool


class Export(Target):
    page: int
    translation: str


def fail(status, code):
    raise HTTPException(status, code)


def create_app(*, max_bytes=LIMIT, auto_finish=False):
    app = FastAPI(title="ScholarFlow · API-01 模拟服务", version="0.1",
                  description="仅用于虚构数据。内存状态重启丢失，无真实认证、解析或生成。",
                  responses={s: {"model": Failure} for s in (401, 404, 409, 413, 422, 429, 503, 504)})
    docs, owners, jobs, keys, hashes, sessions = {}, {}, {}, {}, {}, {}
    app.state.fault = None  # Only the in-process test driver may inject failures.

    @app.middleware("http")
    async def trace(request: Request, call_next):
        request.state.rid = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.rid
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(StarletteError)
    async def error(request, exc):
        status, code = ((422, "invalid_input") if isinstance(exc, RequestValidationError)
                        else (exc.status_code, exc.detail))
        return JSONResponse({"code": code, "request_id": request.state.rid,
                             "retryable": status in (429, 503)}, status_code=status)

    def user(auth: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False))):
        if not auth or auth.credentials not in sessions:
            fail(401, "unauthenticated")
        return sessions[auth.credentials]

    def owned(uid, doc_id, version=None):
        if owners.get(doc_id) != uid:
            fail(404, "not_found")
        doc = docs[doc_id]
        if version is not None and version != doc.version:
            fail(409, "stale_version")
        return doc

    def ready(uid, target):
        doc = owned(uid, target.doc_id, target.version)
        if doc.state != "ready":
            fail(409, "not_ready")
        return doc

    def fault():
        if app.state.fault:
            fail(*app.state.fault)

    def replay(uid, action, key, body):
        record = keys.get((uid, action, key))
        if record and record[0] != body:
            fail(409, "key_conflict")
        return record[1] if record else None

    def complete(job_id, error=None):
        job = jobs[job_id]
        doc = docs.get(job.doc_id)
        if not doc or doc.version != job.version or job.state != "pending":
            return False
        job.state = "failed" if error else "ready"
        job.error = error
        if job.kind == "import":
            doc.state = job.state
        return True

    app.state.complete = complete

    @app.post(ROOT + "/auth/login")
    async def login(body: Login) -> Token:
        if body.username not in ("demo_a", "demo_b") or body.password != "demo-only":
            fail(401, "unauthenticated")
        token = str(uuid4())
        sessions[token] = body.username
        return Token(access_token=token)

    @app.post(ROOT + "/documents", status_code=202)
    async def upload(file: UploadFile, key: Key, tasks: BackgroundTasks, uid=Depends(user)) -> Document:
        data = await file.read(max_bytes + 1)
        if len(data) > max_bytes:
            fail(413, "too_large")
        if not data.startswith(b"%PDF-"):
            fail(422, "invalid_pdf")
        digest = sha256(data).hexdigest()
        previous = replay(uid, "upload", key, digest) or hashes.get((uid, digest))
        if previous:
            doc = owned(uid, previous)
        else:
            doc = Document(doc_id=uuid4(), version=uuid4(), filename=file.filename or "paper.pdf",
                           state="pending", job_id=uuid4())
            docs[doc.doc_id], owners[doc.doc_id] = doc, uid
            hashes[uid, digest] = doc.doc_id
            jobs[doc.job_id] = Job(job_id=doc.job_id, doc_id=doc.doc_id, version=doc.version,
                                   kind="import", state="pending")
            if auto_finish:
                tasks.add_task(complete, doc.job_id)
        keys[uid, "upload", key] = digest, doc.doc_id
        return doc

    @app.get(ROOT + "/documents")
    async def library(offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100),
                      uid=Depends(user)) -> list[Document]:
        return [d for i, d in docs.items() if owners[i] == uid][offset:offset+limit]

    @app.get(ROOT + "/documents/{doc_id}")
    async def detail(doc_id: UUID, uid=Depends(user)) -> Document:
        return owned(uid, doc_id)

    @app.delete(ROOT + "/documents/{doc_id}", status_code=204)
    async def delete(doc_id: UUID, version: UUID, uid=Depends(user)):
        owned(uid, doc_id, version)
        for job in jobs.values():
            if job.doc_id == doc_id and job.state == "pending":
                job.state = "cancelled"
        del docs[doc_id], owners[doc_id]
        for k in [k for k, value in hashes.items() if value == doc_id]:
            del hashes[k]

    def get_job(uid, job_id):
        job = jobs.get(job_id)
        if not job:
            fail(404, "not_found")
        owned(uid, job.doc_id, job.version)
        return job

    @app.get(ROOT + "/jobs/{job_id}")
    async def status(job_id: UUID, uid=Depends(user)) -> Job:
        return get_job(uid, job_id)

    @app.post(ROOT + "/jobs/{job_id}/retry", status_code=202)
    async def retry(job_id: UUID, key: Key, tasks: BackgroundTasks, uid=Depends(user)) -> Job:
        old = get_job(uid, job_id)
        previous = replay(uid, "retry", key, job_id)
        if previous:
            return get_job(uid, previous)
        doc = docs[old.doc_id]
        if (old.kind != "import" or old.state not in ("failed", "cancelled")
                or doc.job_id != job_id or old.error == "invalid_pdf"):
            fail(409, "not_retryable")
        job = Job(job_id=uuid4(), doc_id=doc.doc_id, version=doc.version,
                  kind="import", state="pending")
        jobs[job.job_id] = job
        doc.job_id, doc.state = job.job_id, "pending"
        keys[uid, "retry", key] = job_id, job.job_id
        if auto_finish:
            tasks.add_task(complete, job.job_id)
        return job

    @app.post(ROOT + "/jobs/{job_id}/cancel")
    async def cancel(job_id: UUID, uid=Depends(user)) -> Job:
        job = get_job(uid, job_id)
        if job.state == "cancelled":
            return job
        if job.state != "pending":
            fail(409, "already_finished")
        job.state = "cancelled"
        if job.kind == "import":
            docs[job.doc_id].state = "cancelled"
        return job

    @app.get(ROOT + "/documents/{doc_id}/pages/{page}")
    async def page_text(doc_id: UUID, version: UUID, page: int, uid=Depends(user)) -> Evidence:
        ready(uid, Target(doc_id=doc_id, version=version))
        if page != 1:
            fail(404, "not_found")
        return Evidence(doc_id=doc_id, version=version, page=1, quote=TEXT)

    @app.post(ROOT + "/search")
    async def search(body: Question, uid=Depends(user)) -> list[Evidence]:
        ready(uid, body)
        fault()
        if "验证" not in body.query and "validation" not in body.query.lower():
            return []
        return [Evidence(doc_id=body.doc_id, version=body.version, page=1, quote=TEXT)]

    @app.post(ROOT + "/chat")
    async def chat(body: Question, key: Key, uid=Depends(user)) -> Answer:
        ready(uid, body)
        saved = replay(uid, "chat", key, body)
        if saved:
            return saved
        refs = await search(body, uid)
        answer = Answer(answer="验证集分数从 0.72 升至 0.81。" if refs else "当前证据不足。",
                        citations=refs)
        keys[uid, "chat", key] = body, answer
        return answer

    @app.post(ROOT + "/translate", status_code=202)
    async def translate(body: Selection, key: Key, tasks: BackgroundTasks, uid=Depends(user)) -> Job:
        ready(uid, body)
        previous = replay(uid, "translate", key, body)
        if previous:
            return get_job(uid, previous)
        if body.page != 1:
            fail(404, "not_found")
        fault()
        job = Job(job_id=uuid4(), doc_id=body.doc_id, version=body.version,
                  kind="translate", state="pending")
        jobs[job.job_id] = job
        keys[uid, "translate", key] = body, job.job_id
        if auto_finish:
            tasks.add_task(complete, job.job_id)
        return job

    @app.get(ROOT + "/jobs/{job_id}/export")
    async def export(job_id: UUID, uid=Depends(user)) -> Export:
        job = get_job(uid, job_id)
        if job.kind != "translate" or job.state != "ready":
            fail(409, "not_exportable")
        return Export(doc_id=job.doc_id, version=job.version, page=1,
                      translation="验证集分数从 0.72 升至 0.81。")

    return app


def preview():
    """Swagger 演示用，响应发出后模拟完成。正式服务使用持久任务。"""
    return create_app(auto_finish=True)
