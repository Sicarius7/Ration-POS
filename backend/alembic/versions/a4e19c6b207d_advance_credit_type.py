"""Represent existing advanced payments as vendor credits."""

from alembic import op
import sqlalchemy as sa

revision = "a4e19c6b207d"
down_revision = "f2d8a13c7910"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("vendor_credits") as batch:
        batch.alter_column("delivery_address_id", existing_type=sa.Integer(), nullable=True)
        batch.add_column(sa.Column("credit_type", sa.String(7), nullable=False, server_default="CREDIT"))
        batch.create_check_constraint("vendor_credit_type", "credit_type IN ('CREDIT', 'ADVANCE')")

    op.add_column("vendor_advances", sa.Column("credit_id", sa.Integer(), nullable=True))
    connection = op.get_bind()
    advances = connection.execute(sa.text(
        "SELECT id, shop_id, vendor_id, advance_number, amount, remaining, payment_date, "
        "notes, voided_at, created_at, updated_at, deleted_at FROM vendor_advances ORDER BY id"
    )).mappings().all()
    for advance in advances:
        number = advance["advance_number"]
        suffix = 0
        while connection.scalar(sa.text(
            "SELECT COUNT(*) FROM vendor_credits WHERE shop_id = :shop AND credit_note_number = :number"
        ), {"shop": advance["shop_id"], "number": number}):
            suffix += 1
            number = f"ADV-M{advance['id']}-{suffix}"
        remaining = advance["remaining"]
        status = (
            "VOID" if advance["voided_at"] is not None else
            "APPLIED" if remaining == 0 else
            "OPEN" if remaining == advance["amount"] else "PARTIALLY_APPLIED"
        )
        credit_id = connection.execute(sa.text(
            "INSERT INTO vendor_credits "
            "(shop_id, vendor_id, credit_note_number, credit_type, credit_date, tax_level, "
            "custom_fields, sub_total, discount_amount, discount_scope, adjustment, tax_amount, "
            "total, credits_remaining, status, notes, opened_at, created_at, updated_at, deleted_at) "
            "VALUES (:shop_id, :vendor_id, :number, 'ADVANCE', :payment_date, 'ITEM', "
            "'{}', 0, 0, 'NONE', 0, 0, :amount, :remaining, :status, :notes, "
            ":created_at, :created_at, :updated_at, :deleted_at) RETURNING id"
        ), {**advance, "number": number, "status": status}).scalar_one()
        connection.execute(sa.text(
            "UPDATE vendor_advances SET credit_id = :credit_id WHERE id = :id"
        ), {"credit_id": credit_id, "id": advance["id"]})

    with op.batch_alter_table("vendor_advances") as batch:
        batch.drop_constraint("ck_vendor_advance_balance", type_="check")
        batch.drop_column("remaining")
        batch.alter_column("credit_id", existing_type=sa.Integer(), nullable=False)
        batch.create_unique_constraint("uq_vendor_advances_shop_credit", ["shop_id", "credit_id"])
        batch.create_foreign_key(
            "fk_vendor_advances_credit", "vendor_credits",
            ["shop_id", "credit_id", "vendor_id"], ["shop_id", "id", "vendor_id"],
        )
        batch.create_check_constraint("ck_vendor_advance_amount", "amount > 0")


def downgrade() -> None:
    raise NotImplementedError("Advanced payment credit history cannot be downgraded automatically")
