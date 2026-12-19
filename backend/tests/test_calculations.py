from decimal import Decimal

import pytest

from app.models import DiscountScope, TaxLevel
from app.services.calculations import assert_client_total, calculate_document
from app.services.common import DomainError


def test_item_tax_and_discount_round_to_inr_paise():
    result = calculate_document(
        [{"quantity": Decimal("2"), "rate": Decimal("10.005"), "discount_percent": Decimal("10"),
          "tax_percent": Decimal("5"), "tds_percent": Decimal("2")}],
        tax_level=TaxLevel.ITEM,
        discount_scope=DiscountScope.ITEM,
        tcs_percent=Decimal("1"),
        adjustment=Decimal("-1"),
    )

    assert result["lines"][0]["line_amount"] == Decimal("18.01")
    assert result["lines"][0]["tax_amount"] == Decimal("0.90")
    assert result["tds_amount"] == Decimal("0.36")
    assert result["total"] == Decimal("18.10")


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
