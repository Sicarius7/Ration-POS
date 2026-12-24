from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def enum_column(enum_class: type[StrEnum], name: str) -> SAEnum:
    return SAEnum(
        enum_class,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
    )


class AddressOwner(StrEnum):
    SHOP = "SHOP"
    VENDOR = "VENDOR"
    CUSTOMER = "CUSTOMER"


class AccountType(StrEnum):
    ASSET = "ASSET"
    LIABILITY = "LIABILITY"
    EQUITY = "EQUITY"
    INCOME = "INCOME"
    EXPENSE = "EXPENSE"


class ItemType(StrEnum):
    SINGLE_ITEM = "SINGLE_ITEM"
    CONTAINS_VARIANTS = "CONTAINS_VARIANTS"


class TaxLevel(StrEnum):
    TRANSACTION = "TRANSACTION"
    ITEM = "ITEM"


class DiscountScope(StrEnum):
    NONE = "NONE"
    ITEM = "ITEM"
    ORDER = "ORDER"


class PaymentTerms(StrEnum):
    DUE_ON_RECEIPT = "DUE_ON_RECEIPT"
    NET_7 = "NET_7"
    NET_15 = "NET_15"
    NET_30 = "NET_30"
    NET_45 = "NET_45"
    NET_60 = "NET_60"
    CUSTOM = "CUSTOM"


class PurchaseOrderStatus(StrEnum):
    DRAFT = "DRAFT"
    SENT = "SENT"
    PARTIALLY_RECEIVED = "PARTIALLY_RECEIVED"
    RECEIVED = "RECEIVED"
    CANCELLED = "CANCELLED"


class PurchaseReceiveStatus(StrEnum):
    DRAFT = "DRAFT"
    RECEIVED = "RECEIVED"
    CANCELLED = "CANCELLED"


class BillStatus(StrEnum):
    DRAFT = "DRAFT"
    OPEN = "OPEN"
    PARTIALLY_PAID = "PARTIALLY_PAID"
    PAID = "PAID"
    VOID = "VOID"


class PaymentStatus(StrEnum):
    DRAFT = "DRAFT"
    PAID = "PAID"
    VOID = "VOID"


class POSSaleStatus(StrEnum):
    DRAFT = "DRAFT"
    COMPLETED = "COMPLETED"
    VOID = "VOID"


class POSPaymentMethod(StrEnum):
    CASH = "CASH"
    ONLINE = "ONLINE"


class VendorCreditStatus(StrEnum):
    DRAFT = "DRAFT"
    OPEN = "OPEN"
    PARTIALLY_APPLIED = "PARTIALLY_APPLIED"
    APPLIED = "APPLIED"
    VOID = "VOID"


class VendorCreditType(StrEnum):
    CREDIT = "CREDIT"
    ADVANCE = "ADVANCE"


class TaxType(StrEnum):
    GST = "GST"


class JournalKind(StrEnum):
    ORIGINAL = "ORIGINAL"
    REVERSAL = "REVERSAL"


class MovementKind(StrEnum):
    RECEIPT = "RECEIPT"
    REVERSAL = "REVERSAL"
    ADJUSTMENT = "ADJUSTMENT"


class InventoryActionType(StrEnum):
    MANUAL_RECEIPT = "MANUAL_RECEIPT"
    STOCK_ADJUSTMENT = "STOCK_ADJUSTMENT"


class InventoryAdjustmentDirection(StrEnum):
    INCREASE = "INCREASE"
    DECREASE = "DECREASE"


class InventoryAdjustmentReason(StrEnum):
    EXPIRED = "EXPIRED"
    SPOILED = "SPOILED"
    DAMAGED = "DAMAGED"
    STOLEN = "STOLEN"
    PHYSICAL_COUNT = "PHYSICAL_COUNT"
    ENTRY_CORRECTION = "ENTRY_CORRECTION"
    OTHER = "OTHER"


class AuditColumns:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ShopDetails(AuditColumns, Base):
    __tablename__ = "shop_details"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "default_address_id"],
            ["addresses.shop_id", "addresses.id"],
            name="fk_shop_default_address_same_shop",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement="ignore_fk")
    shop_name: Mapped[str] = mapped_column(String(160), nullable=False)
    legal_name: Mapped[str | None] = mapped_column(String(200))
    tax_registration_id: Mapped[str | None] = mapped_column(String(30))
    contact_email: Mapped[str | None] = mapped_column(String(254))
    contact_phone: Mapped[str | None] = mapped_column(String(32))
    default_currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="INR", server_default=text("'INR'")
    )
    default_address_id: Mapped[int | None] = mapped_column(Integer)


class Address(AuditColumns, Base):
    __tablename__ = "addresses"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        Index(
            "uq_addresses_owner_label_active",
            "shop_id",
            "owner_type",
            "owner_id",
            "label",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shop_details.id"), nullable=False)
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    owner_type: Mapped[AddressOwner] = mapped_column(enum_column(AddressOwner, "address_owner"))
    owner_id: Mapped[int] = mapped_column(Integer, nullable=False)
    line1: Mapped[str] = mapped_column(String(200), nullable=False)
    line2: Mapped[str | None] = mapped_column(String(200))
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str] = mapped_column(String(100), nullable=False)
    postal_code: Mapped[str] = mapped_column(String(20), nullable=False)
    country: Mapped[str] = mapped_column(
        String(2), nullable=False, default="IN", server_default=text("'IN'")
    )
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )


