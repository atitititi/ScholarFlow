"""Paper-scoped glossary, revision and translation source provenance."""
from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"


def upgrade():
    op.add_column("document_versions", sa.Column("glossary", sa.String(), nullable=False, server_default="{}"))
    op.add_column("document_versions", sa.Column("term_revision", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("translations", sa.Column("source_sha", sa.String(), nullable=True))


def downgrade():
    op.drop_column("translations", "source_sha")
    op.drop_column("document_versions", "term_revision")
    op.drop_column("document_versions", "glossary")
