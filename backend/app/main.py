"""Local API. The contract simulator is never mounted here."""
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import os
import jwt
from sqlalchemy.dialects.postgresql import insert
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteError

from .db import create_db_engine
from .local_config import credential
from .models import Document, User
from .imports import routes
from . import shelf, search, chat, translations, compare, research, deletion

ISSUER = "scholarflow-local"
AUDIENCE = "scholarflow-api"
TTL = 900
ROOT = "/api/v1"


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64)
    password: SecretStr = Field(min_length=1, max_length=256)


class Registration(Login):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[\p{L}\p{N}_-]+$")
    password: SecretStr = Field(min_length=10, max_length=256)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = TTL


class Profile(BaseModel):
    id: UUID
    username: str


class Entry(BaseModel):
    doc_id: UUID
    filename: str


class Failure(BaseModel):
    code: str
    request_id: str
    retryable: bool


def session(request: Request):
    with Session(request.app.state.engine) as db:
        yield db


def current_user(request: Request, auth: HTTPAuthorizationCredentials | None = Depends(
        HTTPBearer(auto_error=False, bearerFormat="JWT", description=(
            "粘贴 8090 登录返回的 access_token，不加 Bearer 前缀。有效期 15 分钟。"
            "登录助手默认只在终端验证，需用 --copy-token 复制后在此授权。"
        ))), db: Session = Depends(session)) -> User:
    if not auth:
        raise HTTPException(401, "unauthenticated")
    try:
        claims = jwt.decode(auth.credentials, request.app.state.signing_key,
                            algorithms=["HS256"], audience=AUDIENCE, issuer=ISSUER,
                            options={"require": ["sub", "exp", "iat", "ver"]})
        uid = UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError, AttributeError):
        raise HTTPException(401, "unauthenticated") from None
    user = db.get(User, uid)
    if not user or user.auth_version != claims["ver"] or not user.password_hash:
        raise HTTPException(401, "unauthenticated")
    return user


