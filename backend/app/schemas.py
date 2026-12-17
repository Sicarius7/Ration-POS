from datetime import date, datetime
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import InvoiceStatus, PaymentMethod


class SupplierCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=20)

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Supplier name cannot be blank")
        return value

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class SupplierRead(SupplierCreate):
    id: int
    model_config = ConfigDict(from_attributes=True)


class CustomerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=20)

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Customer name cannot be blank")
        return value

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class CustomerRead(CustomerCreate):
    id: int
    model_config = ConfigDict(from_attributes=True)


class ProductCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    barcode: str | None = Field(default=None, max_length=80)
    base_unit: str = Field(default="piece", min_length=1, max_length=30)
    base_selling_price: Decimal = Field(default=Decimal("0"), ge=0)
    units: list["ProductUnitCreate"] = Field(default_factory=list, max_length=20)
    is_loose_item: bool = False
    is_perishable: bool = False
    needs_review: bool = False
    gst_percent: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    low_stock_threshold: Decimal = Field(default=Decimal("0"), ge=0)

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Product name cannot be blank")
        return value

    @field_validator("barcode")
    @classmethod
    def normalize_barcode(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @field_validator("base_unit")
    @classmethod
    def normalize_base_unit(cls, value: str) -> str:
        value = value.strip().lower()
        if not value:
            raise ValueError("Base unit cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_units(self):
        names = [unit.name for unit in self.units]
        if self.base_unit in names:
            raise ValueError("Additional sale units cannot duplicate the base unit")
        if len(names) != len(set(names)):
            raise ValueError("Sale unit names must be unique")
        return self


class ProductUnitCreate(BaseModel):
    name: str = Field(min_length=1, max_length=30)
    conversion_factor_to_base: Decimal = Field(gt=0, max_digits=12, decimal_places=6)
    selling_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip().lower()
        if not value:
            raise ValueError("Unit name cannot be blank")
        return value


class ProductUnitRead(BaseModel):
    id: int
    name: str
    conversion_factor_to_base: Decimal
    selling_price: Decimal
    default_discount_percent: Decimal
    is_base: bool

    model_config = ConfigDict(from_attributes=True)


class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    barcode: str | None = Field(default=None, max_length=80)
    is_loose_item: bool | None = None
    is_perishable: bool | None = None
    needs_review: bool | None = None
    gst_percent: Decimal | None = Field(default=None, ge=0, le=100)
    low_stock_threshold: Decimal | None = Field(default=None, ge=0)

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Product name cannot be blank")
        return value

    @field_validator("barcode")
    @classmethod
    def normalize_barcode(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class ProductRead(BaseModel):
    id: int
    name: str
    barcode: str | None
    unit_type: str
    units: list[ProductUnitRead]
    is_loose_item: bool
    is_perishable: bool
    needs_review: bool
    is_active: bool
    gst_percent: Decimal
    low_stock_threshold: Decimal
    quantity_available: Decimal
    model_config = ConfigDict(from_attributes=True)


class StockBatchCreate(BaseModel):
    supplier_id: int | None = None
    batch_number: str | None = Field(default=None, max_length=80)
    expiry_date: date | None = None
    purchase_price: Decimal = Field(default=Decimal("0"), ge=0)
    mrp: Decimal = Field(gt=0)
    per_unit_discount_percent: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    quantity: Decimal = Field(gt=0)


class StockAdjustment(BaseModel):
    batch_id: int
    quantity_delta: Decimal
    reason: str = Field(min_length=1, max_length=200)

    @field_validator("quantity_delta")
    @classmethod
    def reject_zero_adjustment(cls, value: Decimal) -> Decimal:
        if value == 0:
            raise ValueError("Quantity adjustment cannot be zero")
        return value


class StockBatchRead(BaseModel):
    id: int
    product_id: int
    supplier_id: int | None
    batch_number: str | None
    expiry_date: date | None
    purchase_price: Decimal
    mrp: Decimal | None
    per_unit_discount_percent: Decimal
    quantity_available: Decimal
    supplier_name: str | None = None


class CheckoutLine(BaseModel):
    product_id: int
    unit_id: int
    quantity: Decimal = Field(gt=0)
    discount_percent: Decimal | None = Field(default=None, ge=0, le=100)


class CheckoutPayment(BaseModel):
    method: PaymentMethod
    amount: Decimal = Field(gt=0)


class CheckoutRequest(BaseModel):
    invoice_id: int | None = None
    customer_id: int | None = None
    status: InvoiceStatus
    items: list[CheckoutLine] = Field(min_length=1)
    payments: list[CheckoutPayment] = Field(default_factory=list)


class InvoiceItemRead(BaseModel):
    product_id: int
    product_name: str
    quantity: Decimal
    unit_name: str
    unit_factor_to_base: Decimal
    unit_price: Decimal
    discount_percent: Decimal
    gst_percent: Decimal
    line_total: Decimal
    cgst: Decimal
    sgst: Decimal

    model_config = ConfigDict(from_attributes=True)


class PaymentRead(BaseModel):
    method: PaymentMethod
    amount: Decimal

    model_config = ConfigDict(from_attributes=True)


class InvoiceRead(BaseModel):
    id: int
    invoice_number: str
    status: InvoiceStatus
    customer_id: int | None
    subtotal: Decimal
    discount_total: Decimal
    cgst_total: Decimal
    sgst_total: Decimal
    total: Decimal
    created_at: datetime
    completed_at: datetime | None
    items: list[InvoiceItemRead]
    payments: list[PaymentRead]

    model_config = ConfigDict(from_attributes=True)
