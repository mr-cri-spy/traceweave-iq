"""Durable per-tenant request counters."""

from alembic import op
import sqlalchemy as sa

revision = "0006_request_budgets"
down_revision = "0005_project_rooms"
branch_labels = None
depends_on = None


def upgrade():
    if not sa.inspect(op.get_bind()).has_table("request_budgets"):
        op.create_table(
            "request_budgets",
            sa.Column("tenant_id", sa.String(128), primary_key=True),
            sa.Column("scope", sa.String(16), primary_key=True),
            sa.Column("minute", sa.Integer(), nullable=False),
            sa.Column("used", sa.Integer(), nullable=False),
        )


def downgrade():
    op.drop_table("request_budgets")
