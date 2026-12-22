"""Add weighted stock valuation and inventory actions."""

from datetime import date

from alembic import op
import sqlalchemy as sa


revision = "d4c8e1b7a239"
down_revision = "c03d91a7f52b"
branch_labels = None
depends_on = None


SYSTEM_ACCOUNTS = (
    ("INVENTORY_RETURNS_CLEARING", "1210", "Supplier Returns Clearing", "ASSET"),
    ("OPENING_BALANCE_EQUITY", "3000", "Opening Balance Equity", "EQUITY"),
    ("INVENTORY_LOSS", "5200", "Inventory Loss / Damaged Goods", "EXPENSE"),
)


def _post_journal(connection, *, shop_id, source_type, source_id, entry_date, memo, lines):
    normalized = [
        (account_id, debit, credit, line_memo)
        for account_id, debit, credit, line_memo in lines
        if debit or credit
    ]
    if not normalized:
        return None
    entry_id = connection.execute(
        sa.text(
            "INSERT INTO journal_entries "
            "(shop_id, source_type, source_id, kind, entry_date, memo) "
            "VALUES (:shop_id, :source_type, :source_id, 'ORIGINAL', :entry_date, :memo) "
            "RETURNING id"
        ),
        {
            "shop_id": shop_id,
            "source_type": source_type,
            "source_id": source_id,
            "entry_date": entry_date,
            "memo": memo,
        },
    ).scalar_one()
    connection.execute(
        sa.text(
            "INSERT INTO journal_lines (shop_id, journal_entry_id, account_id, debit, credit, memo) "
            "VALUES (:shop_id, :entry_id, :account_id, :debit, :credit, :memo)"
        ),
        [
            {
                "shop_id": shop_id,
                "entry_id": entry_id,
                "account_id": account_id,
                "debit": debit,
                "credit": credit,
                "memo": line_memo,
            }
            for account_id, debit, credit, line_memo in normalized
        ],
    )
    return entry_id


