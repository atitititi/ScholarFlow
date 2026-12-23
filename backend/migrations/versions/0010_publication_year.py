"""Optional user-confirmed publication year, never inferred from upload time."""
from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"


def upgrade():
    op.add_column("document_versions", sa.Column("publication_year", sa.Integer(), nullable=True))


def downgrade():
    op.drop_column("document_versions", "publication_year")
