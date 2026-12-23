"""Enforce two-decimal precision for stored numeric values."""

from alembic import op
import sqlalchemy as sa


revision = "a19d2e7c4f31"
down_revision = "f3a9c2d6e810"
branch_labels = None
depends_on = None

NUMERIC_COLUMNS = {
    "tax_codes": {"rate_percent": (7, 4)},
    "items": {
        "length_cm": (12, 3),
        "width_cm": (12, 3),
        "height_cm": (12, 3),
        "weight_kg": (12, 4),
        "purchase_conversion_factor": (18, 4),
        "gst_rate_percent": (7, 4),
    },
    "purchase_order_items": {
        "purchase_conversion_factor": (18, 4),
        "quantity": (18, 4),
        "received_qty": (18, 4),
        "rate": (18, 4),
        "discount_percent": (7, 4),
    },
    "purchase_receive_items": {
        "ordered_qty": (18, 4),
        "already_received_qty": (18, 4),
        "in_transit_qty": (18, 4),
        "quantity_to_receive": (18, 4),
    },
    "inventory_balances": {"on_hand": (18, 4)},
    "inventory_movements": {"quantity_delta": (18, 4)},
    "bill_items": {
        "purchase_conversion_factor": (18, 4),
        "quantity": (18, 4),
        "rate": (18, 4),
        "discount_percent": (7, 4),
    },
    "bill_inventory_receipt_items": {
        "quantity_received": (18, 4),
        "unit_cost": (18, 4),
    },
    "inventory_action_items": {
        "quantity": (18, 4),
        "unit_cost": (18, 4),
    },
    "vendor_credit_items": {
        "purchase_conversion_factor": (18, 4),
        "quantity": (18, 4),
        "rate": (18, 4),
        "discount_percent": (7, 4),
    },
    "pos_sale_items": {
        "quantity": (18, 4),
        "gst_rate_percent": (7, 4),
        "unit_cost": (18, 4),
    },
    "pos_return_items": {
        "quantity": (18, 4),
        "gst_rate_percent": (7, 4),
        "unit_cost": (18, 4),
    },
}

POSITIVE_COLUMNS = {
    ("items", "purchase_conversion_factor"),
    ("purchase_order_items", "purchase_conversion_factor"),
    ("purchase_order_items", "quantity"),
    ("bill_items", "purchase_conversion_factor"),
    ("bill_items", "quantity"),
    ("bill_inventory_receipt_items", "quantity_received"),
    ("inventory_action_items", "quantity"),
    ("vendor_credit_items", "purchase_conversion_factor"),
    ("vendor_credit_items", "quantity"),
    ("pos_sale_items", "quantity"),
    ("pos_return_items", "quantity"),
}


def _rounded_value(table: str, column: str) -> str:
    identifier = f'"{column}"'
    rounded = f"round({identifier}, 2)"
    if (table, column) in POSITIVE_COLUMNS:
        return f"CASE WHEN {identifier} > 0 AND {rounded} = 0 THEN 0.01 ELSE {rounded} END"
    return rounded


def upgrade() -> None:
    connection = op.get_bind()
    for table, columns in NUMERIC_COLUMNS.items():
        if not (table == "inventory_movements" and connection.dialect.name == "postgresql"):
            for column in columns:
                op.execute(
                    sa.text(
                        f'UPDATE "{table}" SET "{column}" = {_rounded_value(table, column)}'
                    )
                )
        with op.batch_alter_table(table) as batch:
            for column, (precision, scale) in columns.items():
                batch.alter_column(
                    column,
                    existing_type=sa.Numeric(precision, scale),
                    type_=sa.Numeric(precision, 2),
                )


def downgrade() -> None:
    for table, columns in NUMERIC_COLUMNS.items():
        with op.batch_alter_table(table) as batch:
            for column, (precision, scale) in columns.items():
                batch.alter_column(
                    column,
                    existing_type=sa.Numeric(precision, 2),
                    type_=sa.Numeric(precision, scale),
                )
