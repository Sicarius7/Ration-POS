"""Allow stock actions without a reason."""

from alembic import op
import sqlalchemy as sa


revision = "e01f2a9b7c41"
down_revision = "d4c8e1b7a239"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_inventory_action_reason", "inventory_actions", type_="check"
    )
    op.alter_column("inventory_actions", "reason", existing_type=sa.String(250), nullable=True)


def downgrade() -> None:
    op.execute(
        "UPDATE inventory_actions SET reason = 'Stock action' "
        "WHERE reason IS NULL OR length(trim(reason)) = 0"
    )
    op.alter_column("inventory_actions", "reason", existing_type=sa.String(250), nullable=False)
    op.create_check_constraint(
        "ck_inventory_action_reason",
        "inventory_actions",
        "length(trim(reason)) > 0",
    )
