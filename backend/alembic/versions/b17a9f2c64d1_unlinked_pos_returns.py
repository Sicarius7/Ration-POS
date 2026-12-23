"""Allow POS returns without an original sale."""

from alembic import op
import sqlalchemy as sa


revision = "b17a9f2c64d1"
down_revision = "7cf02a9d13e4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "pos_returns",
        "sale_id",
        existing_type=sa.Integer(),
        nullable=True,
    )
    op.alter_column(
        "pos_return_items",
        "sale_item_id",
        existing_type=sa.Integer(),
        nullable=True,
    )
    op.add_column(
        "pos_return_items",
        sa.Column("sales_account_id", sa.Integer(), nullable=True),
    )
    op.add_column(
        "pos_return_items",
        sa.Column("rate", sa.Numeric(18, 2), nullable=True),
    )
    op.add_column(
        "pos_return_items",
        sa.Column("gst_rate_percent", sa.Numeric(7, 4), nullable=True),
    )
    op.execute(
        sa.text(
            "UPDATE pos_return_items AS return_line "
            "SET sales_account_id = sale_line.sales_account_id, "
            "rate = sale_line.rate, gst_rate_percent = sale_line.gst_rate_percent "
            "FROM pos_sale_items AS sale_line "
            "WHERE return_line.shop_id = sale_line.shop_id "
            "AND return_line.sale_item_id = sale_line.id"
        )
    )
    op.alter_column(
        "pos_return_items",
        "sales_account_id",
        existing_type=sa.Integer(),
        nullable=False,
    )
    op.alter_column(
        "pos_return_items",
        "rate",
        existing_type=sa.Numeric(18, 2),
        nullable=False,
    )
    op.alter_column(
        "pos_return_items",
        "gst_rate_percent",
        existing_type=sa.Numeric(7, 4),
        nullable=False,
    )
    op.create_foreign_key(
        "fk_pos_return_items_sales_account",
        "pos_return_items",
        "accounts",
        ["shop_id", "sales_account_id"],
        ["shop_id", "id"],
    )


def downgrade() -> None:
    raise NotImplementedError("Unlinked POS returns are accounting history")
