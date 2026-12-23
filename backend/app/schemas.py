from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import (
    AccountType,
    AddressOwner,
    DiscountScope,
    InventoryActionType,
    ItemType,
    POSPaymentMethod,
    PaymentTerms,
    TaxLevel,
)

PositiveQuantity = Field(gt=0, max_digits=18, decimal_places=2)
NonNegativeMoney = Field(ge=0, max_digits=18, decimal_places=2)
Percent = Field(ge=0, le=100, max_digits=7, decimal_places=2)
Rate = Field(ge=0, max_digits=18, decimal_places=2)


class APIModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")


class ShopCreate(APIModel):
    shop_name: str = Field(min_length=1, max_length=160)
    legal_name: str | None = Field(default=None, max_length=200)
    tax_registration_id: str | None = Field(default=None, max_length=30)
    contact_email: str | None = Field(default=None, max_length=254)
    contact_phone: str | None = Field(default=None, max_length=32)
    default_currency: str = Field(default="INR", min_length=3, max_length=3)


class ShopUpdate(APIModel):
    shop_name: str | None = Field(default=None, min_length=1, max_length=160)
    legal_name: str | None = Field(default=None, max_length=200)
    tax_registration_id: str | None = Field(default=None, max_length=30)
    contact_email: str | None = Field(default=None, max_length=254)
    contact_phone: str | None = Field(default=None, max_length=32)
    default_currency: str | None = Field(default=None, min_length=3, max_length=3)
    default_address_id: int | None = None


class AddressInput(APIModel):
    label: str = Field(min_length=1, max_length=100)
    owner_type: AddressOwner
    owner_id: int
    line1: str = Field(min_length=1, max_length=200)
    line2: str | None = Field(default=None, max_length=200)
    city: str = Field(min_length=1, max_length=100)
    state: str = Field(min_length=1, max_length=100)
    postal_code: str = Field(min_length=1, max_length=20)
    country: str = Field(default="IN", min_length=2, max_length=2)
    is_default: bool = False


class AccountInput(APIModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=120)
    account_type: AccountType
    description: str | None = None


class VendorInput(APIModel):
    name: str = Field(min_length=1, max_length=160)
    tax_registration_id: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=32)
    payment_terms: PaymentTerms = PaymentTerms.DUE_ON_RECEIPT
    notes: str | None = None


class NameInput(APIModel):
    name: str = Field(min_length=1, max_length=160)


class UnitInput(APIModel):
    name: str = Field(min_length=1, max_length=80)
    abbreviation: str = Field(min_length=1, max_length=16)


class TaxCodeInput(APIModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=120)
    tax_type: Literal["GST"] = "GST"
    rate_percent: Decimal = Percent
    account_id: int | None = None
    is_active: bool = True


class InlineBrand(APIModel):
    name: str = Field(min_length=1, max_length=120)


class InlineManufacturer(APIModel):
    name: str = Field(min_length=1, max_length=160)


class InlineUnit(APIModel):
    name: str = Field(min_length=1, max_length=80)
    abbreviation: str = Field(min_length=1, max_length=16)


class ItemInput(APIModel):
    name: str = Field(min_length=1, max_length=200)
    category_id: int | None = None
    brand_id: int | None = None
    brand_new: InlineBrand | None = None
    manufacturer_id: int | None = None
    manufacturer_new: InlineManufacturer | None = None
    length_cm: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    width_cm: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    height_cm: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    weight_kg: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    item_type: ItemType = ItemType.SINGLE_ITEM
    unit_id: int | None = None
    unit_new: InlineUnit | None = None
    sku: str | None = Field(default=None, max_length=80)
    gst_rate_percent: Decimal = Field(default=Decimal("18"), ge=0, le=100, max_digits=7, decimal_places=2)
    identifiers: list[str] = Field(default_factory=list, max_length=100)
    description: str | None = None
    sales_info_enabled: bool = False
    selling_price: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    sales_account_id: int | None = None
    sales_description: str | None = None
    purchase_info_enabled: bool = False
    cost_price: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    purchase_account_id: int | None = None
    purchase_description: str | None = None
    preferred_vendor_id: int | None = None
    is_returnable: bool = True

    @model_validator(mode="after")
    def validate_item(self) -> ItemInput:
        if (self.unit_id is None) == (self.unit_new is None):
            raise ValueError("Provide exactly one of unit_id or unit_new")
        if self.brand_id is not None and self.brand_new is not None:
            raise ValueError("Provide either brand_id or brand_new, not both")
        if self.manufacturer_id is not None and self.manufacturer_new is not None:
            raise ValueError("Provide either manufacturer_id or manufacturer_new, not both")
        if self.sales_info_enabled and (
            self.selling_price is None or self.sales_account_id is None
        ):
            raise ValueError("Enabled sales information requires selling_price and sales_account_id")
        if self.purchase_info_enabled and (
            self.cost_price is None or self.purchase_account_id is None
        ):
            raise ValueError("Enabled purchase information requires cost_price and purchase_account_id")
        return self


