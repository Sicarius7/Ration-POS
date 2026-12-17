"""Move retail prices to product sale units and enforce active product names."""

from alembic import op
import sqlalchemy as sa

revision = "0002_product_units"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "product_units",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=30), nullable=False),
        sa.Column("conversion_factor_to_base", sa.Numeric(precision=12, scale=6), nullable=False),
        sa.Column("selling_price", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("is_base", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "conversion_factor_to_base > 0",
            name="ck_product_unit_conversion_positive",
        ),
        sa.CheckConstraint("selling_price >= 0", name="ck_product_unit_price_nonnegative"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("product_id", "name", name="uq_product_units_product_name"),
    )
    op.create_index("ix_product_units_product_id", "product_units", ["product_id"], unique=False)

    op.execute(
        "INSERT INTO product_units "
        "(product_id, name, conversion_factor_to_base, selling_price, is_base) "
        "SELECT products.id, products.unit_type, 1, "
        "COALESCE((SELECT stock_batches.selling_price FROM stock_batches "
        "WHERE stock_batches.product_id = products.id ORDER BY stock_batches.id DESC LIMIT 1), 0), "
        "TRUE FROM products"
    )

    op.add_column("invoice_items", sa.Column("unit_name", sa.String(length=30), nullable=True))
    op.add_column(
        "invoice_items",
        sa.Column("unit_factor_to_base", sa.Numeric(precision=12, scale=6), nullable=True),
    )
    op.execute(
        "UPDATE invoice_items SET unit_name = products.unit_type, "
        "unit_factor_to_base = 1 FROM products "
        "WHERE invoice_items.product_id = products.id"
    )
    op.alter_column("invoice_items", "unit_name", nullable=False)
    op.alter_column("invoice_items", "unit_factor_to_base", nullable=False)

    op.drop_column("stock_batches", "selling_price")
    op.create_index(
        "uq_products_active_name_ci",
        "products",
        [sa.text("lower(name)")],
        unique=True,
        postgresql_where=sa.text("is_active"),
        sqlite_where=sa.text("is_active = 1"),
    )


def downgrade() -> None:
    op.drop_index("uq_products_active_name_ci", table_name="products")
    op.add_column(
        "stock_batches",
        sa.Column("selling_price", sa.Numeric(precision=12, scale=2), nullable=True),
    )
    connection = op.get_bind()
    connection.execute(
        sa.text(
            "UPDATE stock_batches SET selling_price = COALESCE(("
            "SELECT product_units.selling_price FROM product_units "
            "WHERE product_units.product_id = stock_batches.product_id "
            "AND product_units.is_base = TRUE LIMIT 1"
            "), 0)"
        )
    )
    op.alter_column("stock_batches", "selling_price", nullable=False)
    op.drop_column("invoice_items", "unit_factor_to_base")
    op.drop_column("invoice_items", "unit_name")
    op.drop_index("ix_product_units_product_id", table_name="product_units")
    op.drop_table("product_units")
