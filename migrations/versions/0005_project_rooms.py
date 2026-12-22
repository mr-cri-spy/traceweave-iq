"""Optional workspace goal marks a dedicated project room."""
from alembic import op
import sqlalchemy as sa

revision = "0005_project_rooms"
down_revision = "0004_audit_records"
branch_labels = None
depends_on = None


def upgrade():
    # Revision 0001 creates current metadata on fresh databases.
    if "project_goal" in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("workspaces")}:
        return
    op.add_column("workspaces", sa.Column("project_goal", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("workspaces", "project_goal")
