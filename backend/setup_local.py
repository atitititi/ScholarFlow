"""Provision two demo users once, without printing or overwriting any password."""
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .app.db import create_db_engine
from .app.local_config import ACCOUNTS, credential
from .app.models import User


def main():
    engine = create_db_engine()
    if not engine.url.database.startswith(("scholarflow_db01_", "scholarflow_dev_")):
        raise SystemExit("仅允许本地演示库")
    hasher = PasswordHasher()
    credential("jwt_secret", initialize=True)
    with Session(engine) as db, db.begin():
        for name in ACCOUNTS:
            user = db.scalar(select(User).filter_by(username=name).with_for_update())
            if user is None:
                user = User(username=name)
                db.add(user)
            password = credential(name, initialize=not user.password_hash)
            if user.password_hash:
                try:
                    hasher.verify(user.password_hash, password)
                except VerificationError:
                    raise SystemExit(f"{name} 的凭据不匹配，未覆盖原账号") from None
            else:
                user.password_hash = hasher.hash(password)
    print("demo_a / demo_b 已初始化。密码未输出。")


if __name__ == "__main__":
    main()
