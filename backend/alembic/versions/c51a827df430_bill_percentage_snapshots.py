"""Add bill GST and discount percentage snapshots."""

from alembic import op
import sqlalchemy as sa

revision = "c51a827df430"
down_revision = "b7e2c4d9a601"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("bills", sa.Column("transaction_gst_percent", sa.Numeric(7, 2), nullable=True))
    op.add_column("bills", sa.Column("order_discount_percent", sa.Numeric(5, 2), nullable=True))
    op.add_column("bill_items", sa.Column("gst_rate_percent", sa.Numeric(5, 2), nullable=True))


def downgrade() -> None:
    op.drop_column("bill_items", "gst_rate_percent")
    op.drop_column("bills", "order_discount_percent")
    op.drop_column("bills", "transaction_gst_percent")