class ShopScoped(AuditColumns):
    id: Mapped[int] = mapped_column(primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shop_details.id"), nullable=False)


class AuditLogEntry(Base):
    __tablename__ = "audit_log_entries"
    __table_args__ = (
        ForeignKeyConstraint(["shop_id"], ["shop_details.id"]),
        Index("ix_audit_log_entries_shop_entity", "shop_id", "entity_type", "entity_id"),
        Index("ix_audit_log_entries_shop_parent", "shop_id", "parent_entity_type", "parent_entity_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    shop_id: Mapped[int] = mapped_column(Integer, nullable=False)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    parent_entity_type: Mapped[str | None] = mapped_column(String(40))
    parent_entity_id: Mapped[int | None] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    actor: Mapped[str] = mapped_column(String(80), nullable=False, default="SYSTEM", server_default=text("'SYSTEM'"))
    changes: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Account(ShopScoped, Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "system_key"),
        CheckConstraint("length(trim(name)) > 0", name="ck_accounts_name"),
        Index(
            "uq_accounts_active_code",
            "shop_id",
            text("lower(code)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
    )

    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    account_type: Mapped[AccountType] = mapped_column(enum_column(AccountType, "account_type"))
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    system_key: Mapped[str | None] = mapped_column(String(32))
    description: Mapped[str | None] = mapped_column(Text)


class Vendor(ShopScoped, Base):
    __tablename__ = "vendors"
    __table_args__ = (UniqueConstraint("shop_id", "id"),)

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    tax_registration_id: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(32))
    payment_terms: Mapped[PaymentTerms] = mapped_column(
        enum_column(PaymentTerms, "vendor_payment_terms"),
        nullable=False,
        default=PaymentTerms.DUE_ON_RECEIPT,
    )
    notes: Mapped[str | None] = mapped_column(Text)


class Manufacturer(ShopScoped, Base):
    __tablename__ = "manufacturers"
    __table_args__ = (UniqueConstraint("shop_id", "id"),)
    name: Mapped[str] = mapped_column(String(160), nullable=False)


class Brand(ShopScoped, Base):
    __tablename__ = "brands"
    __table_args__ = (UniqueConstraint("shop_id", "id"),)
    name: Mapped[str] = mapped_column(String(120), nullable=False)


class Category(ShopScoped, Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        ForeignKeyConstraint(["shop_id", "parent_id"], ["categories.shop_id", "categories.id"]),
        Index(
            "uq_categories_active_name",
            "shop_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    parent_id: Mapped[int | None] = mapped_column(Integer)


class Unit(ShopScoped, Base):
    __tablename__ = "units"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        Index(
            "uq_units_active_name",
            "shop_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
        Index(
            "uq_units_active_abbreviation",
            "shop_id",
            text("lower(abbreviation)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    abbreviation: Mapped[str] = mapped_column(String(16), nullable=False)
    unit_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="LEGACY", server_default=text("'LEGACY'")
    )
    is_predefined: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )


class ShipmentPreference(ShopScoped, Base):
    __tablename__ = "shipment_preferences"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        Index(
            "uq_shipment_preferences_active_name",
            "shop_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)


class TaxCode(ShopScoped, Base):
    __tablename__ = "tax_codes"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        Index(
            "uq_tax_codes_active_code",
            "shop_id",
            text("lower(code)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
        CheckConstraint("rate_percent >= 0 AND rate_percent <= 100", name="ck_tax_rate"),
        ForeignKeyConstraint(
            ["shop_id", "account_id"], ["accounts.shop_id", "accounts.id"], name="fk_tax_account"
        ),
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    tax_type: Mapped[TaxType] = mapped_column(enum_column(TaxType, "tax_type"))
    rate_percent: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False)
    account_id: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )


class Item(ShopScoped, Base):
    __tablename__ = "items"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        CheckConstraint("type = 'GOODS'", name="ck_item_type_goods"),
        ForeignKeyConstraint(
            ["shop_id", "category_id"], ["categories.shop_id", "categories.id"]
        ),
        ForeignKeyConstraint(["shop_id", "brand_id"], ["brands.shop_id", "brands.id"]),
        ForeignKeyConstraint(
            ["shop_id", "manufacturer_id"], ["manufacturers.shop_id", "manufacturers.id"]
        ),
        ForeignKeyConstraint(["shop_id", "unit_id"], ["units.shop_id", "units.id"]),
        ForeignKeyConstraint(
            ["shop_id", "purchase_unit_id"], ["units.shop_id", "units.id"]
        ),
        ForeignKeyConstraint(
            ["shop_id", "sales_account_id"], ["accounts.shop_id", "accounts.id"]
        ),
        ForeignKeyConstraint(
            ["shop_id", "purchase_account_id"], ["accounts.shop_id", "accounts.id"]
        ),
        ForeignKeyConstraint(
            ["shop_id", "preferred_vendor_id"], ["vendors.shop_id", "vendors.id"]
        ),
        CheckConstraint("item_type IN ('SINGLE_ITEM', 'CONTAINS_VARIANTS')", name="ck_item_type"),
        CheckConstraint(
            "length_cm IS NULL OR length_cm >= 0", name="ck_item_length_nonnegative"
        ),
        CheckConstraint(
            "width_cm IS NULL OR width_cm >= 0", name="ck_item_width_nonnegative"
        ),
        CheckConstraint(
            "height_cm IS NULL OR height_cm >= 0", name="ck_item_height_nonnegative"
        ),
        CheckConstraint("weight_kg IS NULL OR weight_kg >= 0", name="ck_item_weight_nonnegative"),
        CheckConstraint(
            "purchase_conversion_factor > 0", name="ck_item_purchase_conversion_positive"
        ),
        CheckConstraint("selling_price IS NULL OR selling_price >= 0", name="ck_item_price_nonnegative"),
        CheckConstraint("cost_price IS NULL OR cost_price >= 0", name="ck_item_cost_nonnegative"),
        CheckConstraint("gst_rate_percent >= 0 AND gst_rate_percent <= 100", name="ck_item_gst_rate"),
        Index(
            "uq_items_shop_sku_active",
            "shop_id",
            text("lower(sku)"),
            unique=True,
            postgresql_where=text("sku IS NOT NULL AND deleted_at IS NULL"),
            sqlite_where=text("sku IS NOT NULL AND deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    type: Mapped[str] = mapped_column(
        String(10), nullable=False, default="GOODS", server_default=text("'GOODS'")
    )
    category_id: Mapped[int | None] = mapped_column(Integer)
    brand_id: Mapped[int | None] = mapped_column(Integer)
    manufacturer_id: Mapped[int | None] = mapped_column(Integer)
    length_cm: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    width_cm: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    height_cm: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    item_type: Mapped[ItemType] = mapped_column(
        enum_column(ItemType, "item_type"),
        nullable=False,
        default=ItemType.SINGLE_ITEM,
        server_default=text("'SINGLE_ITEM'"),
    )
    unit_id: Mapped[int] = mapped_column(Integer, nullable=False)
    purchase_unit_id: Mapped[int] = mapped_column(Integer, nullable=False)
    purchase_conversion_factor: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=1, server_default=text("1")
    )
    sku: Mapped[str | None] = mapped_column(String(80))
    gst_rate_percent: Mapped[Decimal] = mapped_column(
        Numeric(7, 2), nullable=False, default=18, server_default=text("18")
    )
    description: Mapped[str | None] = mapped_column(Text)
    sales_info_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    selling_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    sales_account_id: Mapped[int | None] = mapped_column(Integer)
    sales_description: Mapped[str | None] = mapped_column(Text)
    purchase_info_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cost_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    purchase_account_id: Mapped[int | None] = mapped_column(Integer)
    purchase_description: Mapped[str | None] = mapped_column(Text)
    preferred_vendor_id: Mapped[int | None] = mapped_column(Integer)
    is_returnable: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )


class ItemIdentifier(ShopScoped, Base):
    __tablename__ = "item_identifiers"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "identifier"),
        ForeignKeyConstraint(["shop_id", "item_id"], ["items.shop_id", "items.id"]),
    )
    item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    identifier: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), nullable=False, default="BARCODE")


class ItemMedia(ShopScoped, Base):
    __tablename__ = "item_media"
    __table_args__ = (ForeignKeyConstraint(["shop_id", "item_id"], ["items.shop_id", "items.id"]),)
    item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)


class DocumentSequence(Base):
    __tablename__ = "document_sequences"
    __table_args__ = (UniqueConstraint("shop_id", "document_type", "scope_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shop_details.id"), nullable=False)
    document_type: Mapped[str] = mapped_column(String(32), nullable=False)
    scope_key: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    next_value: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class PurchaseOrder(ShopScoped, Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "id", "vendor_id"),
        UniqueConstraint("shop_id", "po_number"),
        ForeignKeyConstraint(["shop_id", "vendor_id"], ["vendors.shop_id", "vendors.id"]),
        ForeignKeyConstraint(
            ["shop_id", "delivery_address_id"], ["addresses.shop_id", "addresses.id"]
        ),
        ForeignKeyConstraint(
            ["shop_id", "shipment_preference_id"],
            ["shipment_preferences.shop_id", "shipment_preferences.id"],
        ),
        ForeignKeyConstraint(
            ["shop_id", "transaction_tax_id"], ["tax_codes.shop_id", "tax_codes.id"]
        ),
        CheckConstraint("delivery_date IS NULL OR delivery_date >= order_date", name="ck_po_dates"),
        CheckConstraint("total >= 0", name="ck_po_total"),
    )
    vendor_id: Mapped[int] = mapped_column(Integer, nullable=False)
    delivery_address_id: Mapped[int] = mapped_column(Integer, nullable=False)
    delivery_address_snapshot: Mapped[dict | None] = mapped_column(JSON)
    shop_snapshot: Mapped[dict | None] = mapped_column(JSON)
    po_number: Mapped[str] = mapped_column(String(40), nullable=False)
    reference_number: Mapped[str | None] = mapped_column(String(100))
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_date: Mapped[date | None] = mapped_column(Date)
    payment_terms: Mapped[PaymentTerms] = mapped_column(
        enum_column(PaymentTerms, "po_payment_terms"),
        nullable=False,
        default=PaymentTerms.DUE_ON_RECEIPT,
    )
    shipment_preference_id: Mapped[int | None] = mapped_column(Integer)
    tax_level: Mapped[TaxLevel] = mapped_column(enum_column(TaxLevel, "po_tax_level"))
    transaction_tax_id: Mapped[int | None] = mapped_column(Integer)
    transaction_gst_percent: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    discount_scope: Mapped[DiscountScope] = mapped_column(
        enum_column(DiscountScope, "po_discount_scope"), nullable=False, default=DiscountScope.NONE
    )
    order_discount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    order_discount_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    adjustment: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    sub_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    notes: Mapped[str | None] = mapped_column(Text)
    terms_and_conditions: Mapped[str | None] = mapped_column(Text)
    pdf_template_id: Mapped[str | None] = mapped_column(String(100))
    custom_fields: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[PurchaseOrderStatus] = mapped_column(
        enum_column(PurchaseOrderStatus, "po_status"),
        nullable=False,
        default=PurchaseOrderStatus.DRAFT,
        server_default=text("'DRAFT'"),
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PurchaseOrderItem(ShopScoped, Base):
    __tablename__ = "purchase_order_items"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "purchase_order_id", "id", "item_id"),
        ForeignKeyConstraint(["shop_id", "purchase_order_id"], ["purchase_orders.shop_id", "purchase_orders.id"]),
        ForeignKeyConstraint(["shop_id", "item_id"], ["items.shop_id", "items.id"]),
        ForeignKeyConstraint(
            ["shop_id", "purchase_unit_id"], ["units.shop_id", "units.id"]
        ),
        ForeignKeyConstraint(["shop_id", "account_id"], ["accounts.shop_id", "accounts.id"]),
        ForeignKeyConstraint(["shop_id", "tax_code_id"], ["tax_codes.shop_id", "tax_codes.id"]),
        CheckConstraint(
            "quantity > 0 AND rate >= 0 AND received_qty >= 0 AND received_qty <= quantity",
            name="ck_po_item_qty_rate",
        ),
        CheckConstraint("discount_percent >= 0 AND discount_percent <= 100", name="ck_po_item_discount"),
    )
    purchase_order_id: Mapped[int] = mapped_column(Integer, nullable=False)
    item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    purchase_unit_id: Mapped[int] = mapped_column(Integer, nullable=False)
    purchase_conversion_factor: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=1, server_default=text("1")
    )
    account_id: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    received_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default=text("0")
    )
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    discount_percent: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False, default=0)
    tax_code_id: Mapped[int | None] = mapped_column(Integer)
    gst_rate_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    line_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)


