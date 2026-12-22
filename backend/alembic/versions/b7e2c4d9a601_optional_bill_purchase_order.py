"""Allow bills without a purchase order.

Revision ID: b7e2c4d9a601
Revises: d8c491b7a205
"""

from alembic import op
import sqlalchemy as sa

revision = "b7e2c4d9a601"
down_revision = "d8c491b7a205"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("bills") as batch:
        batch.alter_column("purchase_order_id", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM bills WHERE purchase_order_id IS NULL")):
        raise RuntimeError("Cannot require purchase orders while standalone bills exist")
    with op.batch_alter_table("bills") as batch:
        batch.alter_column("purchase_order_id", existing_type=sa.Integer(), nullable=False)
