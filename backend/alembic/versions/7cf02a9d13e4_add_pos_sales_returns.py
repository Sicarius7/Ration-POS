"""Add point-of-sale sales and returns."""

from alembic import op
import sqlalchemy as sa


revision = "7cf02a9d13e4"
down_revision = "e01f2a9b7c41"
branch_labels = None
depends_on = None


def _add_system_account(connection, shop_id, system_key, code, name, account_type):
    existing = connection.scalar(
        sa.text("SELECT id FROM accounts WHERE shop_id = :shop AND system_key = :key"),
        {"shop": shop_id, "key": system_key},
    )
    if existing is not None:
        return
    candidate = code
    suffix = 0
    while connection.scalar(
        sa.text(
            "SELECT COUNT(*) FROM accounts WHERE shop_id = :shop "
            "AND deleted_at IS NULL AND lower(code) = lower(:code)"
        ),
        {"shop": shop_id, "code": candidate},
    ):
        suffix += 1
        candidate = f"{code}-{suffix}"
    connection.execute(
        sa.text(
            "INSERT INTO accounts "
            "(shop_id, code, name, account_type, is_system, system_key, description) "
            "VALUES (:shop, :code, :name, :type, :system, :key, :description)"
        ),
        {
            "shop": shop_id,
            "code": candidate,
            "name": name,
            "type": account_type,
            "system": True,
            "key": system_key,
            "description": "System account; cannot be deleted",
        },
    )


def upgrade() -> None:
    connection = op.get_bind()
    for shop_id in connection.scalars(sa.text("SELECT id FROM shop_details")):
        _add_system_account(
            connection, shop_id, "ACCOUNTS_RECEIVABLE", "1100",
            "Accounts Receivable", "ASSET",
        )
        _add_system_account(
            connection, shop_id, "GST_OUTPUT", "2100", "Output GST", "LIABILITY",
        )

    op.create_table(
        "pos_sales",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("shop_id", sa.Integer(), sa.ForeignKey("shop_details.id"), nullable=False),
        sa.Column("sale_number", sa.String(40), nullable=False),
        sa.Column("sale_date", sa.Date(), nullable=False),
        sa.Column("customer_name", sa.String(160)),
        sa.Column("customer_phone", sa.String(32)),
        sa.Column("sub_total", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("tax_amount", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("total", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("balance_due", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column(
            "status",
            sa.Enum(
                "DRAFT", "COMPLETED", "VOID", name="pos_sale_status",
                native_enum=False, create_constraint=True,
            ),
            nullable=False,
            server_default="DRAFT",
        ),
        sa.Column("journal_entry_id", sa.Integer()),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "sale_number"),
        sa.ForeignKeyConstraint(
            ["shop_id", "journal_entry_id"], ["journal_entries.shop_id", "journal_entries.id"]
        ),
        sa.CheckConstraint(
            "sub_total >= 0 AND tax_amount >= 0 AND total >= 0 "
            "AND balance_due >= 0 AND balance_due <= total",
            name="ck_pos_sale_amounts",
        ),
    )
    op.create_index("ix_pos_sales_shop_status", "pos_sales", ["shop_id", "status"])

    op.create_table(
        "pos_sale_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("shop_id", sa.Integer(), sa.ForeignKey("shop_details.id"), nullable=False),
        sa.Column("sale_id", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("sales_account_id", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("rate", sa.Numeric(18, 2), nullable=False),
        sa.Column("gst_rate_percent", sa.Numeric(7, 4), nullable=False),
        sa.Column("line_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("tax_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("unit_cost", sa.Numeric(18, 4), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "sale_id", "item_id"),
        sa.ForeignKeyConstraint(["shop_id", "sale_id"], ["pos_sales.shop_id", "pos_sales.id"]),
        sa.ForeignKeyConstraint(["shop_id", "item_id"], ["items.shop_id", "items.id"]),
        sa.ForeignKeyConstraint(["shop_id", "sales_account_id"], ["accounts.shop_id", "accounts.id"]),
        sa.CheckConstraint("quantity > 0 AND rate >= 0", name="ck_pos_sale_item_quantity_rate"),
        sa.CheckConstraint(
            "gst_rate_percent >= 0 AND gst_rate_percent <= 100",
            name="ck_pos_sale_item_gst_rate",
        ),
    )

    op.create_table(
        "pos_payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("shop_id", sa.Integer(), sa.ForeignKey("shop_details.id"), nullable=False),
        sa.Column("sale_id", sa.Integer(), nullable=False),
        sa.Column(
            "method",
            sa.Enum(
                "CASH", "ONLINE", name="pos_payment_method",
                native_enum=False, create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reference_number", sa.String(100)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("shop_id", "id"),
        sa.ForeignKeyConstraint(["shop_id", "sale_id"], ["pos_sales.shop_id", "pos_sales.id"]),
        sa.ForeignKeyConstraint(["shop_id", "account_id"], ["accounts.shop_id", "accounts.id"]),
        sa.CheckConstraint("amount > 0", name="ck_pos_payment_amount_positive"),
    )

    op.create_table(
        "pos_returns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("shop_id", sa.Integer(), sa.ForeignKey("shop_details.id"), nullable=False),
        sa.Column("sale_id", sa.Integer(), nullable=False),
        sa.Column("return_number", sa.String(40), nullable=False),
        sa.Column("return_date", sa.Date(), nullable=False),
        sa.Column("total", sa.Numeric(18, 2), nullable=False),
        sa.Column("refund_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("balance_adjusted", sa.Numeric(18, 2), nullable=False),
        sa.Column("journal_entry_id", sa.Integer()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "return_number"),
        sa.ForeignKeyConstraint(["shop_id", "sale_id"], ["pos_sales.shop_id", "pos_sales.id"]),
        sa.ForeignKeyConstraint(
            ["shop_id", "journal_entry_id"], ["journal_entries.shop_id", "journal_entries.id"]
        ),
        sa.CheckConstraint(
            "total > 0 AND refund_amount >= 0 AND balance_adjusted >= 0 "
            "AND refund_amount + balance_adjusted = total",
            name="ck_pos_return_amounts",
        ),
    )

    op.create_table(
        "pos_return_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("shop_id", sa.Integer(), sa.ForeignKey("shop_details.id"), nullable=False),
        sa.Column("return_id", sa.Integer(), nullable=False),
        sa.Column("sale_item_id", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("reason", sa.String(250), nullable=False),
        sa.Column("restock", sa.Boolean(), nullable=False),
        sa.Column("line_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("tax_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("unit_cost", sa.Numeric(18, 4), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("shop_id", "id"),
        sa.ForeignKeyConstraint(["shop_id", "return_id"], ["pos_returns.shop_id", "pos_returns.id"]),
        sa.ForeignKeyConstraint(
            ["shop_id", "sale_item_id"], ["pos_sale_items.shop_id", "pos_sale_items.id"]
        ),
        sa.ForeignKeyConstraint(["shop_id", "item_id"], ["items.shop_id", "items.id"]),
        sa.CheckConstraint("quantity > 0", name="ck_pos_return_item_quantity_positive"),
        sa.CheckConstraint(
            "line_amount >= 0 AND tax_amount >= 0", name="ck_pos_return_item_amounts"
        ),
    )


def downgrade() -> None:
    raise NotImplementedError("POS sales and return records are accounting history")