class PurchaseReceive(ShopScoped, Base):
    __tablename__ = "purchase_receives"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "id", "purchase_order_id"),
        UniqueConstraint("shop_id", "receive_number"),
        ForeignKeyConstraint(
            ["shop_id", "purchase_order_id", "vendor_id"],
            ["purchase_orders.shop_id", "purchase_orders.id", "purchase_orders.vendor_id"],
        ),
        ForeignKeyConstraint(["shop_id", "vendor_id"], ["vendors.shop_id", "vendors.id"]),
    )
    purchase_order_id: Mapped[int] = mapped_column(Integer, nullable=False)
    vendor_id: Mapped[int] = mapped_column(Integer, nullable=False)
    receive_number: Mapped[str] = mapped_column(String(40), nullable=False)
    received_date: Mapped[date] = mapped_column(Date, nullable=False)
    tracking_number: Mapped[str | None] = mapped_column(String(100))
    tracking_url: Mapped[str | None] = mapped_column(String(500))
    internal_notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[PurchaseReceiveStatus] = mapped_column(
        enum_column(PurchaseReceiveStatus, "pr_status"),
        nullable=False,
        default=PurchaseReceiveStatus.DRAFT,
        server_default=text("'DRAFT'"),
    )
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PurchaseReceiveItem(ShopScoped, Base):
    __tablename__ = "purchase_receive_items"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "purchase_receive_id", "purchase_order_item_id"),
        ForeignKeyConstraint(
            ["shop_id", "purchase_receive_id", "purchase_order_id"],
            ["purchase_receives.shop_id", "purchase_receives.id", "purchase_receives.purchase_order_id"],
        ),
        ForeignKeyConstraint(
            ["shop_id", "purchase_order_id", "purchase_order_item_id", "item_id"],
            ["purchase_order_items.shop_id", "purchase_order_items.purchase_order_id",
             "purchase_order_items.id", "purchase_order_items.item_id"],
        ),
        ForeignKeyConstraint(["shop_id", "purchase_receive_id"], ["purchase_receives.shop_id", "purchase_receives.id"]),
        ForeignKeyConstraint(["shop_id", "purchase_order_item_id"], ["purchase_order_items.shop_id", "purchase_order_items.id"]),
        ForeignKeyConstraint(["shop_id", "item_id"], ["items.shop_id", "items.id"]),
        CheckConstraint(
            "ordered_qty >= 0 AND already_received_qty >= 0 AND in_transit_qty >= 0 "
            "AND quantity_to_receive >= 0 AND already_received_qty + quantity_to_receive <= ordered_qty",
            name="ck_pr_item_quantities",
        ),
    )
    purchase_receive_id: Mapped[int] = mapped_column(Integer, nullable=False)
    purchase_order_id: Mapped[int] = mapped_column(Integer, nullable=False)
    purchase_order_item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    ordered_qty: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    already_received_qty: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    in_transit_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default=text("0")
    )
    quantity_to_receive: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)


