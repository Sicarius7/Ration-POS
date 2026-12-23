"""Remove quarantine and supplier-return stock features."""

from alembic import op
import sqlalchemy as sa


revision = "c8d7e2a1f604"
down_revision = "b17a9f2c64d1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    removed_actions = (
        "'QUARANTINE', 'RELEASE', 'SUPPLIER_RETURN'"
    )

    # On-hand already includes quarantined quantities; dropping the hold makes
    # them available without counting them a second time.
    connection.execute(
        sa.text(
            "UPDATE inventory_balances "
            "SET on_hand = on_hand - COALESCE(("
            "SELECT SUM(movement.quantity_delta) FROM inventory_movements AS movement "
            "WHERE movement.shop_id = inventory_balances.shop_id "
            "AND movement.item_id = inventory_balances.item_id "
            "AND movement.source_type = 'INVENTORY_ACTION' "
            f"AND movement.source_id IN (SELECT id FROM inventory_actions WHERE action_type = 'SUPPLIER_RETURN')"
            "), 0), "
            "stock_value = stock_value - COALESCE(("
            "SELECT SUM(movement.value_delta) FROM inventory_movements AS movement "
            "WHERE movement.shop_id = inventory_balances.shop_id "
            "AND movement.item_id = inventory_balances.item_id "
            "AND movement.source_type = 'INVENTORY_ACTION' "
            f"AND movement.source_id IN (SELECT id FROM inventory_actions WHERE action_type = 'SUPPLIER_RETURN')"
            "), 0) "
            "WHERE EXISTS ("
            "SELECT 1 FROM inventory_movements AS movement "
            "WHERE movement.shop_id = inventory_balances.shop_id "
            "AND movement.item_id = inventory_balances.item_id "
            "AND movement.source_type = 'INVENTORY_ACTION' "
            f"AND movement.source_id IN (SELECT id FROM inventory_actions WHERE action_type = 'SUPPLIER_RETURN')"
            ")"
        )
    )

    connection.execute(
        sa.text(
            "UPDATE inventory_actions SET journal_entry_id = NULL "
            "WHERE action_type = 'SUPPLIER_RETURN'"
        )
    )
    connection.execute(
        sa.text(
            "DELETE FROM journal_lines WHERE journal_entry_id IN ("
            "SELECT id FROM journal_entries "
            "WHERE source_type = 'INVENTORY_SUPPLIER_RETURN' "
            "AND source_id IN (SELECT id FROM inventory_actions WHERE action_type = 'SUPPLIER_RETURN')"
            ")"
        )
    )
    connection.execute(
        sa.text(
            "DELETE FROM journal_entries WHERE reverses_entry_id IN ("
            "SELECT id FROM journal_entries "
            "WHERE source_type = 'INVENTORY_SUPPLIER_RETURN' "
            "AND source_id IN (SELECT id FROM inventory_actions WHERE action_type = 'SUPPLIER_RETURN')"
            ")"
        )
    )
    connection.execute(
        sa.text(
            "DELETE FROM journal_entries "
            "WHERE source_type = 'INVENTORY_SUPPLIER_RETURN' "
            "AND source_id IN (SELECT id FROM inventory_actions WHERE action_type = 'SUPPLIER_RETURN')"
        )
    )

    if connection.dialect.name == "postgresql":
        op.execute("ALTER TABLE inventory_movements DISABLE TRIGGER inventory_movements_immutable")
    connection.execute(
        sa.text(
            "DELETE FROM inventory_movements WHERE kind = 'REVERSAL' "
            "AND reverses_movement_id IN ("
            "SELECT movement.id FROM inventory_movements AS movement "
            "WHERE movement.source_type = 'INVENTORY_ACTION' "
            f"AND movement.source_id IN (SELECT id FROM inventory_actions WHERE action_type IN ({removed_actions}))"
            ")"
        )
    )
    connection.execute(
        sa.text(
            "DELETE FROM inventory_movements WHERE source_type = 'INVENTORY_ACTION' "
            f"AND source_id IN (SELECT id FROM inventory_actions WHERE action_type IN ({removed_actions}))"
        )
    )
    if connection.dialect.name == "postgresql":
        op.execute("ALTER TABLE inventory_movements ENABLE TRIGGER inventory_movements_immutable")

    connection.execute(
        sa.text(
            "DELETE FROM inventory_action_items "
            f"WHERE action_id IN (SELECT id FROM inventory_actions WHERE action_type IN ({removed_actions}))"
        )
    )
    connection.execute(
        sa.text(
            "DELETE FROM inventory_actions "
            f"WHERE action_type IN ({removed_actions})"
        )
    )

    inspector = sa.inspect(connection)
    account_references = [
        (table, foreign_key["constrained_columns"][-1])
        for table in inspector.get_table_names()
        for foreign_key in inspector.get_foreign_keys(table)
        if foreign_key["referred_table"] == "accounts"
    ]
    clearing_account_ids = connection.scalars(
        sa.text(
            "SELECT id FROM accounts WHERE system_key = 'INVENTORY_RETURNS_CLEARING'"
        )
    ).all()
    for account_id in clearing_account_ids:
        is_referenced = any(
            connection.scalar(
                sa.text(
                    f"SELECT COUNT(*) FROM {table} WHERE {column} = :account_id"
                ),
                {"account_id": account_id},
            )
            for table, column in account_references
        )
        if is_referenced:
            connection.execute(
                sa.text(
                    "UPDATE accounts SET system_key = NULL, is_system = false, "
                    "deleted_at = CURRENT_TIMESTAMP WHERE id = :account_id"
                ),
                {"account_id": account_id},
            )
        else:
            connection.execute(
                sa.text("DELETE FROM accounts WHERE id = :account_id"),
                {"account_id": account_id},
            )

    with op.batch_alter_table("inventory_balances") as batch:
        batch.drop_constraint("ck_inventory_quarantine_within_on_hand", type_="check")
        batch.drop_column("quarantined")

    with op.batch_alter_table("inventory_movements") as batch:
        batch.drop_column("quarantined_delta")

    with op.batch_alter_table("bill_inventory_receipt_items") as batch:
        batch.drop_constraint(
            "ck_bill_inventory_quarantine_within_received", type_="check"
        )
        batch.drop_column("quarantined_quantity")

    with op.batch_alter_table("inventory_action_items") as batch:
        batch.drop_constraint(
            "ck_inventory_action_quarantine_within_quantity", type_="check"
        )
        batch.drop_column("quarantined_quantity")
        batch.drop_column("from_quarantine")

    action_foreign_keys = inspector.get_foreign_keys("inventory_actions")
    naming = {
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(column_1_name)s_%(referred_table_name)s"
    }
    with op.batch_alter_table(
        "inventory_actions", naming_convention=naming
    ) as batch:
        for foreign_key in action_foreign_keys:
            if not {"vendor_id", "bill_id"}.intersection(
                foreign_key["constrained_columns"]
            ):
                continue
            name = foreign_key["name"] or (
                f"fk_inventory_actions_{foreign_key['constrained_columns'][0]}_"
                f"{foreign_key['constrained_columns'][1]}_{foreign_key['referred_table']}"
            )
            batch.drop_constraint(name, type_="foreignkey")
        batch.drop_constraint("ck_inventory_action_type", type_="check")
        batch.create_check_constraint(
            "ck_inventory_action_type",
            "action_type IN ('MANUAL_RECEIPT', 'WRITE_OFF')",
        )
        batch.drop_column("vendor_id")
        batch.drop_column("bill_id")


def downgrade() -> None:
    raise NotImplementedError("Removed stock action history cannot be restored")
