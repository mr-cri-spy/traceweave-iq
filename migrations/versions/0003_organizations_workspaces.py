
"""Add organizations, workspaces, and workspace membership records.

Revision ID: 0003_organizations_workspaces
Revises: 0002_api_credentials
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_organizations_workspaces"
down_revision = "0002_api_credentials"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "organizations" not in tables:
        op.create_table(
            "organizations",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("tenant_id", sa.String(length=128), nullable=False),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("slug", sa.String(length=80), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("tenant_id", name="uq_organizations_tenant"),
            sa.UniqueConstraint("slug", name="uq_organizations_slug"),
        )
    if "workspaces" not in tables:
        op.create_table(
            "workspaces",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("tenant_id", sa.String(length=128), nullable=False),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("slug", sa.String(length=80), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("tenant_id", name="uq_workspaces_tenant"),
            sa.UniqueConstraint("organization_id", "slug", name="uq_workspaces_org_slug"),
        )
        op.create_index("ix_workspaces_organization_created", "workspaces", ["organization_id", "created_at"])
    if "workspace_memberships" not in tables:
        op.create_table(
            "workspace_memberships",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
            sa.Column("principal", sa.String(length=200), nullable=False),
            sa.Column("role", sa.String(length=20), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("workspace_id", "principal", name="uq_workspace_membership_principal"),
        )
        op.create_index("ix_workspace_memberships_workspace_created", "workspace_memberships", ["workspace_id", "created_at"])
    columns = {column["name"] for column in sa.inspect(bind).get_columns("api_credentials")}
    if "workspace_id" not in columns:
        op.add_column("api_credentials", sa.Column("workspace_id", sa.String(length=36), nullable=True))


def downgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "api_credentials" in tables:
        columns = {column["name"] for column in sa.inspect(bind).get_columns("api_credentials")}
        if "workspace_id" in columns:
            op.drop_column("api_credentials", "workspace_id")
    if "workspace_memberships" in tables:
        op.drop_index("ix_workspace_memberships_workspace_created", table_name="workspace_memberships")
        op.drop_table("workspace_memberships")
    if "workspaces" in tables:
        op.drop_index("ix_workspaces_organization_created", table_name="workspaces")
        op.drop_table("workspaces")
    if "organizations" in tables:
        op.drop_table("organizations")
