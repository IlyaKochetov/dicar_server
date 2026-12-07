"""Add optional owner-managed vehicle profile fields."""

import sqlalchemy as sa

from alembic import op

revision = "a6fb3ed8031e"
down_revision = "3c215b0ea912"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("vehicles", sa.Column("color", sa.String(7), nullable=True))
    op.add_column("vehicles", sa.Column("model_id", sa.String(64), nullable=True))
    op.add_column("vehicles", sa.Column("model_year", sa.Integer(), nullable=True))


def downgrade():
    op.drop_column("vehicles", "model_year")
    op.drop_column("vehicles", "model_id")
    op.drop_column("vehicles", "color")