class InventoryBalance(Base):
    __tablename__ = "inventory_balances"
    __table_args__ = (
        UniqueConstraint("shop_id", "item_id"),
        ForeignKeyConstraint(["shop_id", "item_id"], ["items.shop_id", "items.id"]),
        CheckConstraint("on_hand >= 0", name="ck_inventory_on_hand_nonnegative"),
        CheckConstraint("stock_value >= 0", name="ck_inventory_stock_value_nonnegative"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shop_details.id"), nullable=False)
    item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    on_hand: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default=text("0")
    )
    stock_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default=text("0")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class InventoryMovement(Base):
    __tablename__ = "inventory_movements"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "source_type", "source_id", "source_line_id", "kind"),
        UniqueConstraint("shop_id", "reverses_movement_id"),
        ForeignKeyConstraint(["shop_id", "item_id"], ["items.shop_id", "items.id"]),
        ForeignKeyConstraint(["shop_id", "reverses_movement_id"], ["inventory_movements.shop_id", "inventory_movements.id"]),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shop_details.id"), nullable=False)
    item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[int] = mapped_column(Integer, nullable=False)
    source_line_id: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[MovementKind] = mapped_column(enum_column(MovementKind, "movement_kind"))
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    value_delta: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default=text("0")
    )
    reverses_movement_id: Mapped[int | None] = mapped_column(Integer)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Bill(ShopScoped, Base):
    __tablename__ = "bills"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "id", "vendor_id"),
        UniqueConstraint("shop_id", "vendor_id", "bill_number"),
        ForeignKeyConstraint(["shop_id", "vendor_id"], ["vendors.shop_id", "vendors.id"]),
        ForeignKeyConstraint(
            ["shop_id", "purchase_order_id", "vendor_id"],
            ["purchase_orders.shop_id", "purchase_orders.id", "purchase_orders.vendor_id"],
        ),
        ForeignKeyConstraint(["shop_id", "delivery_address_id"], ["addresses.shop_id", "addresses.id"]),
        ForeignKeyConstraint(["shop_id", "transaction_tax_id"], ["tax_codes.shop_id", "tax_codes.id"]),
        CheckConstraint("due_date IS NULL OR due_date >= bill_date", name="ck_bill_dates"),
        CheckConstraint(
            "total >= 0 AND balance_due >= 0 AND balance_due <= total",
            name="ck_bill_balances",
        ),
    )
    vendor_id: Mapped[int] = mapped_column(Integer, nullable=False)
    purchase_order_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    delivery_address_id: Mapped[int] = mapped_column(Integer, nullable=False)
    delivery_address_snapshot: Mapped[dict | None] = mapped_column(JSON)
    shop_snapshot: Mapped[dict | None] = mapped_column(JSON)
    bill_number: Mapped[str] = mapped_column(String(40), nullable=False)
    order_number: Mapped[str | None] = mapped_column(String(80))
    bill_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date)
    payment_terms: Mapped[PaymentTerms] = mapped_column(
        enum_column(PaymentTerms, "bill_payment_terms"), nullable=False, default=PaymentTerms.DUE_ON_RECEIPT
    )
    subject: Mapped[str | None] = mapped_column(String(250))
    tax_level: Mapped[TaxLevel] = mapped_column(enum_column(TaxLevel, "bill_tax_level"))
    transaction_tax_id: Mapped[int | None] = mapped_column(Integer)
    transaction_gst_percent: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    notes: Mapped[str | None] = mapped_column(Text)
    pdf_template_id: Mapped[str | None] = mapped_column(String(100))
    custom_fields: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    sub_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    discount_scope: Mapped[DiscountScope] = mapped_column(
        enum_column(DiscountScope, "bill_discount_scope"), nullable=False, default=DiscountScope.NONE
    )
    order_discount_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    adjustment: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    balance_due: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    status: Mapped[BillStatus] = mapped_column(
        enum_column(BillStatus, "bill_status"),
        nullable=False,
        default=BillStatus.DRAFT,
        server_default=text("'DRAFT'"),
    )
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BillItem(ShopScoped, Base):
    __tablename__ = "bill_items"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        ForeignKeyConstraint(["shop_id", "bill_id"], ["bills.shop_id", "bills.id"]),
        ForeignKeyConstraint(["shop_id", "item_id"], ["items.shop_id", "items.id"]),
        ForeignKeyConstraint(
            ["shop_id", "purchase_unit_id"], ["units.shop_id", "units.id"]
        ),
        ForeignKeyConstraint(["shop_id", "account_id"], ["accounts.shop_id", "accounts.id"]),
        ForeignKeyConstraint(["shop_id", "tax_code_id"], ["tax_codes.shop_id", "tax_codes.id"]),
        CheckConstraint("quantity > 0 AND rate >= 0", name="ck_bill_item_qty_rate"),
        CheckConstraint("discount_percent >= 0 AND discount_percent <= 100", name="ck_bill_item_discount"),
    )
    bill_id: Mapped[int] = mapped_column(Integer, nullable=False)
    item_id: Mapped[int | None] = mapped_column(Integer)
    purchase_unit_id: Mapped[int | None] = mapped_column(Integer)
    purchase_conversion_factor: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=1, server_default=text("1")
    )
    account_id: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    discount_percent: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False, default=0)
    tax_code_id: Mapped[int | None] = mapped_column(Integer)
    gst_rate_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    line_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)