class PurchaseOrderLineInput(APIModel):
    item_id: int
    account_id: int
    quantity: Decimal = PositiveQuantity
    rate: Decimal = Rate
    discount_percent: Decimal = Field(default=Decimal(0), ge=0, le=100, max_digits=7, decimal_places=2)
    tax_code_id: int | None = None
    gst_rate_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)


class PurchaseOrderInput(APIModel):
    vendor_id: int
    delivery_address_id: int
    reference_number: str | None = Field(default=None, max_length=100)
    order_date: date
    delivery_date: date | None = None
    payment_terms: PaymentTerms = PaymentTerms.DUE_ON_RECEIPT
    shipment_preference_id: int | None = None
    shipment_preference_new: NameInput | None = None
    tax_level: TaxLevel
    transaction_tax_id: int | None = None
    transaction_gst_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    discount_scope: DiscountScope = DiscountScope.NONE
    order_discount: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=18, decimal_places=2)
    order_discount_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    adjustment: Decimal = Field(default=Decimal("0.00"), max_digits=18, decimal_places=2)
    notes: str | None = None
    terms_and_conditions: str | None = None
    pdf_template_id: str | None = Field(default=None, max_length=100)
    custom_fields: dict[str, Any] = Field(default_factory=dict)
    lines: list[PurchaseOrderLineInput] = Field(min_length=1)
    client_total: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)

    @model_validator(mode="after")
    def validate_po(self) -> PurchaseOrderInput:
        if self.delivery_date is not None and self.delivery_date < self.order_date:
            raise ValueError("delivery_date must not precede order_date")
        if self.shipment_preference_id is not None and self.shipment_preference_new is not None:
            raise ValueError("Provide either shipment_preference_id or shipment_preference_new")
        if self.discount_scope != DiscountScope.ITEM and any(
            line.discount_percent != 0 for line in self.lines
        ):
            raise ValueError("Line discounts are allowed only for ITEM discount scope")
        if self.discount_scope != DiscountScope.ORDER and self.order_discount_percent not in (None, Decimal(0)):
            raise ValueError("Order discount percentage requires ORDER discount scope")
        if self.tax_level != TaxLevel.TRANSACTION and self.transaction_gst_percent is not None:
            raise ValueError("Transaction GST percentage requires TRANSACTION tax level")
        return self


class BulkPurchaseOrderItemsInput(APIModel):
    lines: list[PurchaseOrderLineInput] = Field(min_length=1)
    client_total: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)


class PurchaseReceiveLineInput(APIModel):
    purchase_order_item_id: int
    quantity_to_receive: Decimal = Field(ge=0, max_digits=18, decimal_places=2)


class PurchaseReceiveInput(APIModel):
    purchase_order_id: int
    received_date: date
    tracking_number: str | None = Field(default=None, max_length=100)
    tracking_url: str | None = Field(default=None, max_length=500)
    internal_notes: str | None = None
    lines: list[PurchaseReceiveLineInput] = Field(min_length=1)


class BillLineInput(APIModel):
    item_id: int | None = None
    account_id: int
    quantity: Decimal = PositiveQuantity
    rate: Decimal = Rate
    discount_percent: Decimal = Field(default=Decimal(0), ge=0, le=100, max_digits=7, decimal_places=2)
    tax_code_id: int | None = None
    gst_rate_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)


