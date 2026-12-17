"""Store per-unit retail discounts with incoming stock batches."""

from alembic import op
import sqlalchemy as sa

revision = "0004_per_unit_discount"
down_revision = "0003_purchase_discount"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "stock_batches",
        sa.Column(
            "per_unit_discount",
            sa.Numeric(precision=12, scale=2),
            server_default="0",
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("stock_batches", "per_unit_discount")