class BillInventoryReceipt(ShopScoped, Base):
    __tablename__ = "bill_inventory_receipts"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "receipt_number"),
        ForeignKeyConstraint(["shop_id", "bill_id"], ["bills.shop_id", "bills.id"]),
        ForeignKeyConstraint(
            ["shop_id", "journal_entry_id"], ["journal_entries.shop_id", "journal_entries.id"]
        ),
        Index("ix_bill_inventory_receipts_shop_bill", "shop_id", "bill_id"),
    )
    bill_id: Mapped[int] = mapped_column(Integer, nullable=False)
    receipt_number: Mapped[str] = mapped_column(String(40), nullable=False)
    receipt_date: Mapped[date] = mapped_column(Date, nullable=False)
    journal_entry_id: Mapped[int | None] = mapped_column(Integer)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BillInventoryReceiptItem(ShopScoped, Base):
    __tablename__ = "bill_inventory_receipt_items"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "receipt_id", "bill_item_id"),
        ForeignKeyConstraint(
            ["shop_id", "receipt_id"],
            ["bill_inventory_receipts.shop_id", "bill_inventory_receipts.id"],
        ),
        ForeignKeyConstraint(["shop_id", "bill_item_id"], ["bill_items.shop_id", "bill_items.id"]),
        ForeignKeyConstraint(["shop_id", "item_id"], ["items.shop_id", "items.id"]),
        CheckConstraint("quantity_received > 0", name="ck_bill_inventory_received_positive"),
        Index("ix_bill_inventory_receipt_items_shop_bill_item", "shop_id", "bill_item_id"),
    )
    receipt_id: Mapped[int] = mapped_column(Integer, nullable=False)
    bill_item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_received: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default=text("0")
    )
    value_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default=text("0")
    )
class InventoryAction(ShopScoped, Base):
    __tablename__ = "inventory_actions"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "action_number"),
        ForeignKeyConstraint(
            ["shop_id", "offset_account_id"], ["accounts.shop_id", "accounts.id"]
        ),
        ForeignKeyConstraint(
            ["shop_id", "journal_entry_id"], ["journal_entries.shop_id", "journal_entries.id"]
        ),
        CheckConstraint(
            "action_type IN ('MANUAL_RECEIPT', 'STOCK_ADJUSTMENT')",
            name="ck_inventory_action_type",
        ),
        CheckConstraint(
            "(action_type = 'MANUAL_RECEIPT' AND adjustment_direction IS NULL AND reason_code IS NULL) "
            "OR (action_type = 'STOCK_ADJUSTMENT' AND adjustment_direction IS NOT NULL AND reason_code IS NOT NULL)",
            name="ck_inventory_action_adjustment_fields",
        ),
        CheckConstraint(
            "reason_code IS NULL OR reason_code <> 'OTHER' "
            "OR (reason IS NOT NULL AND length(trim(reason)) > 0)",
            name="ck_inventory_action_other_reason_details",
        ),
        Index("ix_inventory_actions_shop_date", "shop_id", "action_date"),
    )
    action_number: Mapped[str] = mapped_column(String(40), nullable=False)
    action_type: Mapped[InventoryActionType] = mapped_column(
        enum_column(InventoryActionType, "inventory_action_type")
    )
    action_date: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(250))
    adjustment_direction: Mapped[InventoryAdjustmentDirection | None] = mapped_column(
        enum_column(InventoryAdjustmentDirection, "inventory_adjustment_direction")
    )
    reason_code: Mapped[InventoryAdjustmentReason | None] = mapped_column(
        enum_column(InventoryAdjustmentReason, "inventory_adjustment_reason")
    )
    offset_account_id: Mapped[int | None] = mapped_column(Integer)
    journal_entry_id: Mapped[int | None] = mapped_column(Integer)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InventoryActionItem(ShopScoped, Base):
    __tablename__ = "inventory_action_items"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "action_id", "item_id"),
        ForeignKeyConstraint(
            ["shop_id", "action_id"], ["inventory_actions.shop_id", "inventory_actions.id"]
        ),
        ForeignKeyConstraint(["shop_id", "item_id"], ["items.shop_id", "items.id"]),
        CheckConstraint("quantity > 0", name="ck_inventory_action_quantity_positive"),
        CheckConstraint("unit_cost >= 0 AND value_amount >= 0", name="ck_inventory_action_costs_nonnegative"),
        Index("ix_inventory_action_items_shop_item", "shop_id", "item_id"),
    )
    action_id: Mapped[int] = mapped_column(Integer, nullable=False)
    item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default=text("0")
    )
    value_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default=text("0")
    )


