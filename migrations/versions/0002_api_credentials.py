"""Add hashed, revocable API credentials.

Revision ID: 0002_api_credentials
Revises: 0001_initial
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_api_credentials"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    # The historical 0001 migration used Base.metadata.create_all(), so on a
    # fresh install it may already have created this table. Existing installs
    # that had 0001 applied before this model existed still need the table.
    bind = op.get_bind()
    if "api_credentials" in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        "api_credentials",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False, server_default="api"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("token_hash", name="uq_api_credentials_token_hash"),
    )
    op.create_index(
        "ix_api_credentials_tenant_created",
        "api_credentials",
        ["tenant_id", "created_at"],
    )


def downgrade():
    bind = op.get_bind()
    if "api_credentials" not in sa.inspect(bind).get_table_names():
        return
    op.drop_index("ix_api_credentials_tenant_created", table_name="api_credentials")
    op.drop_table("api_credentials")
