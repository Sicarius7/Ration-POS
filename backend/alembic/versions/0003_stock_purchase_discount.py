"""Separate purchase discounts from POS line discounts."""

from alembic import op
import sqlalchemy as sa

revision = "0003_purchase_discount"
down_revision = "0002_product_units"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "product_units",
        sa.Column(
            "default_discount_percent",
            sa.Numeric(precision=5, scale=2),
            server_default="0",
            nullable=False,
        ),
    )
    op.add_column(
        "stock_batches",
        sa.Column(
            "purchase_discount_percent",
            sa.Numeric(precision=5, scale=2),
            server_default="0",
            nullable=False,
        ),
    )
    op.execute(
        "UPDATE product_units SET default_discount_percent = products.default_discount_percent "
        "FROM products WHERE product_units.product_id = products.id"
    )
    op.drop_column("products", "default_discount_percent")


def downgrade() -> None:
    op.add_column(
        "products",
        sa.Column(
            "default_discount_percent",
            sa.Numeric(precision=5, scale=2),
            server_default="0",
            nullable=False,
        ),
    )
    op.execute(
        "UPDATE products SET default_discount_percent = product_units.default_discount_percent "
        "FROM product_units WHERE product_units.product_id = products.id "
        "AND product_units.is_base = TRUE"
    )
    op.drop_column("stock_batches", "purchase_discount_percent")
    op.drop_column("product_units", "default_discount_percent")
