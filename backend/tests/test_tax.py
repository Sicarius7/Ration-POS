from decimal import Decimal

from app.services.tax import calculate_line, quantity


def test_inclusive_gst_rounding_remainder_is_assigned_to_sgst():
    result = calculate_line(
        unit_price=Decimal("100.00"),
        item_quantity=Decimal("1"),
        discount_percent=Decimal("10"),
        gst_percent=Decimal("18"),
    )

    assert result == {
        "gross": Decimal("100.00"),
        "discount": Decimal("10.00"),
        "total": Decimal("90.00"),
        "cgst": Decimal("6.86"),
        "sgst": Decimal("6.87"),
    }


def test_loose_quantity_is_rounded_to_three_decimal_places():
    assert quantity(Decimal("50") / Decimal("120")) == Decimal("0.417")
