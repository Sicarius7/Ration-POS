"""Add shop-scoped audit log entries."""

from alembic import op
import sqlalchemy as sa


revision = "f6a29c31b710"
down_revision = "a19d2e7c4f31"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_log_entries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("shop_id", sa.Integer(), nullable=False),
        sa.Column("entity_type", sa.String(length=40), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("parent_entity_type", sa.String(length=40), nullable=True),
        sa.Column("parent_entity_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("actor", sa.String(length=80), server_default="SYSTEM", nullable=False),
        sa.Column("changes", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["shop_id"], ["shop_details.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_audit_log_entries_shop_entity",
        "audit_log_entries",
        ["shop_id", "entity_type", "entity_id"],
    )
    op.create_index(
        "ix_audit_log_entries_shop_parent",
        "audit_log_entries",
        ["shop_id", "parent_entity_type", "parent_entity_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_audit_log_entries_shop_parent", table_name="audit_log_entries")
    op.drop_index("ix_audit_log_entries_shop_entity", table_name="audit_log_entries")
    op.drop_table("audit_log_entries")
