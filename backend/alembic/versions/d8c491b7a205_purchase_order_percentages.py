"""Add purchase order GST and discount percentage snapshots."""

from alembic import op
import sqlalchemy as sa

revision = "d8c491b7a205"
down_revision = "a6b0f3e9c214"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("purchase_orders", sa.Column("transaction_gst_percent", sa.Numeric(7, 2), nullable=True))
    op.add_column("purchase_orders", sa.Column("order_discount_percent", sa.Numeric(5, 2), nullable=True))
    op.add_column("purchase_order_items", sa.Column("gst_rate_percent", sa.Numeric(5, 2), nullable=True))


def downgrade() -> None:
    op.drop_column("purchase_order_items", "gst_rate_percent")
    op.drop_column("purchase_orders", "order_discount_percent")
    op.drop_column("purchase_orders", "transaction_gst_percent")