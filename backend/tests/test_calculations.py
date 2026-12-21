from decimal import Decimal

import pytest

from app.models import DiscountScope, TaxLevel
from app.services.calculations import assert_client_total, calculate_document
from app.services.common import DomainError


def test_item_tax_and_discount_round_to_inr_paise():
    result = calculate_document(
        [{"quantity": Decimal("2"), "rate": Decimal("10.005"), "discount_percent": Decimal("10"),
          "tax_percent": Decimal("5")}],
        tax_level=TaxLevel.ITEM,
        discount_scope=DiscountScope.ITEM,
        adjustment=Decimal("-1"),
    )

    assert result["lines"][0]["line_amount"] == Decimal("18.01")
    assert result["lines"][0]["tax_amount"] == Decimal("0.90")
    assert result["total"] == Decimal("17.91")


def test_order_discount_requires_order_scope_and_cannot_exceed_subtotal():
    with pytest.raises(DomainError, match="Order discount is allowed only"):
        calculate_document(
            [{"quantity": 1, "rate": 10}],
            tax_level=TaxLevel.TRANSACTION,
            discount_scope=DiscountScope.NONE,
            order_discount=Decimal("1"),
        )

    with pytest.raises(DomainError, match="between zero and the subtotal"):
        calculate_document(
            [{"quantity": 1, "rate": 10}],
            tax_level=TaxLevel.TRANSACTION,
            discount_scope=DiscountScope.ORDER,
            order_discount=Decimal("11"),
        )


def test_client_total_drift_is_rejected():
    with pytest.raises(DomainError, match="does not match"):
        assert_client_total(Decimal("10.01"), Decimal("10.00"))


def test_order_discount_reduces_item_level_gst_base():
    result = calculate_document(
        [{"quantity": 2, "rate": 100, "tax_percent": 18}],
        tax_level=TaxLevel.ITEM,
        discount_scope=DiscountScope.ORDER,
        order_discount=Decimal("20"),
    )
    assert result["lines"][0]["tax_amount"] == Decimal("32.40")
    assert result["tax_amount"] == Decimal("32.40")
    assert result["total"] == Decimal("212.40")
