from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")
THREE_PLACES = Decimal("0.001")
ZERO = Decimal("0")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def quantity(value: Decimal) -> Decimal:
    return value.quantize(THREE_PLACES, rounding=ROUND_HALF_UP)


def calculate_line(
    unit_price: Decimal,
    item_quantity: Decimal,
    discount_percent: Decimal,
    gst_percent: Decimal,
) -> dict[str, Decimal]:
    gross = money(unit_price * item_quantity)
    discount = money(gross * discount_percent / Decimal("100"))
    total = money(gross - discount)
    if gst_percent == ZERO:
        cgst = sgst = ZERO
    else:
        taxable = total / (Decimal("1") + gst_percent / Decimal("100"))
        tax = total - taxable
        cgst = money(tax / Decimal("2"))
        sgst = money(tax - cgst)
    return {
        "gross": gross,
        "discount": discount,
        "total": total,
        "cgst": cgst,
        "sgst": sgst,
    }
