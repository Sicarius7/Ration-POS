"""Add vendor credit discount and GST percentage snapshots."""

from alembic import op
import sqlalchemy as sa

revision = "e83a7c591db2"
down_revision = "c51a827df430"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("vendor_credits") as batch:
        batch.add_column(sa.Column("transaction_gst_percent", sa.Numeric(7, 2), nullable=True))
        batch.add_column(sa.Column(
            "discount_scope",
            sa.Enum("NONE", "ITEM", "ORDER", name="credit_discount_scope", native_enum=False, create_constraint=True),
            nullable=False, server_default=sa.text("'NONE'"),
        ))
        batch.add_column(sa.Column("order_discount_percent", sa.Numeric(5, 2), nullable=True))
    op.execute("UPDATE vendor_credits SET discount_scope = 'ORDER' WHERE discount_amount <> 0")
    with op.batch_alter_table("vendor_credit_items") as batch:
        batch.add_column(sa.Column("discount_percent", sa.Numeric(7, 4), nullable=False, server_default=sa.text("0")))
        batch.add_column(sa.Column("gst_rate_percent", sa.Numeric(5, 2), nullable=True))
        batch.create_check_constraint("ck_vendor_credit_item_discount", "discount_percent >= 0 AND discount_percent <= 100")


def downgrade() -> None:
    connection = op.get_bind()
    if connection.scalar(sa.text(
        "SELECT COUNT(*) FROM vendor_credits WHERE transaction_gst_percent IS NOT NULL "
        "OR order_discount_percent IS NOT NULL OR discount_scope = 'ITEM'"
    )) or connection.scalar(sa.text(
        "SELECT COUNT(*) FROM vendor_credit_items WHERE discount_percent <> 0 OR gst_rate_percent IS NOT NULL"
    )):
        raise RuntimeError("Cannot downgrade while vendor credits use percentage discounts or GST snapshots")
    with op.batch_alter_table("vendor_credit_items") as batch:
        batch.drop_constraint("ck_vendor_credit_item_discount", type_="check")
        batch.drop_column("gst_rate_percent")
        batch.drop_column("discount_percent")
    with op.batch_alter_table("vendor_credits") as batch:
        batch.drop_column("order_discount_percent")
        batch.drop_column("discount_scope")
        batch.drop_column("transaction_gst_percent")
