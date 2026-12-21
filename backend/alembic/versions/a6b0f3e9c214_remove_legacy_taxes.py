"""Remove legacy non-GST taxes.

Revision ID: a6b0f3e9c214
Revises: f4820a6bc915
"""

from alembic import op
import sqlalchemy as sa

revision = "a6b0f3e9c214"
down_revision = "f4820a6bc915"
branch_labels = None
depends_on = None

_REMOVED_COLUMNS = {
    "purchase_orders": ("tcs_tax_id", "tcs_amount"),
    "purchase_order_items": ("tds_tax_id",),
    "bills": ("tcs_tax_id", "tcs_amount", "tds_amount"),
    "bill_items": ("tds_tax_id", "tds_amount"),
    "vendor_credits": ("tcs_tax_id", "tcs_amount"),
    "vendor_credit_items": ("tds_tax_id",),
}


def upgrade() -> None:
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    for table, columns in _REMOVED_COLUMNS.items():
        conditions = [f"{column} IS NOT NULL" if column.endswith("_id") else f"{column} <> 0" for column in columns]
        if connection.scalar(sa.text(f"SELECT COUNT(*) FROM {table} WHERE {' OR '.join(conditions)}")):
            raise RuntimeError("Cannot remove legacy tax data from existing transactions without rebuilding their accounting records")

    for table in inspector.get_table_names():
        for foreign_key in inspector.get_foreign_keys(table):
            if foreign_key["referred_table"] != "accounts":
                continue
            account_column = foreign_key["constrained_columns"][-1]
            extra_filter = " AND record.tax_type = 'GST'" if table == "tax_codes" else ""
            query = sa.text(
                f"SELECT COUNT(*) FROM {table} AS record WHERE record.{account_column} IN "
                "(SELECT id FROM accounts WHERE system_key IN ('TDS_PAYABLE', 'TCS_RECEIVABLE'))"
                f"{extra_filter}"
            )
            if connection.scalar(query):
                raise RuntimeError("Cannot remove legacy tax accounts while other records reference them")

    for table in ("purchase_orders", "purchase_order_items", "bills", "bill_items", "vendor_credits", "vendor_credit_items"):
        column = "transaction_tax_id" if table in ("purchase_orders", "bills", "vendor_credits") else "tax_code_id"
        query = sa.text(
            f"SELECT COUNT(*) FROM {table} WHERE {column} IN "
            "(SELECT id FROM tax_codes WHERE tax_type <> 'GST')"
        )
        if connection.scalar(query):
            raise RuntimeError("Cannot remove a legacy tax code referenced as a GST code")

    connection.execute(sa.text("DELETE FROM tax_codes WHERE tax_type <> 'GST'"))
    connection.execute(sa.text("DELETE FROM accounts WHERE system_key IN ('TDS_PAYABLE', 'TCS_RECEIVABLE')"))

    naming = {"fk": "fk_%(table_name)s_%(column_0_name)s_%(column_1_name)s_%(referred_table_name)s"}
    for table, columns in _REMOVED_COLUMNS.items():
        foreign_keys = inspector.get_foreign_keys(table)
        with op.batch_alter_table(table, naming_convention=naming) as batch:
            for foreign_key in foreign_keys:
                if not any(column in foreign_key["constrained_columns"] for column in columns):
                    continue
                name = foreign_key["name"] or (
                    f"fk_{table}_{foreign_key['constrained_columns'][0]}_"
                    f"{foreign_key['constrained_columns'][1]}_{foreign_key['referred_table']}"
                )
                batch.drop_constraint(name, type_="foreignkey")
            for column in columns:
                batch.drop_column(column)

    with op.batch_alter_table("tax_codes") as batch:
        batch.drop_constraint("tax_type", type_="check")
        batch.create_check_constraint("tax_type", "tax_type = 'GST'")
    if connection.dialect.name == "sqlite":
        op.create_index(
            "uq_tax_codes_active_code",
            "tax_codes",
            ["shop_id", sa.text("lower(code)")],
            unique=True,
            sqlite_where=sa.text("deleted_at IS NULL"),
        )


def downgrade() -> None:
    raise NotImplementedError("Removing legacy tax data cannot be reversed")