class BillInput(APIModel):
    vendor_id: int
    purchase_order_id: int | None = None
    delivery_address_id: int
    order_number: str | None = Field(default=None, max_length=80)
    bill_date: date
    due_date: date | None = None
    payment_terms: PaymentTerms = PaymentTerms.DUE_ON_RECEIPT
    subject: str | None = Field(default=None, max_length=250)
    tax_level: TaxLevel
    transaction_tax_id: int | None = None
    transaction_gst_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    discount_scope: DiscountScope = DiscountScope.NONE
    order_discount: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=18, decimal_places=2)
    order_discount_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    adjustment: Decimal = Field(default=Decimal("0.00"), max_digits=18, decimal_places=2)
    notes: str | None = None
    pdf_template_id: str | None = Field(default=None, max_length=100)
    custom_fields: dict[str, Any] = Field(default_factory=dict)
    lines: list[BillLineInput] = Field(min_length=1)
    client_total: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)

    @model_validator(mode="after")
    def validate_bill(self) -> BillInput:
        if self.due_date is not None and self.due_date < self.bill_date:
            raise ValueError("due_date must not precede bill_date")
        if self.discount_scope != DiscountScope.ITEM and any(
            line.discount_percent != 0 for line in self.lines
        ):
            raise ValueError("Line discounts are allowed only for ITEM discount scope")
        if self.discount_scope != DiscountScope.ORDER and self.order_discount_percent not in (None, Decimal(0)):
            raise ValueError("Order discount percentage requires ORDER discount scope")
        if self.tax_level != TaxLevel.TRANSACTION and self.transaction_gst_percent is not None:
            raise ValueError("Transaction GST percentage requires TRANSACTION tax level")
        return self


class VendorCreditLineInput(APIModel):
    item_id: int | None = None
    account_id: int
    quantity: Decimal = PositiveQuantity
    rate: Decimal = Rate
    discount_percent: Decimal = Field(default=Decimal(0), ge=0, le=100, max_digits=7, decimal_places=2)
    tax_code_id: int | None = None
    gst_rate_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)


class VendorCreditInput(APIModel):
    credit_type: Literal["CREDIT"] = "CREDIT"
    vendor_id: int
    delivery_address_id: int
    order_number: str | None = Field(default=None, max_length=80)
    credit_date: date
    subject: str | None = Field(default=None, max_length=250)
    tax_level: TaxLevel
    transaction_tax_id: int | None = None
    transaction_gst_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    discount_scope: DiscountScope | None = None
    discount_amount: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=18, decimal_places=2)
    order_discount_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    adjustment: Decimal = Field(default=Decimal("0.00"), max_digits=18, decimal_places=2)
    notes: str | None = None
    custom_fields: dict[str, Any] = Field(default_factory=dict)
    lines: list[VendorCreditLineInput] = Field(min_length=1)
    client_total: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)

    @model_validator(mode="after")
    def validate_credit(self) -> VendorCreditInput:
        scope = self.discount_scope or (DiscountScope.ORDER if self.discount_amount else DiscountScope.NONE)
        if scope != DiscountScope.ITEM and any(line.discount_percent != 0 for line in self.lines):
            raise ValueError("Line discounts are allowed only for ITEM discount scope")
        if scope != DiscountScope.ORDER and (self.discount_amount != 0 or self.order_discount_percent not in (None, Decimal(0))):
            raise ValueError("Credit discount requires ORDER discount scope")
        if self.discount_amount and self.order_discount_percent is not None:
            raise ValueError("Provide either discount_amount or order_discount_percent")
        if self.tax_level != TaxLevel.TRANSACTION and self.transaction_gst_percent is not None:
            raise ValueError("Transaction GST percentage requires TRANSACTION tax level")
        return self


