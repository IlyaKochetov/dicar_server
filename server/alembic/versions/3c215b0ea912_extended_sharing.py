"""Owner opt-in for restricted trip and altitude observations."""
from alembic import op
import sqlalchemy as sa

revision = "3c215b0ea912"
down_revision = "98f6f39acc66"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("vehicles", sa.Column("extended_sharing_enabled", sa.Boolean(),
                                       server_default=sa.false(), nullable=False))


def downgrade():
    op.drop_column("vehicles", "extended_sharing_enabled")
