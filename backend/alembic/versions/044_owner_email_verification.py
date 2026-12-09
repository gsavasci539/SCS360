"""Require institution owners to verify their email before first login."""

import sqlalchemy as sa
from alembic import op


revision = "044"
down_revision = "043"
branch_labels = depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "email_verified" not in {column["name"] for column in inspector.get_columns("users")}:
        op.add_column("users", sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "email_verified" in {column["name"] for column in inspector.get_columns("users")}:
        op.drop_column("users", "email_verified")
