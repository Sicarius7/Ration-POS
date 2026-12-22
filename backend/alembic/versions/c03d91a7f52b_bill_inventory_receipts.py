"""Add bill-based inventory receipts and quarantine quantities."""

from alembic import op
import sqlalchemy as sa


revision = "c03d91a7f52b"
down_revision = "a4e19c6b207d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "inventory_balances",
        sa.Column("quarantined", sa.Numeric(18, 4), server_default="0", nullable=False),
    )
    op.create_check_constraint(
        "ck_inventory_quarantine_within_on_hand",
        "inventory_balances",
        "quarantined >= 0 AND quarantined <= on_hand",
    )
    op.add_column(
        "inventory_movements",
        sa.Column("quarantined_delta", sa.Numeric(18, 4), server_default="0", nullable=False),
    )
    op.create_table(
        "bill_inventory_receipts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("shop_id", sa.Integer(), nullable=False),
        sa.Column("bill_id", sa.Integer(), nullable=False),
        sa.Column("receipt_number", sa.String(length=40), nullable=False),
        sa.Column("receipt_date", sa.Date(), nullable=False),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["shop_id"], ["shop_details.id"]),
        sa.ForeignKeyConstraint(["shop_id", "bill_id"], ["bills.shop_id", "bills.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "receipt_number"),
    )
    op.create_index(
        "ix_bill_inventory_receipts_shop_bill",
        "bill_inventory_receipts",
        ["shop_id", "bill_id"],
    )
    op.create_table(
        "bill_inventory_receipt_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("shop_id", sa.Integer(), nullable=False),
        sa.Column("receipt_id", sa.Integer(), nullable=False),
        sa.Column("bill_item_id", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("quantity_received", sa.Numeric(18, 4), nullable=False),
        sa.Column("quarantined_quantity", sa.Numeric(18, 4), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("quantity_received > 0", name="ck_bill_inventory_received_positive"),
        sa.CheckConstraint(
            "quarantined_quantity >= 0 AND quarantined_quantity <= quantity_received",
            name="ck_bill_inventory_quarantine_within_received",
        ),
        sa.ForeignKeyConstraint(["shop_id"], ["shop_details.id"]),
        sa.ForeignKeyConstraint(
            ["shop_id", "bill_item_id"], ["bill_items.shop_id", "bill_items.id"]
        ),
        sa.ForeignKeyConstraint(["shop_id", "item_id"], ["items.shop_id", "items.id"]),
        sa.ForeignKeyConstraint(
            ["shop_id", "receipt_id"],
            ["bill_inventory_receipts.shop_id", "bill_inventory_receipts.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "receipt_id", "bill_item_id"),
    )
    op.create_index(
        "ix_bill_inventory_receipt_items_shop_bill_item",
        "bill_inventory_receipt_items",
        ["shop_id", "bill_item_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_bill_inventory_receipt_items_shop_bill_item",
        table_name="bill_inventory_receipt_items",
    )
    op.drop_table("bill_inventory_receipt_items")
    op.drop_index(
        "ix_bill_inventory_receipts_shop_bill",
        table_name="bill_inventory_receipts",
    )
    op.drop_table("bill_inventory_receipts")
    op.drop_column("inventory_movements", "quarantined_delta")
    op.drop_constraint(
        "ck_inventory_quarantine_within_on_hand",
        "inventory_balances",
        type_="check",
    )
    op.drop_column("inventory_balances", "quarantined")
