"""Durable integrity recovery queue."""

from alembic import op
import sqlalchemy as sa

revision = "0007_recovery_jobs"
down_revision = "0006_request_budgets"
branch_labels = None
depends_on = None


def upgrade():
    if not sa.inspect(op.get_bind()).has_table("recovery_jobs"):
        op.create_table(
            "recovery_jobs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("tenant_id", sa.String(128), nullable=False),
            sa.Column(
                "task_id",
                sa.String(36),
                sa.ForeignKey("tasks.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("request_id", sa.String(120), nullable=False),
            sa.Column("state", sa.String(16), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False),
            sa.Column("available_at", sa.BigInteger(), nullable=False),
            sa.Column("lease_id", sa.String(36), nullable=True),
            sa.Column("result", sa.JSON(), nullable=True),
            sa.UniqueConstraint("tenant_id", "request_id", name="uq_recovery_request"),
        )
        op.create_index("ix_recovery_due", "recovery_jobs", ["state", "available_at"])


def downgrade():
    op.drop_table("recovery_jobs")