class VendorCredit(ShopScoped, Base):
    __tablename__ = "vendor_credits"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "id", "vendor_id"),
        UniqueConstraint("shop_id", "credit_note_number"),
        ForeignKeyConstraint(["shop_id", "vendor_id"], ["vendors.shop_id", "vendors.id"]),
        ForeignKeyConstraint(["shop_id", "delivery_address_id"], ["addresses.shop_id", "addresses.id"]),
        ForeignKeyConstraint(["shop_id", "transaction_tax_id"], ["tax_codes.shop_id", "tax_codes.id"]),
        CheckConstraint(
            "credits_remaining >= 0 AND total >= 0 AND credits_remaining <= total",
            name="ck_vendor_credit_balance",
        ),
    )
    vendor_id: Mapped[int] = mapped_column(Integer, nullable=False)
    delivery_address_id: Mapped[int | None] = mapped_column(Integer)
    delivery_address_snapshot: Mapped[dict | None] = mapped_column(JSON)
    shop_snapshot: Mapped[dict | None] = mapped_column(JSON)
    credit_note_number: Mapped[str] = mapped_column(String(40), nullable=False)
    credit_type: Mapped[VendorCreditType] = mapped_column(
        enum_column(VendorCreditType, "vendor_credit_type"), nullable=False,
        default=VendorCreditType.CREDIT, server_default=text("'CREDIT'"),
    )
    order_number: Mapped[str | None] = mapped_column(String(80))
    credit_date: Mapped[date] = mapped_column(Date, nullable=False)
    subject: Mapped[str | None] = mapped_column(String(250))
    tax_level: Mapped[TaxLevel] = mapped_column(enum_column(TaxLevel, "credit_tax_level"))
    transaction_tax_id: Mapped[int | None] = mapped_column(Integer)
    transaction_gst_percent: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    notes: Mapped[str | None] = mapped_column(Text)
    custom_fields: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    sub_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    discount_scope: Mapped[DiscountScope] = mapped_column(
        enum_column(DiscountScope, "credit_discount_scope"), nullable=False,
        default=DiscountScope.NONE, server_default=text("'NONE'"),
    )
    order_discount_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    adjustment: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    credits_remaining: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    status: Mapped[VendorCreditStatus] = mapped_column(
        enum_column(VendorCreditStatus, "vendor_credit_status"),
        nullable=False,
        default=VendorCreditStatus.DRAFT,
        server_default=text("'DRAFT'"),
    )
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VendorCreditItem(ShopScoped, Base):
    __tablename__ = "vendor_credit_items"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        ForeignKeyConstraint(["shop_id", "vendor_credit_id"], ["vendor_credits.shop_id", "vendor_credits.id"]),
        ForeignKeyConstraint(["shop_id", "item_id"], ["items.shop_id", "items.id"]),
        ForeignKeyConstraint(
            ["shop_id", "purchase_unit_id"], ["units.shop_id", "units.id"]
        ),
        ForeignKeyConstraint(["shop_id", "account_id"], ["accounts.shop_id", "accounts.id"]),
        ForeignKeyConstraint(["shop_id", "tax_code_id"], ["tax_codes.shop_id", "tax_codes.id"]),
        CheckConstraint("quantity > 0 AND rate >= 0", name="ck_vendor_credit_item_qty_rate"),
        CheckConstraint("discount_percent >= 0 AND discount_percent <= 100", name="ck_vendor_credit_item_discount"),
    )
    vendor_credit_id: Mapped[int] = mapped_column(Integer, nullable=False)
    item_id: Mapped[int | None] = mapped_column(Integer)
    purchase_unit_id: Mapped[int | None] = mapped_column(Integer)
    purchase_conversion_factor: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=1, server_default=text("1")
    )
    account_id: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    discount_percent: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False, default=0, server_default=text("0"))
    tax_code_id: Mapped[int | None] = mapped_column(Integer)
    gst_rate_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    line_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)


