"""Windows + WSL local launcher. Run python -m backend.desktop from the repository root."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import time

import httpx
from sqlalchemy import text

from .app.db import create_db_engine

ROOT = Path(__file__).resolve().parents[1]
DB = "scholarflow_local"
URL = "http://127.0.0.1:8093"
BGE = "http://127.0.0.1:8001/v1/models"
OCR = "http://127.0.0.1:8081/health"


def healthy(client, url):
    try:
        if url == URL:
            response = client.post(URL + "/api/v1/desktop/session", headers={"X-ScholarFlow": "desktop"})
            return bool(response.raise_for_status().json().get("access_token"))
        data = client.get(url).raise_for_status().json()
        if url == OCR:
            return data.get("backend") == "paddleocr" and data.get("status") == "ready"
        return any(row.get("id") == "BAAI/bge-m3" for row in data["data"])
    except (httpx.HTTPError, ValueError, KeyError):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check dependencies only")
    parser.add_argument("--cpu-ocr", action="store_true", help="Start PaddleOCR on CPU if offline")
    args = parser.parse_args()
    os.chdir(ROOT)
    os.environ["SCHOLARFLOW_DB"] = DB
    if not (ROOT / "frontend/dist/index.html").exists():
        raise SystemExit("Build the frontend first: cd frontend && npm ci && npm run build")
    if not args.check:
        subprocess.run(["wsl.exe", "-u", "root", "-e", "/usr/sbin/service", "postgresql", "start"], check=True)
    engine = create_db_engine()
    from .worker import DESKTOP_LOCK
    with engine.connect() as conn:
        print("Database:", DB, "migration:", conn.scalar(text("select version_num from alembic_version")))
        running = not conn.scalar(text("select pg_try_advisory_xact_lock(:k)"), {"k": DESKTOP_LOCK})
    engine.dispose()
    from experiments.config import api_key
    try:
        api_key(interactive=False)
        print("Translation API key configured (no API call).")
    except RuntimeError:
        print("Translation unavailable. Run python -m experiments.config --only api")
    device = "cpu" if args.cpu_ocr else "gpu:0"
    services = [
        ("BGE", BGE, ["wsl.exe", "-e", "bash", "experiments/retrieval/serve_bge.sh"]),
        ("OCR", OCR, ["wsl.exe", "-e", "bash", "-lc",
                      f"exec env OCR_DEVICE={device} ~/ppstructure/.venv/bin/python -m ocr.main"]),
        ("Desktop", URL, [sys.executable, "-m", "uvicorn", "backend.app.main:create_desktop",
                          "--factory", "--host", "127.0.0.1", "--port", "8093",
                          "--no-proxy-headers", "--no-access-log"]),
    ]
    started = []
    missing = []
    try:
        with httpx.Client(timeout=4, trust_env=False) as client:
            for label, address, command in services:
                if healthy(client, address):
                    print(label, "ready")
                    continue
                if args.check:
                    missing.append(label)
                    continue
                print("Starting", label, flush=True)
                process = subprocess.Popen(command)
                started.append(process)
                deadline = time.monotonic() + 900
                while not healthy(client, address):
                    if process.poll() is not None or time.monotonic() > deadline:
                        raise SystemExit(label + " failed. Check the logs above.")
                    time.sleep(2)
        if args.check and not running:
            missing.append("worker")
        if missing:
            raise SystemExit("Not ready: " + ", ".join(missing))
        if args.check:
            print("Worker and endpoints ready.")
            return
        if not started and running:
            print("Services already running. Open", URL)
            return
        print("Open", URL, "Keep this terminal open. Ctrl+C stops this run.", flush=True)
        if not running:
            started.append(subprocess.Popen([sys.executable, "-m", "backend.worker", "--index"]))
        while all(p.poll() is None for p in started):
            time.sleep(2)
        raise SystemExit("A service stopped. Check the logs above.")
    except KeyboardInterrupt:
        pass
    finally:
        for p in reversed(started):
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=15)


if __name__ == "__main__":
    main()
