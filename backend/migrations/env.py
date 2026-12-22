"""Online migrations. Never infer a target from the sample database."""
from alembic import context

from backend.app.db import create_db_engine
from backend.app.models import Base


engine = create_db_engine()
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata,
                      compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