def upgrade() -> None:
    connection = op.get_bind()
    for shop_id in connection.scalars(sa.text("SELECT id FROM shop_details")):
        for system_key, preferred_code, name, account_type in SYSTEM_ACCOUNTS:
            existing = connection.scalar(
                sa.text(
                    "SELECT id FROM accounts WHERE shop_id = :shop_id AND system_key = :system_key"
                ),
                {"shop_id": shop_id, "system_key": system_key},
            )
            if existing is not None:
                continue
            code = preferred_code
            suffix = 0
            while connection.scalar(
                sa.text(
                    "SELECT COUNT(*) FROM accounts WHERE shop_id = :shop_id "
                    "AND deleted_at IS NULL AND lower(code) = lower(:code)"
                ),
                {"shop_id": shop_id, "code": code},
            ):
                suffix += 1
                code = f"SYS-{system_key[:8]}-{suffix}"
            connection.execute(
                sa.text(
                    "INSERT INTO accounts (shop_id, code, name, account_type, is_system, system_key, description) "
                    "VALUES (:shop_id, :code, :name, :account_type, true, :system_key, "
                    "'System account; cannot be deleted')"
                ),
                {
                    "shop_id": shop_id,
                    "code": code,
                    "name": name,
                    "account_type": account_type,
                    "system_key": system_key,
                },
            )

    op.add_column(
        "inventory_balances",
        sa.Column("stock_value", sa.Numeric(18, 2), server_default="0", nullable=False),
    )
    op.create_check_constraint(
        "ck_inventory_stock_value_nonnegative", "inventory_balances", "stock_value >= 0"
    )
    op.add_column(
        "inventory_movements",
        sa.Column("value_delta", sa.Numeric(18, 2), server_default="0", nullable=False),
    )
    # This one-time schema backfill is the only authorized update of historical movements.
    op.execute("ALTER TABLE inventory_movements DISABLE TRIGGER inventory_movements_immutable")
    connection.execute(
        sa.text(
            "UPDATE inventory_movements AS movement "
            "SET value_delta = ROUND(movement.quantity_delta * COALESCE(("
            "SELECT item.cost_price FROM items AS item "
            "WHERE item.shop_id = movement.shop_id AND item.id = movement.item_id"
            "), 0), 2)"
        )
    )
    connection.execute(
        sa.text(
            "UPDATE inventory_balances AS balance "
            "SET stock_value = COALESCE(("
            "SELECT SUM(movement.value_delta) FROM inventory_movements AS movement "
            "WHERE movement.shop_id = balance.shop_id AND movement.item_id = balance.item_id"
            "), ROUND(balance.on_hand * COALESCE(("
            "SELECT item.cost_price FROM items AS item "
            "WHERE item.shop_id = balance.shop_id AND item.id = balance.item_id"
            "), 0), 2))"
        )
    )
    op.execute("ALTER TABLE inventory_movements ENABLE TRIGGER inventory_movements_immutable")
    op.add_column(
        "bill_inventory_receipts",
        sa.Column("journal_entry_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_bill_inventory_receipts_journal_entry",
        "bill_inventory_receipts",
        "journal_entries",
        ["shop_id", "journal_entry_id"],
        ["shop_id", "id"],
    )
    op.add_column(
        "bill_inventory_receipt_items",
        sa.Column("unit_cost", sa.Numeric(18, 4), server_default="0", nullable=False),
    )
    op.add_column(
        "bill_inventory_receipt_items",
        sa.Column("value_amount", sa.Numeric(18, 2), server_default="0", nullable=False),
    )
    connection.execute(
        sa.text(
            "UPDATE bill_inventory_receipt_items AS receipt_item "
            "SET unit_cost = COALESCE(("
            "SELECT item.cost_price FROM items AS item "
            "WHERE item.shop_id = receipt_item.shop_id AND item.id = receipt_item.item_id"
            "), 0), value_amount = ROUND(receipt_item.quantity_received * COALESCE(("
            "SELECT item.cost_price FROM items AS item "
            "WHERE item.shop_id = receipt_item.shop_id AND item.id = receipt_item.item_id"
            "), 0), 2)"
        )
    )
    op.create_table(
        "inventory_actions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("shop_id", sa.Integer(), sa.ForeignKey("shop_details.id"), nullable=False),
        sa.Column("action_number", sa.String(40), nullable=False),
        sa.Column("action_type", sa.String(32), nullable=False),
        sa.Column("action_date", sa.Date(), nullable=False),
        sa.Column("reason", sa.String(250), nullable=False),
        sa.Column("vendor_id", sa.Integer()),
        sa.Column("bill_id", sa.Integer()),
        sa.Column("offset_account_id", sa.Integer()),
        sa.Column("journal_entry_id", sa.Integer()),
        sa.Column("voided_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "action_number"),
        sa.ForeignKeyConstraint(["shop_id", "vendor_id"], ["vendors.shop_id", "vendors.id"]),
        sa.ForeignKeyConstraint(["shop_id", "bill_id"], ["bills.shop_id", "bills.id"]),
        sa.ForeignKeyConstraint(
            ["shop_id", "offset_account_id"], ["accounts.shop_id", "accounts.id"]
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "journal_entry_id"], ["journal_entries.shop_id", "journal_entries.id"]
        ),
        sa.CheckConstraint(
            "action_type IN ('MANUAL_RECEIPT', 'QUARANTINE', 'RELEASE', 'SUPPLIER_RETURN', 'WRITE_OFF')",
            name="ck_inventory_action_type",
        ),
        sa.CheckConstraint("length(trim(reason)) > 0", name="ck_inventory_action_reason"),
    )
    op.create_index(
        "ix_inventory_actions_shop_date", "inventory_actions", ["shop_id", "action_date"]
    )
    op.create_table(
        "inventory_action_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("shop_id", sa.Integer(), sa.ForeignKey("shop_details.id"), nullable=False),
        sa.Column("action_id", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("quarantined_quantity", sa.Numeric(18, 4), server_default="0", nullable=False),
        sa.Column("from_quarantine", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("unit_cost", sa.Numeric(18, 4), server_default="0", nullable=False),
        sa.Column("value_amount", sa.Numeric(18, 2), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "action_id", "item_id"),
        sa.ForeignKeyConstraint(
            ["shop_id", "action_id"], ["inventory_actions.shop_id", "inventory_actions.id"]
        ),
        sa.ForeignKeyConstraint(["shop_id", "item_id"], ["items.shop_id", "items.id"]),
        sa.CheckConstraint("quantity > 0", name="ck_inventory_action_quantity_positive"),
        sa.CheckConstraint(
            "quarantined_quantity >= 0 AND quarantined_quantity <= quantity",
            name="ck_inventory_action_quarantine_within_quantity",
        ),
        sa.CheckConstraint(
            "unit_cost >= 0 AND value_amount >= 0",
            name="ck_inventory_action_costs_nonnegative",
        ),
    )
    op.create_index(
        "ix_inventory_action_items_shop_item",
        "inventory_action_items",
        ["shop_id", "item_id"],
    )

    for shop_id, inventory_account_id, equity_account_id in connection.execute(
        sa.text(
            "SELECT shop.id, inventory.id, equity.id FROM shop_details AS shop "
            "JOIN accounts AS inventory ON inventory.shop_id = shop.id "
            "AND inventory.system_key = 'INVENTORY' "
            "JOIN accounts AS equity ON equity.shop_id = shop.id "
            "AND equity.system_key = 'OPENING_BALANCE_EQUITY'"
        )
    ):
        opening_movements = connection.execute(
            sa.text(
                "SELECT item_id, SUM(value_delta) AS value_amount "
                "FROM inventory_movements WHERE shop_id = :shop_id "
                "AND source_type = 'OPENING_BALANCE' AND kind = 'ADJUSTMENT' "
                "GROUP BY item_id HAVING SUM(value_delta) > 0"
            ),
            {"shop_id": shop_id},
        ).all()
        for item_id, value_amount in opening_movements:
            _post_journal(
                connection,
                shop_id=shop_id,
                source_type="INVENTORY_OPENING",
                source_id=item_id,
                entry_date=date.today(),
                memo=f"Opening stock valuation for item {item_id}",
                lines=[
                    (inventory_account_id, value_amount, 0, "Opening inventory value"),
                    (equity_account_id, 0, value_amount, "Opening stock offset"),
                ],
            )

        active_receipts = connection.execute(
            sa.text(
                "SELECT id, receipt_date FROM bill_inventory_receipts "
                "WHERE shop_id = :shop_id AND voided_at IS NULL ORDER BY id"
            ),
            {"shop_id": shop_id},
        ).all()
        for receipt_id, receipt_date in active_receipts:
            receipt_rows = connection.execute(
                sa.text(
                    "SELECT receipt_item.value_amount, bill_item.account_id "
                    "FROM bill_inventory_receipt_items AS receipt_item "
                    "JOIN bill_items AS bill_item ON bill_item.shop_id = receipt_item.shop_id "
                    "AND bill_item.id = receipt_item.bill_item_id "
                    "WHERE receipt_item.shop_id = :shop_id AND receipt_item.receipt_id = :receipt_id "
                    "ORDER BY receipt_item.id"
                ),
                {"shop_id": shop_id, "receipt_id": receipt_id},
            ).all()
            value_by_account = {}
            for value_amount, account_id in receipt_rows:
                value_by_account[account_id] = value_by_account.get(account_id, 0) + value_amount
            total_value = sum(value_by_account.values())
            if not total_value:
                continue
            entry_id = _post_journal(
                connection,
                shop_id=shop_id,
                source_type="BILL_INVENTORY_RECEIPT",
                source_id=receipt_id,
                entry_date=receipt_date,
                memo=f"Inventory receipt {receipt_id}",
                lines=[
                    (inventory_account_id, total_value, 0, "Received stock"),
                    *[
                        (account_id, 0, amount, "Capitalize received bill items")
                        for account_id, amount in value_by_account.items()
                        if amount
                    ],
                ],
            )
            connection.execute(
                sa.text(
                    "UPDATE bill_inventory_receipts SET journal_entry_id = :entry_id "
                    "WHERE shop_id = :shop_id AND id = :receipt_id"
                ),
                {"entry_id": entry_id, "shop_id": shop_id, "receipt_id": receipt_id},
            )


def downgrade() -> None:
    raise NotImplementedError("Weighted inventory valuation and stock actions are permanent ledger data")
