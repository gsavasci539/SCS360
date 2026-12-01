"""Index active refresh-token families for access session checks."""

import sqlalchemy as sa
from alembic import op


revision = "042"
down_revision = "041"
branch_labels = depends_on = None

TABLE = "refresh_tokens"
INDEX = "ix_refresh_tokens_active_user_family"


def upgrade() -> None:
    # Fresh databases may already have the index from metadata.create_all().
    if any(index["name"] == INDEX for index in sa.inspect(op.get_bind()).get_indexes(TABLE)):
        return
    active = sa.text("revoked_at IS NULL")
    op.create_index(
        INDEX,
        TABLE,
        ["user_id", "family_id", "expires_at"],
        postgresql_where=active,
        sqlite_where=active,
    )


def downgrade() -> None:
    op.drop_index(INDEX, table_name=TABLE)
