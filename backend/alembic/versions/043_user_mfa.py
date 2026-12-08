"""Add encrypted per-user MFA settings and short-lived challenges."""

import sqlalchemy as sa
from alembic import op

from app.core.uuid_type import CustomUUID


revision = "043"
down_revision = "042"
branch_labels = depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if "user_mfa_settings" not in tables:
        op.create_table(
            "user_mfa_settings",
            sa.Column("user_id", CustomUUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("email_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("authenticator_secret_encrypted", sa.Text(), nullable=True),
            sa.Column("pending_authenticator_secret_encrypted", sa.Text(), nullable=True),
            sa.Column("pending_authenticator_expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_authenticator_step", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
    if "user_mfa_challenges" not in tables:
        op.create_table(
            "user_mfa_challenges",
            sa.Column("id", CustomUUID(), primary_key=True),
            sa.Column("user_id", CustomUUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
            sa.Column("purpose", sa.String(24), nullable=False),
            sa.Column("code_digest", sa.String(64), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("email_sent_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("remember", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
    index_names = {index["name"] for index in sa.inspect(op.get_bind()).get_indexes("user_mfa_challenges")}
    if "ix_user_mfa_challenges_user_purpose_expiry" not in index_names:
        op.create_index("ix_user_mfa_challenges_user_purpose_expiry", "user_mfa_challenges", ["user_id", "purpose", "expires_at"])


def downgrade() -> None:
    op.drop_index("ix_user_mfa_challenges_user_purpose_expiry", table_name="user_mfa_challenges")
    op.drop_table("user_mfa_challenges")
    op.drop_table("user_mfa_settings")
