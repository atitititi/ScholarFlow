"""Local-only demo secrets. Production deployments must inject separate secrets."""
import os
import secrets
import sys

ACCOUNTS = ("demo_a", "demo_b")


def credential(label, *, initialize=False):
    env = "SCHOLARFLOW_" + label.upper()
    value = os.environ.get(env)
    if value is None and sys.platform == "win32":
        import pywintypes
        import win32cred as cred
        name = f"ScholarFlow/backend/{os.environ['SCHOLARFLOW_DB']}/{label}"
        try:
            value = cred.CredRead(name, cred.CRED_TYPE_GENERIC)["CredentialBlob"].decode("utf-16-le")
        except pywintypes.error as exc:
            if exc.winerror != 1168:
                raise
            if initialize:
                value = secrets.token_urlsafe(32)
                cred.CredWrite(dict(Type=cred.CRED_TYPE_GENERIC, TargetName=name,
                                    UserName=label, CredentialBlob=value,
                                    Persist=cred.CRED_PERSIST_LOCAL_MACHINE), 0)
    if not value or len(value) < (32 if label == "jwt_secret" else 12):
        raise RuntimeError(f"缺少或过短的 {env}，请检查配置或运行 python -m backend.setup_local")
    return value
