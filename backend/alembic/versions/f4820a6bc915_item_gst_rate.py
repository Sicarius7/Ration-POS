"""Add the item GST rate.

Revision ID: f4820a6bc915
Revises: 29b6fd6247a5
"""

from alembic import op
import sqlalchemy as sa

revision = "f4820a6bc915"
down_revision = "29b6fd6247a5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "items",
        sa.Column(
            "gst_rate_percent",
            sa.Numeric(7, 4),
            sa.CheckConstraint("gst_rate_percent >= 0 AND gst_rate_percent <= 100", name="ck_item_gst_rate"),
            nullable=False,
            server_default=sa.text("18"),
        ),
    )


def downgrade() -> None:
    op.drop_column("items", "gst_rate_percent")