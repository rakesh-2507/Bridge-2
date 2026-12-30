"""Record project member removal reasons."""

from alembic import op
import sqlalchemy as sa

revision = "0004_member_removal_reason"
down_revision = "0003_roles_scheduling"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("project_members", sa.Column("removal_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("project_members", "removal_reason")
