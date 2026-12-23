"""Single-user, loopback-only entry point. Never enable on a shared host."""
from pathlib import Path
import secrets
import json
import os
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import func
from experiments import config

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .models import ChatTurn, Comparison, ResearchTurn, Translation, Version, Document, User

# Dot is excluded by the registration schema. Never adopt a password account.
NAME = ".scholarflow.local"
HOSTS = {f"{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (8093, 5173)}


def provision(app, engine):
    with engine.begin() as conn:
        conn.execute(insert(User).values(username=NAME).on_conflict_do_nothing(index_elements=[User.username]))
        app.state.owner = conn.execute(select(User.id).where(
            User.username == NAME, User.password_hash.is_(None))).scalar_one()
    app.state.desktop_key = secrets.token_urlsafe(32)


class ApiSettings(BaseModel):
    base_url: str = Field(max_length=512)
    model: str = Field(min_length=1, max_length=128)
    api_key: SecretStr | None = None


def install(app, current_user, session):
    @app.middleware("http")
    async def loopback(request: Request, call_next):
        host = request.headers.get("host")
        origin = request.headers.get("origin")
        if (not request.client or request.client.host not in {"127.0.0.1", "::1"}
                or host not in HOSTS or (origin and origin != "http://" + host)
                or request.headers.get("sec-fetch-site") == "cross-site"
                or request.url.path.rstrip("/") in {"/api/v1/auth/login", "/api/v1/auth/register"}):
            return JSONResponse({"code": "local_only"}, status_code=403)
        response = await call_next(request)
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        return response

    @app.post("/api/v1/desktop/session", include_in_schema=False)
    def start(request: Request):
        if request.headers.get("x-scholarflow") != "desktop":
            raise HTTPException(403, "local_only")
        return {"access_token": app.state.desktop_key}

    def local_owner(request: Request, db: Session = Depends(session)):
        header = request.headers.get("authorization", "")
        if not secrets.compare_digest(header.encode(), ("Bearer " + app.state.desktop_key).encode()):
            raise HTTPException(401, "unauthenticated")
        return db.get(User, app.state.owner)

    @app.get("/api/v1/desktop/settings")
    def settings(user=Depends(local_owner), db=Depends(session)):
        model, base_url = config.model_settings()
        try:
            configured = bool(config.api_key(interactive=False, base_url=base_url))
        except RuntimeError:
            configured = False
        usage = {}
        for label, table in (("research", ResearchTurn), ("chat", ChatTurn), ("compare", Comparison)):
            total = 0
            for raw in db.scalars(select(table.result).where(table.owner_id == user.id, table.result.is_not(None))):
                result = json.loads(raw)
                if label == "compare":
                    total += sum(p.get("tokens") or 0 for p in result.get("papers", []))
                else:
                    total += result.get("usage", {}).get("total_tokens") or 0
            usage[label] = total
        usage["translation"] = db.scalar(
            select(func.coalesce(func.sum(Translation.tokens), 0)).select_from(Translation)
            .join(Version, Version.id == Translation.version_id)
            .join(Document, Document.id == Version.document_id)
            .where(Document.owner_id == user.id)
        )
        return dict(base_url=base_url, model=model, configured=configured, usage=usage)

    @app.put("/api/v1/desktop/settings")
    def save_settings(body: ApiSettings, user=Depends(local_owner)):
        url = body.base_url.strip().rstrip("/")
        try:
            parsed = urlsplit(url)
            valid = parsed.scheme == "https" and parsed.hostname and not any(
                (parsed.username, parsed.password, parsed.query, parsed.fragment))
        except ValueError:
            valid = False
        key = body.api_key.get_secret_value().strip() if body.api_key else ""
        model = body.model.strip()
        if not valid or not model or (url != config.model_settings()[1] and not key) or len(key) > 1024:
            raise HTTPException(422, "invalid_api_settings")
        if key:
            config.store_api_secret(url, key)
        path = config.api_settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix("." + secrets.token_hex(8) + ".tmp")
        try:
            temp.write_text(json.dumps(dict(model=model, base_url=url)), encoding="utf-8")
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
        return {"saved": True}

    app.dependency_overrides[current_user] = local_owner
    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
