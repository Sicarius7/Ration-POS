"""Add vendor advances and their settlement records."""

from alembic import op
import sqlalchemy as sa

revision = "f2d8a13c7910"
down_revision = "e83a7c591db2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    for shop_id in connection.scalars(sa.text("SELECT id FROM shop_details")):
        existing = connection.scalar(sa.text(
            "SELECT id FROM accounts WHERE shop_id = :shop AND system_key = 'VENDOR_ADVANCES'"
        ), {"shop": shop_id})
        if existing is not None:
            raise RuntimeError("The vendor advances system account key is already in use")
        code = "1400"
        suffix = 0
        while connection.scalar(sa.text(
            "SELECT COUNT(*) FROM accounts WHERE shop_id = :shop AND deleted_at IS NULL AND lower(code) = lower(:code)"
        ), {"shop": shop_id, "code": code}):
            suffix += 1
            code = f"VA-{suffix}"
        connection.execute(sa.text(
            "INSERT INTO accounts (shop_id, code, name, account_type, is_system, system_key, description) "
            "VALUES (:shop, :code, 'Vendor Advances', 'ASSET', :system, 'VENDOR_ADVANCES', "
            "'System account; cannot be deleted')"
        ), {"shop": shop_id, "code": code, "system": True})

    op.create_table(
        "vendor_advances",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("shop_id", sa.Integer(), sa.ForeignKey("shop_details.id"), nullable=False),
        sa.Column("vendor_id", sa.Integer(), nullable=False),
        sa.Column("advance_number", sa.String(40), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("remaining", sa.Numeric(18, 2), nullable=False),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("payment_mode", sa.String(32), nullable=False),
        sa.Column("paid_through_account_id", sa.Integer(), nullable=False),
        sa.Column("reference_number", sa.String(100)),
        sa.Column("notes", sa.Text()),
        sa.Column("voided_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "id", "vendor_id"),
        sa.UniqueConstraint("shop_id", "advance_number"),
        sa.ForeignKeyConstraint(["shop_id", "vendor_id"], ["vendors.shop_id", "vendors.id"]),
        sa.ForeignKeyConstraint(["shop_id", "paid_through_account_id"], ["accounts.shop_id", "accounts.id"]),
        sa.CheckConstraint("amount > 0 AND remaining >= 0 AND remaining <= amount", name="ck_vendor_advance_balance"),
    )
    op.create_table(
        "bill_advance_allocations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("shop_id", sa.Integer(), sa.ForeignKey("shop_details.id"), nullable=False),
        sa.Column("bill_id", sa.Integer(), nullable=False),
        sa.Column("advance_id", sa.Integer(), nullable=False),
        sa.Column("vendor_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("reversed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("shop_id", "id"),
        sa.ForeignKeyConstraint(["shop_id", "bill_id", "vendor_id"], ["bills.shop_id", "bills.id", "bills.vendor_id"]),
        sa.ForeignKeyConstraint(["shop_id", "advance_id", "vendor_id"], ["vendor_advances.shop_id", "vendor_advances.id", "vendor_advances.vendor_id"]),
        sa.CheckConstraint("amount > 0", name="ck_advance_allocation_positive"),
    )
    op.create_table(
        "vendor_advance_refunds",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("shop_id", sa.Integer(), sa.ForeignKey("shop_details.id"), nullable=False),
        sa.Column("advance_id", sa.Integer(), nullable=False),
        sa.Column("received_account_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("refund_date", sa.Date(), nullable=False),
        sa.Column("reference_number", sa.String(100)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["shop_id", "advance_id"], ["vendor_advances.shop_id", "vendor_advances.id"]),
        sa.ForeignKeyConstraint(["shop_id", "received_account_id"], ["accounts.shop_id", "accounts.id"]),
        sa.CheckConstraint("amount > 0", name="ck_advance_refund_positive"),
    )


def downgrade() -> None:
    raise NotImplementedError("Vendor advance accounting records cannot be removed automatically")
