import os

from sqlalchemy import URL, create_engine

from experiments.config import DB, db_password


def create_db_engine():
    name = os.environ.get("SCHOLARFLOW_DB")
    if not name or name in {DB["dbname"], "postgres", "template0", "template1"}:
        raise ValueError("请显式指定独立的 SCHOLARFLOW_DB，禁止迁移实验源库")
    url = URL.create("postgresql+psycopg", username=DB["user"], password=db_password(interactive=False),
                     host=DB["host"], port=int(os.getenv("SCHOLARFLOW_DB_PORT", DB["port"])),
                     database=name)
    return create_engine(url, pool_pre_ping=True, hide_parameters=True, connect_args={"connect_timeout": 5})