class PaymentMade(ShopScoped, Base):
    __tablename__ = "payments_made"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "payment_number"),
        ForeignKeyConstraint(["shop_id", "vendor_id"], ["vendors.shop_id", "vendors.id"]),
        ForeignKeyConstraint(
            ["shop_id", "bill_id", "vendor_id"],
            ["bills.shop_id", "bills.id", "bills.vendor_id"],
        ),
        ForeignKeyConstraint(["shop_id", "paid_through_account_id"], ["accounts.shop_id", "accounts.id"]),
        CheckConstraint("payment_amount > 0", name="ck_payment_amount_positive"),
    )
    vendor_id: Mapped[int] = mapped_column(Integer, nullable=False)
    bill_id: Mapped[int] = mapped_column(Integer, nullable=False)
    payment_number: Mapped[str] = mapped_column(String(40), nullable=False)
    payment_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    payment_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    paid_through_account_id: Mapped[int] = mapped_column(Integer, nullable=False)
    reference_number: Mapped[str | None] = mapped_column(String(100))
    internal_notes: Mapped[str | None] = mapped_column(Text)
    custom_fields: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[PaymentStatus] = mapped_column(
        enum_column(PaymentStatus, "payment_status"),
        nullable=False,
        default=PaymentStatus.DRAFT,
        server_default=text("'DRAFT'"),
    )
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class POSSale(ShopScoped, Base):
    __tablename__ = "pos_sales"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "sale_number"),
        ForeignKeyConstraint(
            ["shop_id", "journal_entry_id"], ["journal_entries.shop_id", "journal_entries.id"]
        ),
        CheckConstraint(
            "sub_total >= 0 AND tax_amount >= 0 AND total >= 0 "
            "AND balance_due >= 0 AND balance_due <= total",
            name="ck_pos_sale_amounts",
        ),
        Index("ix_pos_sales_shop_status", "shop_id", "status"),
    )

    sale_number: Mapped[str] = mapped_column(String(40), nullable=False)
    sale_date: Mapped[date] = mapped_column(Date, nullable=False)
    customer_name: Mapped[str | None] = mapped_column(String(160))
    customer_phone: Mapped[str | None] = mapped_column(String(32))
    sub_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    balance_due: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    status: Mapped[POSSaleStatus] = mapped_column(
        enum_column(POSSaleStatus, "pos_sale_status"),
        nullable=False,
        default=POSSaleStatus.DRAFT,
        server_default=text("'DRAFT'"),
    )
    journal_entry_id: Mapped[int | None] = mapped_column(Integer)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class POSSaleItem(ShopScoped, Base):
    __tablename__ = "pos_sale_items"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "sale_id", "item_id"),
        ForeignKeyConstraint(["shop_id", "sale_id"], ["pos_sales.shop_id", "pos_sales.id"]),
        ForeignKeyConstraint(["shop_id", "item_id"], ["items.shop_id", "items.id"]),
        ForeignKeyConstraint(["shop_id", "sales_account_id"], ["accounts.shop_id", "accounts.id"]),
        CheckConstraint("quantity > 0 AND rate >= 0", name="ck_pos_sale_item_quantity_rate"),
        CheckConstraint(
            "gst_rate_percent >= 0 AND gst_rate_percent <= 100",
            name="ck_pos_sale_item_gst_rate",
        ),
    )

    sale_id: Mapped[int] = mapped_column(Integer, nullable=False)
    item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    sales_account_id: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    gst_rate_percent: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False)
    line_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)


class POSPayment(ShopScoped, Base):
    __tablename__ = "pos_payments"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        ForeignKeyConstraint(["shop_id", "sale_id"], ["pos_sales.shop_id", "pos_sales.id"]),
        ForeignKeyConstraint(["shop_id", "account_id"], ["accounts.shop_id", "accounts.id"]),
        CheckConstraint("amount > 0", name="ck_pos_payment_amount_positive"),
    )

    sale_id: Mapped[int] = mapped_column(Integer, nullable=False)
    method: Mapped[POSPaymentMethod] = mapped_column(
        enum_column(POSPaymentMethod, "pos_payment_method"), nullable=False
    )
    account_id: Mapped[int] = mapped_column(Integer, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reference_number: Mapped[str | None] = mapped_column(String(100))


class POSReturn(ShopScoped, Base):
    __tablename__ = "pos_returns"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "return_number"),
        ForeignKeyConstraint(["shop_id", "sale_id"], ["pos_sales.shop_id", "pos_sales.id"]),
        ForeignKeyConstraint(
            ["shop_id", "journal_entry_id"], ["journal_entries.shop_id", "journal_entries.id"]
        ),
        CheckConstraint(
            "total > 0 AND refund_amount >= 0 AND balance_adjusted >= 0 "
            "AND refund_amount + balance_adjusted = total",
            name="ck_pos_return_amounts",
        ),
    )

    sale_id: Mapped[int | None] = mapped_column(Integer)
    return_number: Mapped[str] = mapped_column(String(40), nullable=False)
    return_date: Mapped[date] = mapped_column(Date, nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    refund_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    balance_adjusted: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    journal_entry_id: Mapped[int | None] = mapped_column(Integer)


class POSReturnItem(ShopScoped, Base):
    __tablename__ = "pos_return_items"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        ForeignKeyConstraint(["shop_id", "return_id"], ["pos_returns.shop_id", "pos_returns.id"]),
        ForeignKeyConstraint(["shop_id", "sale_item_id"], ["pos_sale_items.shop_id", "pos_sale_items.id"]),
        ForeignKeyConstraint(["shop_id", "item_id"], ["items.shop_id", "items.id"]),
        ForeignKeyConstraint(["shop_id", "sales_account_id"], ["accounts.shop_id", "accounts.id"]),
        CheckConstraint("quantity > 0", name="ck_pos_return_item_quantity_positive"),
        CheckConstraint("line_amount >= 0 AND tax_amount >= 0", name="ck_pos_return_item_amounts"),
    )

    return_id: Mapped[int] = mapped_column(Integer, nullable=False)
    sale_item_id: Mapped[int | None] = mapped_column(Integer)
    item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    sales_account_id: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    reason: Mapped[str] = mapped_column(String(250), nullable=False)
    restock: Mapped[bool] = mapped_column(Boolean, nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    gst_rate_percent: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False)
    line_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)


