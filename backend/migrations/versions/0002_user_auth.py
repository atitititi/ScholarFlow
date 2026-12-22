"""Local account credentials. Unprovisioned accounts cannot log in."""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = depends_on = None


def upgrade():
    op.add_column("users", sa.Column("password_hash", sa.String(), nullable=True))
    op.add_column("users", sa.Column("auth_version", sa.Integer(), nullable=False, server_default="1"))


def downgrade():
    op.drop_column("users", "auth_version")
    op.drop_column("users", "password_hash")
