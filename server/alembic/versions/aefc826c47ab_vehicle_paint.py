"""Save the selected factory paint for a vehicle profile."""

import sqlalchemy as sa

from alembic import op

revision = "aefc826c47ab"
down_revision = "f9a27c6dca15"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("vehicles", sa.Column("paint_id", sa.String(64), nullable=True))


def downgrade():
    op.drop_column("vehicles", "paint_id")
