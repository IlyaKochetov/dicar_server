"""Add opt-in GPS history for each vehicle."""

import sqlalchemy as sa

from alembic import op

revision = "f9a27c6dca15"
down_revision = "a6fb3ed8031e"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("vehicles", sa.Column("gps_history_since", sa.Float(), nullable=True))
    op.create_table(
        "vehicle_gps_positions",
        sa.Column(
            "vehicle_id",
            sa.String(36),
            sa.ForeignKey("vehicles.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("observed_at", sa.Float(), primary_key=True),
        sa.Column("latitude_deg", sa.Float(), nullable=False),
        sa.Column("longitude_deg", sa.Float(), nullable=False),
        sa.Column("accuracy_m", sa.Float(), nullable=True),
    )


def downgrade():
    op.drop_table("vehicle_gps_positions")
    op.drop_column("vehicles", "gps_history_since")