class InventoryOpeningLineInput(APIModel):
    item_id: int
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    quarantined_quantity: Decimal = Field(default=Decimal(0), ge=0, max_digits=18, decimal_places=4)
    unit_cost: Decimal = Field(ge=0, max_digits=18, decimal_places=4)

    @model_validator(mode="after")
    def validate_quarantine(self) -> InventoryOpeningLineInput:
        if self.quarantined_quantity > self.quantity:
            raise ValueError("quarantined_quantity cannot exceed quantity")
        return self


class InventoryOpeningInput(APIModel):
    lines: list[InventoryOpeningLineInput] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_items(self) -> InventoryOpeningInput:
        item_ids = [line.item_id for line in self.lines]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError("An item may appear only once in opening stock")
        return self


class BillInventoryReceiptLineInput(APIModel):
    bill_item_id: int
    quantity_received: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    quarantined_quantity: Decimal = Field(default=Decimal(0), ge=0, max_digits=18, decimal_places=4)

    @model_validator(mode="after")
    def validate_quarantine(self) -> BillInventoryReceiptLineInput:
        if self.quarantined_quantity > self.quantity_received:
            raise ValueError("quarantined_quantity cannot exceed quantity_received")
        return self


class BillInventoryReceiptInput(APIModel):
    receipt_date: date
    lines: list[BillInventoryReceiptLineInput] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_bill_items(self) -> BillInventoryReceiptInput:
        bill_item_ids = [line.bill_item_id for line in self.lines]
        if len(bill_item_ids) != len(set(bill_item_ids)):
            raise ValueError("A bill item may appear only once in a receipt")
        return self


class InventoryActionLineInput(APIModel):
    item_id: int
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    quarantined_quantity: Decimal = Field(default=Decimal(0), ge=0, max_digits=18, decimal_places=4)
    from_quarantine: bool = False
    unit_cost: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=4)

    @model_validator(mode="after")
    def validate_quarantine(self) -> InventoryActionLineInput:
        if self.quarantined_quantity > self.quantity:
            raise ValueError("quarantined_quantity cannot exceed quantity")
        return self


class InventoryActionInput(APIModel):
    action_type: InventoryActionType
    action_date: date
    reason: str | None = Field(default=None, max_length=250)
    vendor_id: int | None = None
    bill_id: int | None = None
    lines: list[InventoryActionLineInput] = Field(min_length=1)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str | None) -> str | None:
        reason = value.strip() if value else None
        return reason or None

    @model_validator(mode="after")
    def validate_action_fields(self) -> InventoryActionInput:
        item_ids = [line.item_id for line in self.lines]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError("An item may appear only once in a stock action")
        if self.action_type == InventoryActionType.MANUAL_RECEIPT:
            if any(line.unit_cost is None for line in self.lines):
                raise ValueError("Manual stock additions require a unit cost for each item")
        if self.action_type == InventoryActionType.SUPPLIER_RETURN and self.vendor_id is None:
            raise ValueError("Supplier returns require a vendor")
        if self.action_type != InventoryActionType.SUPPLIER_RETURN and self.vendor_id is not None:
            raise ValueError("A vendor is only used for supplier returns")
        if self.action_type != InventoryActionType.SUPPLIER_RETURN and self.bill_id is not None:
            raise ValueError("A bill can only be linked to a supplier return")
        if self.action_type == InventoryActionType.QUARANTINE and any(
            line.from_quarantine for line in self.lines
        ):
            raise ValueError("Quarantine actions must move available stock into quarantine")
        if self.action_type == InventoryActionType.RELEASE and any(
            not line.from_quarantine for line in self.lines
        ):
            raise ValueError("Release actions must move quarantined stock into available stock")
        if self.action_type != InventoryActionType.MANUAL_RECEIPT and any(
            line.quarantined_quantity for line in self.lines
        ):
            raise ValueError("Quarantined quantity is only used for manual stock additions")
        if self.action_type != InventoryActionType.MANUAL_RECEIPT and any(
            line.unit_cost is not None for line in self.lines
        ):
            raise ValueError("Unit cost is only used for manual stock additions")
        if self.action_type not in (
            InventoryActionType.SUPPLIER_RETURN,
            InventoryActionType.RELEASE,
            InventoryActionType.WRITE_OFF,
        ) and any(line.from_quarantine for line in self.lines):
            raise ValueError("from_quarantine is only used for returns and write-offs")
        return self


