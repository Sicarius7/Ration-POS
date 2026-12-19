"""Initial multi-shop inventory and AP schema

Revision ID: 29b6fd6247a5
Revises:
Create Date: 2026-12-19 21:19:57.867804
"""
from alembic import op
import sqlalchemy as sa


revision = '29b6fd6247a5'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('shop_details',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_name', sa.String(length=160), nullable=False),
    sa.Column('legal_name', sa.String(length=200), nullable=True),
    sa.Column('tax_registration_id', sa.String(length=30), nullable=True),
    sa.Column('contact_email', sa.String(length=254), nullable=True),
    sa.Column('contact_phone', sa.String(length=32), nullable=True),
    sa.Column('default_currency', sa.String(length=3), server_default=sa.text("'INR'"), nullable=False),
    sa.Column('default_address_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('addresses',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('label', sa.String(length=100), nullable=False),
    sa.Column('owner_type', sa.Enum('SHOP', 'VENDOR', 'CUSTOMER', name='address_owner', native_enum=False, create_constraint=True), nullable=False),
    sa.Column('owner_id', sa.Integer(), nullable=False),
    sa.Column('line1', sa.String(length=200), nullable=False),
    sa.Column('line2', sa.String(length=200), nullable=True),
    sa.Column('city', sa.String(length=100), nullable=False),
    sa.Column('state', sa.String(length=100), nullable=False),
    sa.Column('postal_code', sa.String(length=20), nullable=False),
    sa.Column('country', sa.String(length=2), server_default=sa.text("'IN'"), nullable=False),
    sa.Column('is_default', sa.Boolean(), server_default=sa.text('(false)'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id')
    )
    op.create_index('uq_addresses_owner_label_active', 'addresses', ['shop_id', 'owner_type', 'owner_id', 'label'], unique=True, postgresql_where=sa.text('deleted_at IS NULL'), sqlite_where=sa.text('deleted_at IS NULL'))
    if op.get_bind().dialect.name == "postgresql":
        op.create_foreign_key(
            'fk_shop_default_address_same_shop',
            'shop_details',
            'addresses',
            ['id', 'default_address_id'],
            ['shop_id', 'id'],
        )
    elif op.get_bind().dialect.name == "sqlite":
        op.execute(
            """
            CREATE TRIGGER shop_default_address_same_shop_insert
            BEFORE INSERT ON shop_details
            WHEN NEW.default_address_id IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM addresses
                WHERE id = NEW.default_address_id AND shop_id = NEW.id
            )
            BEGIN SELECT RAISE(ABORT, 'default address must belong to this shop'); END
            """
        )
        op.execute(
            """
            CREATE TRIGGER shop_default_address_same_shop_update
            BEFORE UPDATE OF default_address_id ON shop_details
            WHEN NEW.default_address_id IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM addresses
                WHERE id = NEW.default_address_id AND shop_id = NEW.id
            )
            BEGIN SELECT RAISE(ABORT, 'default address must belong to this shop'); END
            """
        )
    op.create_table('accounts',
    sa.Column('code', sa.String(length=32), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('account_type', sa.Enum('ASSET', 'LIABILITY', 'EQUITY', 'INCOME', 'EXPENSE', name='account_type', native_enum=False, create_constraint=True), nullable=False),
    sa.Column('is_system', sa.Boolean(), nullable=False),
    sa.Column('system_key', sa.String(length=32), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('length(trim(name)) > 0', name='ck_accounts_name'),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id'),
    sa.UniqueConstraint('shop_id', 'system_key')
    )
    op.create_table('brands',
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id')
    )
    op.create_table('categories',
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('parent_id', sa.Integer(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['shop_id', 'parent_id'], ['categories.shop_id', 'categories.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id')
    )
    op.create_table('document_sequences',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('document_type', sa.String(length=32), nullable=False),
    sa.Column('scope_key', sa.String(length=64), nullable=False),
    sa.Column('next_value', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'document_type', 'scope_key')
    )
    op.create_table('journal_entries',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('source_type', sa.String(length=32), nullable=False),
    sa.Column('source_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.Enum('ORIGINAL', 'REVERSAL', name='journal_kind', native_enum=False, create_constraint=True), nullable=False),
    sa.Column('entry_date', sa.Date(), nullable=False),
    sa.Column('memo', sa.String(length=255), nullable=True),
    sa.Column('reverses_entry_id', sa.Integer(), nullable=True),
    sa.Column('posted_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['shop_id', 'reverses_entry_id'], ['journal_entries.shop_id', 'journal_entries.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id'),
    sa.UniqueConstraint('shop_id', 'reverses_entry_id'),
    sa.UniqueConstraint('shop_id', 'source_type', 'source_id', 'kind')
    )
    op.create_table('manufacturers',
    sa.Column('name', sa.String(length=160), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id')
    )
    op.create_table('shipment_preferences',
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id')
    )
    op.create_table('units',
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('abbreviation', sa.String(length=16), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id')
    )
    op.create_table('vendors',
    sa.Column('name', sa.String(length=160), nullable=False),
    sa.Column('tax_registration_id', sa.String(length=30), nullable=True),
    sa.Column('email', sa.String(length=254), nullable=True),
    sa.Column('phone', sa.String(length=32), nullable=True),
    sa.Column('payment_terms', sa.Enum('DUE_ON_RECEIPT', 'NET_7', 'NET_15', 'NET_30', 'NET_45', 'NET_60', 'CUSTOM', name='vendor_payment_terms', native_enum=False, create_constraint=True), nullable=False),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id')
    )
    op.create_table('items',
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('type', sa.String(length=10), server_default=sa.text("'GOODS'"), nullable=False),
    sa.Column('category_id', sa.Integer(), nullable=True),
    sa.Column('brand_id', sa.Integer(), nullable=True),
    sa.Column('manufacturer_id', sa.Integer(), nullable=True),
    sa.Column('length_cm', sa.Numeric(precision=12, scale=3), nullable=True),
    sa.Column('width_cm', sa.Numeric(precision=12, scale=3), nullable=True),
    sa.Column('height_cm', sa.Numeric(precision=12, scale=3), nullable=True),
    sa.Column('weight_kg', sa.Numeric(precision=12, scale=4), nullable=True),
    sa.Column('item_type', sa.Enum('SINGLE_ITEM', 'CONTAINS_VARIANTS', name='item_type', native_enum=False, create_constraint=True), server_default=sa.text("'SINGLE_ITEM'"), nullable=False),
    sa.Column('unit_id', sa.Integer(), nullable=False),
    sa.Column('sku', sa.String(length=80), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('sales_info_enabled', sa.Boolean(), nullable=False),
    sa.Column('selling_price', sa.Numeric(precision=18, scale=2), nullable=True),
    sa.Column('sales_account_id', sa.Integer(), nullable=True),
    sa.Column('sales_description', sa.Text(), nullable=True),
    sa.Column('purchase_info_enabled', sa.Boolean(), nullable=False),
    sa.Column('cost_price', sa.Numeric(precision=18, scale=2), nullable=True),
    sa.Column('purchase_account_id', sa.Integer(), nullable=True),
    sa.Column('purchase_description', sa.Text(), nullable=True),
    sa.Column('preferred_vendor_id', sa.Integer(), nullable=True),
    sa.Column('is_returnable', sa.Boolean(), server_default=sa.text('(true)'), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("item_type IN ('SINGLE_ITEM', 'CONTAINS_VARIANTS')", name='ck_item_type'),
    sa.CheckConstraint("type = 'GOODS'", name='ck_item_type_goods'),
    sa.CheckConstraint('cost_price IS NULL OR cost_price >= 0', name='ck_item_cost_nonnegative'),
    sa.CheckConstraint('height_cm IS NULL OR height_cm >= 0', name='ck_item_height_nonnegative'),
    sa.CheckConstraint('length_cm IS NULL OR length_cm >= 0', name='ck_item_length_nonnegative'),
    sa.CheckConstraint('selling_price IS NULL OR selling_price >= 0', name='ck_item_price_nonnegative'),
    sa.CheckConstraint('weight_kg IS NULL OR weight_kg >= 0', name='ck_item_weight_nonnegative'),
    sa.CheckConstraint('width_cm IS NULL OR width_cm >= 0', name='ck_item_width_nonnegative'),
    sa.ForeignKeyConstraint(['shop_id', 'brand_id'], ['brands.shop_id', 'brands.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'category_id'], ['categories.shop_id', 'categories.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'manufacturer_id'], ['manufacturers.shop_id', 'manufacturers.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'preferred_vendor_id'], ['vendors.shop_id', 'vendors.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'purchase_account_id'], ['accounts.shop_id', 'accounts.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'sales_account_id'], ['accounts.shop_id', 'accounts.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'unit_id'], ['units.shop_id', 'units.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id')
    )
    op.create_table('journal_lines',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('journal_entry_id', sa.Integer(), nullable=False),
    sa.Column('account_id', sa.Integer(), nullable=False),
    sa.Column('debit', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('credit', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('memo', sa.String(length=255), nullable=True),
    sa.CheckConstraint('(debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0)', name='ck_journal_line_one_side'),
    sa.ForeignKeyConstraint(['shop_id', 'account_id'], ['accounts.shop_id', 'accounts.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'journal_entry_id'], ['journal_entries.shop_id', 'journal_entries.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('tax_codes',
    sa.Column('code', sa.String(length=32), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('tax_type', sa.Enum('GST', 'TDS', 'TCS', name='tax_type', native_enum=False, create_constraint=True), nullable=False),
    sa.Column('rate_percent', sa.Numeric(precision=7, scale=4), nullable=False),
    sa.Column('account_id', sa.Integer(), nullable=True),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('(true)'), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('rate_percent >= 0 AND rate_percent <= 100', name='ck_tax_rate'),
    sa.ForeignKeyConstraint(['shop_id', 'account_id'], ['accounts.shop_id', 'accounts.id'], name='fk_tax_account'),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id')
    )
    op.create_table('inventory_balances',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('item_id', sa.Integer(), nullable=False),
    sa.Column('on_hand', sa.Numeric(precision=18, scale=4), server_default=sa.text('0'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint('on_hand >= 0', name='ck_inventory_on_hand_nonnegative'),
    sa.ForeignKeyConstraint(['shop_id', 'item_id'], ['items.shop_id', 'items.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'item_id')
    )
    op.create_table('inventory_movements',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('item_id', sa.Integer(), nullable=False),
    sa.Column('source_type', sa.String(length=32), nullable=False),
    sa.Column('source_id', sa.Integer(), nullable=False),
    sa.Column('source_line_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.Enum('RECEIPT', 'REVERSAL', 'ADJUSTMENT', name='movement_kind', native_enum=False, create_constraint=True), nullable=False),
    sa.Column('quantity_delta', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.Column('reverses_movement_id', sa.Integer(), nullable=True),
    sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['shop_id', 'item_id'], ['items.shop_id', 'items.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'reverses_movement_id'], ['inventory_movements.shop_id', 'inventory_movements.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id'),
    sa.UniqueConstraint('shop_id', 'reverses_movement_id'),
    sa.UniqueConstraint('shop_id', 'source_type', 'source_id', 'source_line_id', 'kind')
    )
    op.create_table('item_identifiers',
    sa.Column('item_id', sa.Integer(), nullable=False),
    sa.Column('identifier', sa.String(length=120), nullable=False),
    sa.Column('kind', sa.String(length=30), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['shop_id', 'item_id'], ['items.shop_id', 'items.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id'),
    sa.UniqueConstraint('shop_id', 'identifier')
    )
    op.create_table('item_media',
    sa.Column('item_id', sa.Integer(), nullable=False),
    sa.Column('role', sa.String(length=16), nullable=False),
    sa.Column('storage_key', sa.String(length=500), nullable=False),
    sa.Column('original_name', sa.String(length=255), nullable=False),
    sa.Column('content_type', sa.String(length=100), nullable=False),
    sa.Column('size_bytes', sa.Integer(), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['shop_id', 'item_id'], ['items.shop_id', 'items.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('storage_key')
    )
    op.create_table('purchase_orders',
    sa.Column('vendor_id', sa.Integer(), nullable=False),
    sa.Column('delivery_address_id', sa.Integer(), nullable=False),
    sa.Column('delivery_address_snapshot', sa.JSON(), nullable=True),
    sa.Column('shop_snapshot', sa.JSON(), nullable=True),
    sa.Column('po_number', sa.String(length=40), nullable=False),
    sa.Column('reference_number', sa.String(length=100), nullable=True),
    sa.Column('order_date', sa.Date(), nullable=False),
    sa.Column('delivery_date', sa.Date(), nullable=True),
    sa.Column('payment_terms', sa.Enum('DUE_ON_RECEIPT', 'NET_7', 'NET_15', 'NET_30', 'NET_45', 'NET_60', 'CUSTOM', name='po_payment_terms', native_enum=False, create_constraint=True), nullable=False),
    sa.Column('shipment_preference_id', sa.Integer(), nullable=True),
    sa.Column('tax_level', sa.Enum('TRANSACTION', 'ITEM', name='po_tax_level', native_enum=False, create_constraint=True), nullable=False),
    sa.Column('transaction_tax_id', sa.Integer(), nullable=True),
    sa.Column('discount_scope', sa.Enum('NONE', 'ITEM', 'ORDER', name='po_discount_scope', native_enum=False, create_constraint=True), nullable=False),
    sa.Column('order_discount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('adjustment', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('tcs_tax_id', sa.Integer(), nullable=True),
    sa.Column('sub_total', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('tax_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('tcs_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('total', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('terms_and_conditions', sa.Text(), nullable=True),
    sa.Column('pdf_template_id', sa.String(length=100), nullable=True),
    sa.Column('custom_fields', sa.JSON(), nullable=False),
    sa.Column('status', sa.Enum('DRAFT', 'SENT', 'PARTIALLY_RECEIVED', 'RECEIVED', 'CANCELLED', name='po_status', native_enum=False, create_constraint=True), server_default=sa.text("'DRAFT'"), nullable=False),
    sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('delivery_date IS NULL OR delivery_date >= order_date', name='ck_po_dates'),
    sa.CheckConstraint('total >= 0', name='ck_po_total'),
    sa.ForeignKeyConstraint(['shop_id', 'delivery_address_id'], ['addresses.shop_id', 'addresses.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'shipment_preference_id'], ['shipment_preferences.shop_id', 'shipment_preferences.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'transaction_tax_id'], ['tax_codes.shop_id', 'tax_codes.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'vendor_id'], ['vendors.shop_id', 'vendors.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id'),
    sa.UniqueConstraint('shop_id', 'id', 'vendor_id'),
    sa.UniqueConstraint('shop_id', 'po_number')
    )
    op.create_table('vendor_credits',
    sa.Column('vendor_id', sa.Integer(), nullable=False),
    sa.Column('delivery_address_id', sa.Integer(), nullable=False),
    sa.Column('delivery_address_snapshot', sa.JSON(), nullable=True),
    sa.Column('shop_snapshot', sa.JSON(), nullable=True),
    sa.Column('credit_note_number', sa.String(length=40), nullable=False),
    sa.Column('order_number', sa.String(length=80), nullable=True),
    sa.Column('credit_date', sa.Date(), nullable=False),
    sa.Column('subject', sa.String(length=250), nullable=True),
    sa.Column('tax_level', sa.Enum('TRANSACTION', 'ITEM', name='credit_tax_level', native_enum=False, create_constraint=True), nullable=False),
    sa.Column('transaction_tax_id', sa.Integer(), nullable=True),
    sa.Column('tcs_tax_id', sa.Integer(), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('custom_fields', sa.JSON(), nullable=False),
    sa.Column('sub_total', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('discount_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('adjustment', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('tax_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('tcs_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('total', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('credits_remaining', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('status', sa.Enum('DRAFT', 'OPEN', 'PARTIALLY_APPLIED', 'APPLIED', 'VOID', name='vendor_credit_status', native_enum=False, create_constraint=True), server_default=sa.text("'DRAFT'"), nullable=False),
    sa.Column('opened_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('credits_remaining >= 0 AND total >= 0 AND credits_remaining <= total', name='ck_vendor_credit_balance'),
    sa.ForeignKeyConstraint(['shop_id', 'delivery_address_id'], ['addresses.shop_id', 'addresses.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'tcs_tax_id'], ['tax_codes.shop_id', 'tax_codes.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'transaction_tax_id'], ['tax_codes.shop_id', 'tax_codes.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'vendor_id'], ['vendors.shop_id', 'vendors.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'credit_note_number'),
    sa.UniqueConstraint('shop_id', 'id'),
    sa.UniqueConstraint('shop_id', 'id', 'vendor_id')
    )
    op.create_table('bills',
    sa.Column('vendor_id', sa.Integer(), nullable=False),
    sa.Column('purchase_order_id', sa.Integer(), nullable=False),
    sa.Column('delivery_address_id', sa.Integer(), nullable=False),
    sa.Column('delivery_address_snapshot', sa.JSON(), nullable=True),
    sa.Column('shop_snapshot', sa.JSON(), nullable=True),
    sa.Column('bill_number', sa.String(length=40), nullable=False),
    sa.Column('order_number', sa.String(length=80), nullable=True),
    sa.Column('bill_date', sa.Date(), nullable=False),
    sa.Column('due_date', sa.Date(), nullable=True),
    sa.Column('payment_terms', sa.Enum('DUE_ON_RECEIPT', 'NET_7', 'NET_15', 'NET_30', 'NET_45', 'NET_60', 'CUSTOM', name='bill_payment_terms', native_enum=False, create_constraint=True), nullable=False),
    sa.Column('subject', sa.String(length=250), nullable=True),
    sa.Column('tax_level', sa.Enum('TRANSACTION', 'ITEM', name='bill_tax_level', native_enum=False, create_constraint=True), nullable=False),
    sa.Column('transaction_tax_id', sa.Integer(), nullable=True),
    sa.Column('tcs_tax_id', sa.Integer(), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('pdf_template_id', sa.String(length=100), nullable=True),
    sa.Column('custom_fields', sa.JSON(), nullable=False),
    sa.Column('sub_total', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('discount_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('discount_scope', sa.Enum('NONE', 'ITEM', 'ORDER', name='bill_discount_scope', native_enum=False, create_constraint=True), nullable=False),
    sa.Column('adjustment', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('tax_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('tcs_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('tds_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('total', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('balance_due', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('status', sa.Enum('DRAFT', 'OPEN', 'PARTIALLY_PAID', 'PAID', 'VOID', name='bill_status', native_enum=False, create_constraint=True), server_default=sa.text("'DRAFT'"), nullable=False),
    sa.Column('opened_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('due_date IS NULL OR due_date >= bill_date', name='ck_bill_dates'),
    sa.CheckConstraint('total >= 0 AND balance_due >= 0 AND balance_due <= total', name='ck_bill_balances'),
    sa.ForeignKeyConstraint(['shop_id', 'delivery_address_id'], ['addresses.shop_id', 'addresses.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'purchase_order_id', 'vendor_id'], ['purchase_orders.shop_id', 'purchase_orders.id', 'purchase_orders.vendor_id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'tcs_tax_id'], ['tax_codes.shop_id', 'tax_codes.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'transaction_tax_id'], ['tax_codes.shop_id', 'tax_codes.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'vendor_id'], ['vendors.shop_id', 'vendors.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id'),
    sa.UniqueConstraint('shop_id', 'id', 'vendor_id'),
    sa.UniqueConstraint('shop_id', 'vendor_id', 'bill_number')
    )
    op.create_table('purchase_order_items',
    sa.Column('purchase_order_id', sa.Integer(), nullable=False),
    sa.Column('item_id', sa.Integer(), nullable=False),
    sa.Column('account_id', sa.Integer(), nullable=False),
    sa.Column('quantity', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.Column('received_qty', sa.Numeric(precision=18, scale=4), server_default=sa.text('0'), nullable=False),
    sa.Column('rate', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.Column('discount_percent', sa.Numeric(precision=7, scale=4), nullable=False),
    sa.Column('tax_code_id', sa.Integer(), nullable=True),
    sa.Column('tds_tax_id', sa.Integer(), nullable=True),
    sa.Column('line_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('tax_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('discount_percent >= 0 AND discount_percent <= 100', name='ck_po_item_discount'),
    sa.CheckConstraint('quantity > 0 AND rate >= 0 AND received_qty >= 0 AND received_qty <= quantity', name='ck_po_item_qty_rate'),
    sa.ForeignKeyConstraint(['shop_id', 'account_id'], ['accounts.shop_id', 'accounts.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'item_id'], ['items.shop_id', 'items.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'purchase_order_id'], ['purchase_orders.shop_id', 'purchase_orders.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'tax_code_id'], ['tax_codes.shop_id', 'tax_codes.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'tds_tax_id'], ['tax_codes.shop_id', 'tax_codes.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id'),
    sa.UniqueConstraint('shop_id', 'purchase_order_id', 'id', 'item_id')
    )
    op.create_table('purchase_receives',
    sa.Column('purchase_order_id', sa.Integer(), nullable=False),
    sa.Column('vendor_id', sa.Integer(), nullable=False),
    sa.Column('receive_number', sa.String(length=40), nullable=False),
    sa.Column('received_date', sa.Date(), nullable=False),
    sa.Column('tracking_number', sa.String(length=100), nullable=True),
    sa.Column('tracking_url', sa.String(length=500), nullable=True),
    sa.Column('internal_notes', sa.Text(), nullable=True),
    sa.Column('status', sa.Enum('DRAFT', 'RECEIVED', 'CANCELLED', name='pr_status', native_enum=False, create_constraint=True), server_default=sa.text("'DRAFT'"), nullable=False),
    sa.Column('received_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['shop_id', 'purchase_order_id', 'vendor_id'], ['purchase_orders.shop_id', 'purchase_orders.id', 'purchase_orders.vendor_id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'vendor_id'], ['vendors.shop_id', 'vendors.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id'),
    sa.UniqueConstraint('shop_id', 'id', 'purchase_order_id'),
    sa.UniqueConstraint('shop_id', 'receive_number')
    )
    op.create_table('vendor_credit_items',
    sa.Column('vendor_credit_id', sa.Integer(), nullable=False),
    sa.Column('item_id', sa.Integer(), nullable=True),
    sa.Column('account_id', sa.Integer(), nullable=False),
    sa.Column('quantity', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.Column('rate', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.Column('tax_code_id', sa.Integer(), nullable=True),
    sa.Column('tds_tax_id', sa.Integer(), nullable=True),
    sa.Column('line_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('tax_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('quantity > 0 AND rate >= 0', name='ck_vendor_credit_item_qty_rate'),
    sa.ForeignKeyConstraint(['shop_id', 'account_id'], ['accounts.shop_id', 'accounts.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'item_id'], ['items.shop_id', 'items.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'tax_code_id'], ['tax_codes.shop_id', 'tax_codes.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'tds_tax_id'], ['tax_codes.shop_id', 'tax_codes.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'vendor_credit_id'], ['vendor_credits.shop_id', 'vendor_credits.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id')
    )
    op.create_table('bill_credit_allocations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('bill_id', sa.Integer(), nullable=False),
    sa.Column('vendor_credit_id', sa.Integer(), nullable=False),
    sa.Column('vendor_id', sa.Integer(), nullable=False),
    sa.Column('amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('reversed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint('amount > 0', name='ck_credit_allocation_positive'),
    sa.ForeignKeyConstraint(['shop_id', 'bill_id', 'vendor_id'], ['bills.shop_id', 'bills.id', 'bills.vendor_id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'vendor_credit_id', 'vendor_id'], ['vendor_credits.shop_id', 'vendor_credits.id', 'vendor_credits.vendor_id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id')
    )
    op.create_table('bill_items',
    sa.Column('bill_id', sa.Integer(), nullable=False),
    sa.Column('item_id', sa.Integer(), nullable=True),
    sa.Column('account_id', sa.Integer(), nullable=False),
    sa.Column('quantity', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.Column('rate', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.Column('discount_percent', sa.Numeric(precision=7, scale=4), nullable=False),
    sa.Column('tax_code_id', sa.Integer(), nullable=True),
    sa.Column('tds_tax_id', sa.Integer(), nullable=True),
    sa.Column('line_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('tax_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('tds_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('discount_percent >= 0 AND discount_percent <= 100', name='ck_bill_item_discount'),
    sa.CheckConstraint('quantity > 0 AND rate >= 0', name='ck_bill_item_qty_rate'),
    sa.ForeignKeyConstraint(['shop_id', 'account_id'], ['accounts.shop_id', 'accounts.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'bill_id'], ['bills.shop_id', 'bills.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'item_id'], ['items.shop_id', 'items.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'tax_code_id'], ['tax_codes.shop_id', 'tax_codes.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'tds_tax_id'], ['tax_codes.shop_id', 'tax_codes.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id')
    )
    op.create_table('payments_made',
    sa.Column('vendor_id', sa.Integer(), nullable=False),
    sa.Column('bill_id', sa.Integer(), nullable=False),
    sa.Column('payment_number', sa.String(length=40), nullable=False),
    sa.Column('payment_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('payment_date', sa.Date(), nullable=False),
    sa.Column('payment_mode', sa.String(length=32), nullable=False),
    sa.Column('paid_through_account_id', sa.Integer(), nullable=False),
    sa.Column('reference_number', sa.String(length=100), nullable=True),
    sa.Column('internal_notes', sa.Text(), nullable=True),
    sa.Column('custom_fields', sa.JSON(), nullable=False),
    sa.Column('status', sa.Enum('DRAFT', 'PAID', 'VOID', name='payment_status', native_enum=False, create_constraint=True), server_default=sa.text("'DRAFT'"), nullable=False),
    sa.Column('paid_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('payment_amount > 0', name='ck_payment_amount_positive'),
    sa.ForeignKeyConstraint(['shop_id', 'bill_id', 'vendor_id'], ['bills.shop_id', 'bills.id', 'bills.vendor_id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'paid_through_account_id'], ['accounts.shop_id', 'accounts.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'vendor_id'], ['vendors.shop_id', 'vendors.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id'),
    sa.UniqueConstraint('shop_id', 'payment_number')
    )
    op.create_table('purchase_receive_items',
    sa.Column('purchase_receive_id', sa.Integer(), nullable=False),
    sa.Column('purchase_order_id', sa.Integer(), nullable=False),
    sa.Column('purchase_order_item_id', sa.Integer(), nullable=False),
    sa.Column('item_id', sa.Integer(), nullable=False),
    sa.Column('ordered_qty', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.Column('already_received_qty', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.Column('in_transit_qty', sa.Numeric(precision=18, scale=4), server_default=sa.text('0'), nullable=False),
    sa.Column('quantity_to_receive', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('ordered_qty >= 0 AND already_received_qty >= 0 AND in_transit_qty >= 0 AND quantity_to_receive >= 0 AND already_received_qty + quantity_to_receive <= ordered_qty', name='ck_pr_item_quantities'),
    sa.ForeignKeyConstraint(['shop_id', 'item_id'], ['items.shop_id', 'items.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'purchase_order_id', 'purchase_order_item_id', 'item_id'], ['purchase_order_items.shop_id', 'purchase_order_items.purchase_order_id', 'purchase_order_items.id', 'purchase_order_items.item_id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'purchase_order_item_id'], ['purchase_order_items.shop_id', 'purchase_order_items.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'purchase_receive_id', 'purchase_order_id'], ['purchase_receives.shop_id', 'purchase_receives.id', 'purchase_receives.purchase_order_id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'purchase_receive_id'], ['purchase_receives.shop_id', 'purchase_receives.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'id'),
    sa.UniqueConstraint('shop_id', 'purchase_receive_id', 'purchase_order_item_id')
    )
    op.create_table('document_attachments',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('shop_id', sa.Integer(), nullable=False),
    sa.Column('purchase_order_id', sa.Integer(), nullable=True),
    sa.Column('purchase_receive_id', sa.Integer(), nullable=True),
    sa.Column('bill_id', sa.Integer(), nullable=True),
    sa.Column('payment_made_id', sa.Integer(), nullable=True),
    sa.Column('vendor_credit_id', sa.Integer(), nullable=True),
    sa.Column('storage_key', sa.String(length=500), nullable=False),
    sa.Column('original_name', sa.String(length=255), nullable=False),
    sa.Column('content_type', sa.String(length=100), nullable=False),
    sa.Column('size_bytes', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.CheckConstraint('(CASE WHEN purchase_order_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN purchase_receive_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN bill_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN payment_made_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN vendor_credit_id IS NOT NULL THEN 1 ELSE 0 END) = 1', name='ck_attachment_one_document'),
    sa.ForeignKeyConstraint(['shop_id', 'bill_id'], ['bills.shop_id', 'bills.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'payment_made_id'], ['payments_made.shop_id', 'payments_made.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'purchase_order_id'], ['purchase_orders.shop_id', 'purchase_orders.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'purchase_receive_id'], ['purchase_receives.shop_id', 'purchase_receives.id'], ),
    sa.ForeignKeyConstraint(['shop_id', 'vendor_credit_id'], ['vendor_credits.shop_id', 'vendor_credits.id'], ),
    sa.ForeignKeyConstraint(['shop_id'], ['shop_details.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('shop_id', 'storage_key')
    )
    op.create_index(
        'uq_accounts_active_code', 'accounts', ['shop_id', sa.text('lower(code)')],
        unique=True, postgresql_where=sa.text('deleted_at IS NULL'),
        sqlite_where=sa.text('deleted_at IS NULL'),
    )
    op.create_index(
        'uq_categories_active_name', 'categories', ['shop_id', sa.text('lower(name)')],
        unique=True, postgresql_where=sa.text('deleted_at IS NULL'),
        sqlite_where=sa.text('deleted_at IS NULL'),
    )
    op.create_index(
        'uq_shipment_preferences_active_name',
        'shipment_preferences',
        ['shop_id', sa.text('lower(name)')],
        unique=True,
        postgresql_where=sa.text('deleted_at IS NULL'),
        sqlite_where=sa.text('deleted_at IS NULL'),
    )
    op.create_index(
        'uq_units_active_name', 'units', ['shop_id', sa.text('lower(name)')],
        unique=True, postgresql_where=sa.text('deleted_at IS NULL'),
        sqlite_where=sa.text('deleted_at IS NULL'),
    )
    op.create_index(
        'uq_units_active_abbreviation',
        'units',
        ['shop_id', sa.text('lower(abbreviation)')],
        unique=True,
        postgresql_where=sa.text('deleted_at IS NULL'),
        sqlite_where=sa.text('deleted_at IS NULL'),
    )
    op.create_index(
        'uq_items_shop_sku_active', 'items', ['shop_id', sa.text('lower(sku)')],
        unique=True,
        postgresql_where=sa.text('sku IS NOT NULL AND deleted_at IS NULL'),
        sqlite_where=sa.text('sku IS NOT NULL AND deleted_at IS NULL'),
    )
    op.create_index(
        'uq_tax_codes_active_code', 'tax_codes', ['shop_id', sa.text('lower(code)')],
        unique=True, postgresql_where=sa.text('deleted_at IS NULL'),
        sqlite_where=sa.text('deleted_at IS NULL'),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_posted_ledger_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'posted ledger rows are immutable';
            END;
            $$ LANGUAGE plpgsql
            """
        )
        for table_name in ("journal_entries", "journal_lines", "inventory_movements"):
            op.execute(
                f"""
                CREATE TRIGGER {table_name}_immutable
                BEFORE UPDATE OR DELETE ON {table_name}
                FOR EACH ROW EXECUTE FUNCTION prevent_posted_ledger_mutation()
                """
            )
    elif op.get_bind().dialect.name == "sqlite":
        for table_name in ("journal_entries", "journal_lines", "inventory_movements"):
            for operation in ("UPDATE", "DELETE"):
                op.execute(
                    f"""
                    CREATE TRIGGER {table_name}_immutable_{operation.lower()}
                    BEFORE {operation} ON {table_name}
                    BEGIN
                        SELECT RAISE(ABORT, 'posted ledger rows are immutable');
                    END
                    """
                )
    # ### end Alembic commands ###


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        for table_name in ("journal_entries", "journal_lines", "inventory_movements"):
            op.execute(f"DROP TRIGGER IF EXISTS {table_name}_immutable ON {table_name}")
        op.execute("DROP FUNCTION IF EXISTS prevent_posted_ledger_mutation()")
        op.drop_constraint(
            'fk_shop_default_address_same_shop', 'shop_details', type_='foreignkey'
        )
    elif op.get_bind().dialect.name == "sqlite":
        for table_name in ("journal_entries", "journal_lines", "inventory_movements"):
            for operation in ("update", "delete"):
                op.execute(
                    f"DROP TRIGGER IF EXISTS {table_name}_immutable_{operation}"
                )
        op.execute("DROP TRIGGER IF EXISTS shop_default_address_same_shop_insert")
        op.execute("DROP TRIGGER IF EXISTS shop_default_address_same_shop_update")
    op.drop_table('document_attachments')
    op.drop_table('purchase_receive_items')
    op.drop_table('payments_made')
    op.drop_table('bill_items')
    op.drop_table('bill_credit_allocations')
    op.drop_table('vendor_credit_items')
    op.drop_table('purchase_receives')
    op.drop_table('purchase_order_items')
    op.drop_table('bills')
    op.drop_table('vendor_credits')
    op.drop_table('purchase_orders')
    op.drop_table('item_media')
    op.drop_table('item_identifiers')
    op.drop_table('inventory_movements')
    op.drop_table('inventory_balances')
    op.drop_table('tax_codes')
    op.drop_table('journal_lines')
    op.drop_table('items')
    op.drop_table('vendors')
    op.drop_table('units')
    op.drop_table('shipment_preferences')
    op.drop_table('manufacturers')
    op.drop_table('journal_entries')
    op.drop_table('document_sequences')
    op.drop_table('categories')
    op.drop_table('brands')
    op.drop_table('accounts')
    op.drop_index('uq_addresses_owner_label_active', table_name='addresses', postgresql_where=sa.text('deleted_at IS NULL'), sqlite_where=sa.text('deleted_at IS NULL'))
    op.drop_table('addresses')
    op.drop_table('shop_details')
    # ### end Alembic commands ###
