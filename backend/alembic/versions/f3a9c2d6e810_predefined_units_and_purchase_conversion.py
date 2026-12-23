"""Add predefined units and purchase-to-stock conversions."""

from alembic import op
import sqlalchemy as sa


revision = "f3a9c2d6e810"
down_revision = "e1b7c5a92d34"
branch_labels = None
depends_on = None

UNITS = (
    ("Piece", "pc", "COUNT"),
    ("Gram", "g", "MASS"),
    ("Kilogram", "kg", "MASS"),
    ("Milliliter", "ml", "VOLUME"),
    ("Liter", "L", "VOLUME"),
    ("Centimeter", "cm", "LENGTH"),
    ("Meter", "m", "LENGTH"),
    ("Bag", "bag", "PACKAGE"),
    ("Box", "box", "PACKAGE"),
    ("Pack", "pack", "PACKAGE"),
    ("Roll", "roll", "PACKAGE"),
)


def upgrade() -> None:
    connection = op.get_bind()
    with op.batch_alter_table("units") as batch:
        batch.add_column(
            sa.Column("unit_type", sa.String(length=16), server_default="LEGACY", nullable=False)
        )
        batch.add_column(
            sa.Column("is_predefined", sa.Boolean(), server_default=sa.false(), nullable=False)
        )

    for shop_id, in connection.execute(sa.text("SELECT id FROM shop_details")).all():
        active_units = {
            abbreviation.lower()
            for abbreviation, in connection.execute(
                sa.text(
                    "SELECT abbreviation FROM units "
                    "WHERE shop_id = :shop_id AND deleted_at IS NULL"
                ),
                {"shop_id": shop_id},
            ).all()
        }
        for name, abbreviation, unit_type in UNITS:
            if abbreviation.lower() in active_units:
                connection.execute(
                    sa.text(
                        "UPDATE units SET is_predefined = true, unit_type = :unit_type "
                        "WHERE shop_id = :shop_id AND lower(abbreviation) = lower(:abbreviation) "
                        "AND deleted_at IS NULL"
                    ),
                    {
                        "shop_id": shop_id,
                        "abbreviation": abbreviation,
                        "unit_type": unit_type,
                    },
                )
                continue
            connection.execute(
                sa.text(
                    "INSERT INTO units "
                    "(shop_id, name, abbreviation, unit_type, is_predefined, created_at, updated_at) "
                    "VALUES (:shop_id, :name, :abbreviation, :unit_type, true, "
                    "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ),
                {
                    "shop_id": shop_id,
                    "name": name,
                    "abbreviation": abbreviation,
                    "unit_type": unit_type,
                },
            )

    with op.batch_alter_table("items") as batch:
        batch.add_column(sa.Column("purchase_unit_id", sa.Integer(), nullable=True))
        batch.add_column(
            sa.Column(
                "purchase_conversion_factor",
                sa.Numeric(18, 4),
                server_default="1",
                nullable=False,
            )
        )
    connection.execute(
        sa.text("UPDATE items SET purchase_unit_id = unit_id WHERE purchase_unit_id IS NULL")
    )
    with op.batch_alter_table("items") as batch:
        batch.alter_column("purchase_unit_id", existing_type=sa.Integer(), nullable=False)
        batch.create_foreign_key(
            "fk_items_purchase_unit",
            "units",
            ["shop_id", "purchase_unit_id"],
            ["shop_id", "id"],
        )
        batch.create_check_constraint(
            "ck_item_purchase_conversion_positive", "purchase_conversion_factor > 0"
        )

    _add_transaction_unit_columns("purchase_order_items", required=True)
    _add_transaction_unit_columns("bill_items", required=False)
    _add_transaction_unit_columns("vendor_credit_items", required=False)


def _add_transaction_unit_columns(table_name: str, *, required: bool) -> None:
    connection = op.get_bind()
    with op.batch_alter_table(table_name) as batch:
        batch.add_column(sa.Column("purchase_unit_id", sa.Integer(), nullable=True))
        batch.add_column(
            sa.Column(
                "purchase_conversion_factor",
                sa.Numeric(18, 4),
                server_default="1",
                nullable=False,
            )
        )

    connection.execute(
        sa.text(
            f"UPDATE {table_name} SET purchase_unit_id = "
            "(SELECT items.unit_id FROM items WHERE items.shop_id = "
            f"{table_name}.shop_id AND items.id = {table_name}.item_id) "
            "WHERE purchase_unit_id IS NULL AND item_id IS NOT NULL"
        )
    )

    with op.batch_alter_table(table_name) as batch:
        if required:
            batch.alter_column(
                "purchase_unit_id", existing_type=sa.Integer(), nullable=False
            )
        batch.create_foreign_key(
            f"fk_{table_name}_purchase_unit",
            "units",
            ["shop_id", "purchase_unit_id"],
            ["shop_id", "id"],
        )
        batch.create_check_constraint(
            f"ck_{table_name}_purchase_conversion_positive",
            "purchase_conversion_factor > 0",
        )


def downgrade() -> None:
    raise NotImplementedError("Purchase unit history cannot be safely downgraded")