class POSSaleLineInput(APIModel):
    item_id: int
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)


class POSSaleInput(APIModel):
    sale_date: date
    customer_name: str | None = Field(default=None, max_length=160)
    customer_phone: str | None = Field(default=None, max_length=32)
    lines: list[POSSaleLineInput] = Field(min_length=1)

    @field_validator("customer_name", "customer_phone")
    @classmethod
    def normalize_customer_details(cls, value: str | None) -> str | None:
        cleaned = value.strip() if value else None
        return cleaned or None

    @model_validator(mode="after")
    def validate_unique_items(self) -> POSSaleInput:
        item_ids = [line.item_id for line in self.lines]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError("An item may appear only once in a sale")
        return self


class POSPaymentInput(APIModel):
    method: POSPaymentMethod
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    reference_number: str | None = Field(default=None, max_length=100)

    @field_validator("reference_number")
    @classmethod
    def normalize_reference(cls, value: str | None) -> str | None:
        cleaned = value.strip() if value else None
        return cleaned or None


class POSSaleCompleteInput(APIModel):
    payments: list[POSPaymentInput] = Field(default_factory=list, max_length=2)

    @model_validator(mode="after")
    def validate_payment_methods(self) -> POSSaleCompleteInput:
        methods = [payment.method for payment in self.payments]
        if len(methods) != len(set(methods)):
            raise ValueError("Provide one payment amount per payment method")
        return self


class POSReturnLineInput(APIModel):
    sale_item_id: int
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    reason: str = Field(min_length=1, max_length=250)
    restock: bool = True

    @field_validator("reason")
    @classmethod
    def normalize_return_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Return reason cannot be blank")
        return cleaned


class POSReturnInput(APIModel):
    return_date: date
    lines: list[POSReturnLineInput] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_sale_items(self) -> POSReturnInput:
        sale_item_ids = [line.sale_item_id for line in self.lines]
        if len(sale_item_ids) != len(set(sale_item_ids)):
            raise ValueError("A sale item may appear only once in a return")
        return self


class POSUnlinkedReturnLineInput(APIModel):
    item_id: int
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    reason: str = Field(min_length=1, max_length=250)
    restock: bool = True

    @field_validator("reason")
    @classmethod
    def normalize_return_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Return reason cannot be blank")
        return cleaned


class POSUnlinkedReturnInput(APIModel):
    return_date: date
    lines: list[POSUnlinkedReturnLineInput] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_items(self) -> POSUnlinkedReturnInput:
        item_ids = [line.item_id for line in self.lines]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError("An item may appear only once in a return")
        return self


class PaymentInput(APIModel):
    vendor_id: int
    bill_id: int
    payment_amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    payment_date: date
    payment_mode: str = Field(min_length=1, max_length=32)
    paid_through_account_id: int
    reference_number: str | None = Field(default=None, max_length=100)
    internal_notes: str | None = None
    custom_fields: dict[str, Any] = Field(default_factory=dict)


class CreditAllocationInput(APIModel):
    vendor_credit_id: int
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)


class VendorAdvanceInput(APIModel):
    credit_type: Literal["ADVANCE"] = "ADVANCE"
    vendor_id: int
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    payment_date: date
    payment_mode: str = Field(min_length=1, max_length=32)
    paid_through_account_id: int
    reference_number: str | None = Field(default=None, max_length=100)
    notes: str | None = None


class AdvanceAllocationInput(APIModel):
    advance_id: int
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)


class AdvanceRefundInput(APIModel):
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    refund_date: date
    received_account_id: int
    reference_number: str | None = Field(default=None, max_length=100)


class BillSettlementInput(APIModel):
    payments: list[PaymentInput] = Field(default_factory=list)
    credit_allocations: list[CreditAllocationInput] = Field(default_factory=list)


class BillUpdateSettlementInput(APIModel):
    payment: PaymentInput | None = None
    credit_allocation: CreditAllocationInput | None = None
    advance_allocation: AdvanceAllocationInput | None = None
