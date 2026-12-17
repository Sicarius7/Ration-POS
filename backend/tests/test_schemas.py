import pytest
from pydantic import ValidationError

from app.schemas import CustomerCreate, ProductCreate, StockAdjustment, StockBatchCreate, SupplierCreate


def test_product_name_is_trimmed_and_empty_barcode_is_normalized():
    product = ProductCreate(name=" Rice ", barcode="  ", selling_price="25.00")

    assert product.name == "Rice"
    assert product.barcode is None


def test_blank_supplier_name_is_rejected():
    with pytest.raises(ValidationError):
        SupplierCreate(name="   ")


def test_customer_name_is_trimmed_and_blank_phone_is_normalized():
    customer = CustomerCreate(name="  Samira Patel  ", phone="  ")

    assert customer.name == "Samira Patel"
    assert customer.phone is None


def test_blank_customer_name_is_rejected():
    with pytest.raises(ValidationError):
        CustomerCreate(name="   ")


def test_zero_stock_adjustment_is_rejected():
    with pytest.raises(ValidationError):
        StockAdjustment(batch_id=1, quantity_delta="0", reason="Correction")


def test_per_unit_discount_percent_cannot_exceed_100():
    with pytest.raises(ValidationError):
        StockBatchCreate(quantity="1", mrp="10", per_unit_discount_percent="100.01")