class BillCreditAllocation(Base):
    __tablename__ = "bill_credit_allocations"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        ForeignKeyConstraint(
            ["shop_id", "bill_id", "vendor_id"],
            ["bills.shop_id", "bills.id", "bills.vendor_id"],
        ),
        ForeignKeyConstraint(
            ["shop_id", "vendor_credit_id", "vendor_id"],
            ["vendor_credits.shop_id", "vendor_credits.id", "vendor_credits.vendor_id"],
        ),
        CheckConstraint("amount > 0", name="ck_credit_allocation_positive"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shop_details.id"), nullable=False)
    bill_id: Mapped[int] = mapped_column(Integer, nullable=False)
    vendor_credit_id: Mapped[int] = mapped_column(Integer, nullable=False)
    vendor_id: Mapped[int] = mapped_column(Integer, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class VendorAdvance(ShopScoped, Base):
    __tablename__ = "vendor_advances"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "id", "vendor_id"),
        UniqueConstraint("shop_id", "advance_number"),
        UniqueConstraint("shop_id", "credit_id"),
        ForeignKeyConstraint(["shop_id", "vendor_id"], ["vendors.shop_id", "vendors.id"]),
        ForeignKeyConstraint(["shop_id", "credit_id", "vendor_id"], ["vendor_credits.shop_id", "vendor_credits.id", "vendor_credits.vendor_id"]),
        ForeignKeyConstraint(["shop_id", "paid_through_account_id"], ["accounts.shop_id", "accounts.id"]),
        CheckConstraint("amount > 0", name="ck_vendor_advance_amount"),
    )
    vendor_id: Mapped[int] = mapped_column(Integer, nullable=False)
    credit_id: Mapped[int] = mapped_column(Integer, nullable=False)
    advance_number: Mapped[str] = mapped_column(String(40), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    payment_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    paid_through_account_id: Mapped[int] = mapped_column(Integer, nullable=False)
    reference_number: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(Text)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BillAdvanceAllocation(Base):
    __tablename__ = "bill_advance_allocations"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        ForeignKeyConstraint(["shop_id", "bill_id", "vendor_id"], ["bills.shop_id", "bills.id", "bills.vendor_id"]),
        ForeignKeyConstraint(["shop_id", "advance_id", "vendor_id"], ["vendor_advances.shop_id", "vendor_advances.id", "vendor_advances.vendor_id"]),
        CheckConstraint("amount > 0", name="ck_advance_allocation_positive"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shop_details.id"), nullable=False)
    bill_id: Mapped[int] = mapped_column(Integer, nullable=False)
    advance_id: Mapped[int] = mapped_column(Integer, nullable=False)
    vendor_id: Mapped[int] = mapped_column(Integer, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class VendorAdvanceRefund(Base):
    __tablename__ = "vendor_advance_refunds"
    __table_args__ = (
        ForeignKeyConstraint(["shop_id", "advance_id"], ["vendor_advances.shop_id", "vendor_advances.id"]),
        ForeignKeyConstraint(["shop_id", "received_account_id"], ["accounts.shop_id", "accounts.id"]),
        CheckConstraint("amount > 0", name="ck_advance_refund_positive"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shop_details.id"), nullable=False)
    advance_id: Mapped[int] = mapped_column(Integer, nullable=False)
    received_account_id: Mapped[int] = mapped_column(Integer, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    refund_date: Mapped[date] = mapped_column(Date, nullable=False)
    reference_number: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class JournalEntry(Base):
    __tablename__ = "journal_entries"
    __table_args__ = (
        UniqueConstraint("shop_id", "id"),
        UniqueConstraint("shop_id", "source_type", "source_id", "kind"),
        UniqueConstraint("shop_id", "reverses_entry_id"),
        ForeignKeyConstraint(["shop_id", "reverses_entry_id"], ["journal_entries.shop_id", "journal_entries.id"]),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shop_details.id"), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[JournalKind] = mapped_column(enum_column(JournalKind, "journal_kind"), nullable=False)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    memo: Mapped[str | None] = mapped_column(String(255))
    reverses_entry_id: Mapped[int | None] = mapped_column(Integer)
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class JournalLine(Base):
    __tablename__ = "journal_lines"
    __table_args__ = (
        ForeignKeyConstraint(["shop_id", "journal_entry_id"], ["journal_entries.shop_id", "journal_entries.id"]),
        ForeignKeyConstraint(["shop_id", "account_id"], ["accounts.shop_id", "accounts.id"]),
        CheckConstraint(
            "(debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0)",
            name="ck_journal_line_one_side",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shop_details.id"), nullable=False)
    journal_entry_id: Mapped[int | None] = mapped_column(Integer)
    account_id: Mapped[int] = mapped_column(Integer, nullable=False)
    debit: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    credit: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    memo: Mapped[str | None] = mapped_column(String(255))


class DocumentAttachment(Base):
    __tablename__ = "document_attachments"
    __table_args__ = (
        UniqueConstraint("shop_id", "storage_key"),
        ForeignKeyConstraint(["shop_id", "purchase_order_id"], ["purchase_orders.shop_id", "purchase_orders.id"]),
        ForeignKeyConstraint(["shop_id", "purchase_receive_id"], ["purchase_receives.shop_id", "purchase_receives.id"]),
        ForeignKeyConstraint(["shop_id", "bill_id"], ["bills.shop_id", "bills.id"]),
        ForeignKeyConstraint(["shop_id", "payment_made_id"], ["payments_made.shop_id", "payments_made.id"]),
        ForeignKeyConstraint(["shop_id", "vendor_credit_id"], ["vendor_credits.shop_id", "vendor_credits.id"]),
        CheckConstraint(
            "(CASE WHEN purchase_order_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN purchase_receive_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN bill_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN payment_made_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN vendor_credit_id IS NOT NULL THEN 1 ELSE 0 END) = 1",
            name="ck_attachment_one_document",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shop_details.id"), nullable=False)
    purchase_order_id: Mapped[int | None] = mapped_column(Integer)
    purchase_receive_id: Mapped[int | None] = mapped_column(Integer)
    bill_id: Mapped[int | None] = mapped_column(Integer)
    payment_made_id: Mapped[int | None] = mapped_column(Integer)
    vendor_credit_id: Mapped[int | None] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
