"""Store stock discounts as percentages."""

from alembic import op
import sqlalchemy as sa

revision = "0005_per_unit_discount_percent"
down_revision = "0004_per_unit_discount"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "stock_batches",
        sa.Column(
            "per_unit_discount_percent",
            sa.Numeric(precision=5, scale=2),
            server_default="0",
            nullable=False,
        ),
    )
    op.execute(
        """
        UPDATE stock_batches
        SET per_unit_discount_percent =
            CASE WHEN mrp > 0 THEN ROUND(per_unit_discount * 100.0 / mrp, 2) ELSE 0 END
        """
    )
    op.drop_column("stock_batches", "per_unit_discount")


def downgrade() -> None:
    op.add_column(
        "stock_batches",
        sa.Column(
            "per_unit_discount",
            sa.Numeric(precision=12, scale=2),
            server_default="0",
            nullable=False,
        ),
    )
    op.execute(
        """
        UPDATE stock_batches
        SET per_unit_discount =
            CASE WHEN mrp > 0 THEN ROUND(mrp * per_unit_discount_percent / 100.0, 2) ELSE 0 END
        """
    )
    op.drop_column("stock_batches", "per_unit_discount_percent")
