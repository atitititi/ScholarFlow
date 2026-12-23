"""运行 python -m experiments.config 设置或更新本机凭据。"""
import argparse
import json
from pathlib import Path
import os
import sys
from getpass import getpass

MODEL = "gpt-6.2-sol"
BASE_URL = "https://budgetai.cc/v1"
DB = dict(host="127.0.0.1", port=5432, dbname="scholarflow", user="scholarflow")


def _secret(env, target, *, update=False, interactive=True):
    if not update and os.getenv(env):
        return os.environ[env]
    if sys.platform != "win32":
        raise RuntimeError(f"请设置环境变量 {env}")
    import win32cred as cred
    import pywintypes
    name = "ScholarFlow/" + target
    if not update:
        try:
            return cred.CredRead(name, cred.CRED_TYPE_GENERIC)["CredentialBlob"].decode("utf-16-le")
        except pywintypes.error as exc:
            if exc.winerror != 1168:
                raise
    if not interactive or not sys.stdin.isatty():
        raise RuntimeError("请在交互终端运行 python -m experiments.config")
    value = getpass(f"{env} (Windows Credential Manager): ")
    if not value.strip():
        raise SystemExit("未输入凭据，已取消")
    store_api_secret(target, value, env)
    return value


def store_api_secret(target, value, env="BUDGETAI_API_KEY"):
    import win32cred as cred
    name = "ScholarFlow/" + target
    cred.CredWrite(dict(Type=cred.CRED_TYPE_GENERIC, TargetName=name,
                        UserName=env, CredentialBlob=value,
                        Persist=cred.CRED_PERSIST_LOCAL_MACHINE), 0)


def api_settings_path():
    return Path.home() / ".scholarflow" / "api-settings.json"


def model_settings():
    try:
        data = json.loads(api_settings_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return MODEL, BASE_URL
    return data["model"], data["base_url"]


def api_key(*, update=False, interactive=True, base_url=None):
    target = base_url or model_settings()[1]
    return _secret("BUDGETAI_API_KEY" if target == BASE_URL else "SCHOLARFLOW_CUSTOM_API_KEY", target, update=update, interactive=interactive)


def db_password(*, update=False, interactive=True):
    return _secret("PGPASSWORD", "{user}@{host}:{port}/{dbname}".format(**DB),
                   update=update, interactive=interactive)


def connect_db(*, autocommit=True):
    import psycopg
    return psycopg.connect(**DB, password=db_password(), autocommit=autocommit, connect_timeout=5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=["api", "db"])
    args = parser.parse_args()
    if args.only != "db":
        api_key(update=True)
    if args.only != "api":
        db_password(update=True)
    print("已保存到当前 Windows 用户的凭据管理器。环境变量优先。")
