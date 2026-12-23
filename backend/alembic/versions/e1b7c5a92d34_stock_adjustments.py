"""Add directional stock adjustments and their gain account."""

from alembic import op
import sqlalchemy as sa


revision = "e1b7c5a92d34"
down_revision = "c8d7e2a1f604"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    with op.batch_alter_table("inventory_actions") as batch:
        batch.drop_constraint("ck_inventory_action_type", type_="check")
        batch.add_column(sa.Column("adjustment_direction", sa.String(length=8)))
        batch.add_column(sa.Column("reason_code", sa.String(length=32)))

    connection.execute(
        sa.text(
            "UPDATE inventory_actions "
            "SET action_type = 'STOCK_ADJUSTMENT', "
            "adjustment_direction = 'DECREASE', reason_code = 'OTHER', "
            "reason = COALESCE(NULLIF(trim(reason), ''), 'Legacy write-off; no reason recorded') "
            "WHERE action_type = 'WRITE_OFF'"
        )
    )

    with op.batch_alter_table("inventory_actions") as batch:
        batch.create_check_constraint(
            "ck_inventory_action_type",
            "action_type IN ('MANUAL_RECEIPT', 'STOCK_ADJUSTMENT')",
        )
        batch.create_check_constraint(
            "inventory_adjustment_direction",
            "adjustment_direction IN ('INCREASE', 'DECREASE')",
        )
        batch.create_check_constraint(
            "inventory_adjustment_reason",
            "reason_code IN ('EXPIRED', 'SPOILED', 'DAMAGED', 'STOLEN', "
            "'PHYSICAL_COUNT', 'ENTRY_CORRECTION', 'OTHER')",
        )
        batch.create_check_constraint(
            "ck_inventory_action_adjustment_fields",
            "(action_type = 'MANUAL_RECEIPT' AND adjustment_direction IS NULL AND reason_code IS NULL) "
            "OR (action_type = 'STOCK_ADJUSTMENT' AND adjustment_direction IS NOT NULL AND reason_code IS NOT NULL)",
        )
        batch.create_check_constraint(
            "ck_inventory_action_other_reason_details",
            "reason_code IS NULL OR reason_code <> 'OTHER' "
            "OR (reason IS NOT NULL AND length(trim(reason)) > 0)",
        )

    shop_ids = connection.scalars(sa.text("SELECT id FROM shop_details")).all()
    for shop_id in shop_ids:
        code = "4200"
        while connection.scalar(
            sa.text(
                "SELECT 1 FROM accounts WHERE shop_id = :shop_id "
                "AND lower(code) = lower(:code) AND deleted_at IS NULL"
            ),
            {"shop_id": shop_id, "code": code},
        ):
            code = str(int(code) + 1)
        connection.execute(
            sa.text(
                "INSERT INTO accounts "
                "(shop_id, code, name, account_type, is_system, system_key, description, "
                "created_at, updated_at) "
                "VALUES (:shop_id, :code, 'Inventory Adjustment Gain', 'INCOME', "
                "true, 'INVENTORY_ADJUSTMENT_GAIN', "
                "'System account; cannot be deleted', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {"shop_id": shop_id, "code": code},
        )


def downgrade() -> None:
    raise NotImplementedError("Stock adjustment history cannot be safely downgraded")