def create_app(*, local=False):
    @asynccontextmanager
    async def lifespan(app):
        engine = create_db_engine()
        try:
            if not local:
                app.state.signing_key = credential("jwt_secret")
            try:
                with engine.connect() as connection:
                    connection.execute(text("SELECT password_hash, auth_version, document_versions.publication_year, "
                                            "document_versions.glossary, document_versions.term_revision, translations.source_sha "
                                            "FROM users, document_versions, import_sources, "
                                            "reading_progress, shelf_preferences, chat_turns, translations, translation_keys, "
                                            "comparisons, research_turns, pending_file_cleanup, retired_upload_keys LIMIT 0"))
            except SQLAlchemyError:
                raise RuntimeError("无法连接应用库或表结构缺失，请检查数据库配置和 Alembic 迁移") from None
            app.state.engine = engine
            if local:
                from .desktop import provision
                provision(app, engine)
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="ScholarFlow · Research", version="0.10", lifespan=lifespan,
                  description="先点 Authorize 粘贴 8090 的 JWT。收到 401 时请重新登录并更新授权。"
                              "8091 演示口令和令牌不适用。新上传任务等待后续解析进程。",
                  responses={code: {"model": Failure, "description": message}
                             for code, message in {
                                 401: "凭据缺失、无效或过期。请重新登录并在 Authorize 更新令牌。",
                                 403: "未允许本次外部模型请求",
                                 404: "资源不存在或无权访问",
                                 409: "幂等键冲突或任务状态冲突",
                                 413: "文件超过 50 MiB 或 300 页",
                                 422: "请求字段或 PDF 无效",
                                 503: "数据库或文件存储不可用",
                                 504: "PDF 检查超时",
                             }.items()})
    app.include_router(routes(current_user, session), prefix=ROOT)
    app.include_router(shelf.routes(current_user, session), prefix=ROOT)
    app.include_router(search.routes(current_user, session), prefix=ROOT)
    app.include_router(chat.routes(current_user, session), prefix=ROOT)
    app.include_router(translations.routes(current_user, session), prefix=ROOT)
    app.include_router(compare.routes(current_user, session), prefix=ROOT)
    from . import assistant
    app.include_router(assistant.routes(current_user, session), prefix=ROOT)
    app.include_router(research.routes(current_user, session), prefix=ROOT)
    app.include_router(deletion.routes(current_user, session), prefix=ROOT)

    hasher = PasswordHasher()
    dummy = hasher.hash(uuid4().hex)

    @app.middleware("http")
    async def trace(request: Request, call_next):
        request.state.rid = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.rid
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(SQLAlchemyError)
    @app.exception_handler(RequestValidationError)
    @app.exception_handler(StarletteError)
    async def error(request, exc):
        if isinstance(exc, SQLAlchemyError):
            status, code = 503, "database_unavailable"
        elif isinstance(exc, RequestValidationError):
            status, code = 422, "invalid_input"
        else:
            status, code = exc.status_code, exc.detail
        return JSONResponse({"code": code, "request_id": request.state.rid, "retryable": status == 503},
                            status_code=status, headers={"WWW-Authenticate": "Bearer"} if status == 401 else {})

    @app.get("/health")
    def health(db: Session = Depends(session)):
        db.execute(text("SELECT 1"))
        return {"status": "ok"}

    @app.post(ROOT + "/auth/register", status_code=201)
    def register(body: Registration, db: Session = Depends(session)) -> Token:
        if os.getenv("SCHOLARFLOW_REGISTRATION") != "1":
            raise HTTPException(403, "registration_closed")
        password = body.password.get_secret_value()
        if not password.strip():
            raise HTTPException(422, "invalid_input")
        uid = db.scalar(insert(User).values(username=body.username, password_hash=hasher.hash(password))
                        .on_conflict_do_nothing(index_elements=[User.username]).returning(User.id))
        if not uid:
            raise HTTPException(409, "username_taken")
        db.commit()
        return issue_token(db.get(User, uid))

    @app.post(ROOT + "/auth/login")
    def login(body: Login, db: Session = Depends(session)) -> Token:
        user = db.scalar(select(User).filter_by(username=body.username))
        encoded = user.password_hash if user else None
        try:
            hasher.verify(encoded or dummy, body.password.get_secret_value())
        except (VerificationError, ValueError):
            raise HTTPException(401, "unauthenticated") from None
        if not encoded:
            raise HTTPException(401, "unauthenticated")
        return issue_token(user)

    def issue_token(user: User) -> Token:
        now = datetime.now(timezone.utc)
        claims = dict(sub=str(user.id), ver=user.auth_version, iss=ISSUER, aud=AUDIENCE,
                      iat=now, exp=now + timedelta(seconds=TTL), jti=uuid4().hex)
        return Token(access_token=jwt.encode(claims, app.state.signing_key, algorithm="HS256"))

    @app.get(ROOT + "/auth/me")
    def me(user: User = Depends(current_user)) -> Profile:
        return Profile(id=user.id, username=user.username)

    @app.get(ROOT + "/library")
    def library(user: User = Depends(current_user), db: Session = Depends(session),
                offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)) -> list[Entry]:
        rows = db.scalars(select(Document).filter_by(owner_id=user.id, deleted_at=None)
                          .order_by(Document.id).offset(offset).limit(limit))
        return [Entry(doc_id=d.id, filename=d.filename) for d in rows]

    @app.get(ROOT + "/library/{doc_id}")
    def entry(doc_id: UUID, user: User = Depends(current_user), db: Session = Depends(session)) -> Entry:
        doc = db.scalar(select(Document).filter_by(id=doc_id, owner_id=user.id, deleted_at=None))
        if not doc:
            raise HTTPException(404, "not_found")
        return Entry(doc_id=doc.id, filename=doc.filename)

    if local:
        from .desktop import install
        install(app, current_user, session)
    return app


def create_desktop():
    return create_app(local=True)
