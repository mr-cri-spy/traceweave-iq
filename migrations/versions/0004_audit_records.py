"""Create append-only administrative audit records.

Revision ID: 0004_audit_records
Revises: 0003_organizations_workspaces
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_audit_records"
down_revision = "0003_organizations_workspaces"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "audit_records" in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        "audit_records",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=128), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=True),
        sa.Column("actor_type", sa.String(length=32), nullable=False),
        sa.Column("actor_id", sa.String(length=200), nullable=False),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("target_type", sa.String(length=80), nullable=False),
        sa.Column("target_id", sa.String(length=200), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_records_tenant_occurred", "audit_records", ["tenant_id", "occurred_at"])
    op.create_index("ix_audit_records_workspace_occurred", "audit_records", ["workspace_id", "occurred_at"])


def downgrade():
    bind = op.get_bind()
    if "audit_records" in sa.inspect(bind).get_table_names():
        op.drop_index("ix_audit_records_workspace_occurred", table_name="audit_records")
        op.drop_index("ix_audit_records_tenant_occurred", table_name="audit_records")
        op.drop_table("audit_records")
