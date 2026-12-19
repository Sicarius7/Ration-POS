from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.models import DiscountScope, TaxLevel
from app.services.common import DomainError, decimal_value

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
HUNDRED = Decimal("100")


def money(value: Decimal | int | float | str) -> Decimal:
    return decimal_value(value).quantize(CENT, rounding=ROUND_HALF_UP)


def calculate_document(
    lines: list[dict[str, Any]],
    *,
    tax_level: TaxLevel,
    discount_scope: DiscountScope,
    order_discount: Decimal = ZERO,
    adjustment: Decimal = ZERO,
    transaction_tax_percent: Decimal = Decimal("0"),
    tcs_percent: Decimal = Decimal("0"),
) -> dict[str, Any]:
    if not lines:
        raise DomainError("At least one line is required", 422)
    if transaction_tax_percent < 0 or tcs_percent < 0:
        raise DomainError("Tax rates cannot be negative", 422)

    calculated_lines: list[dict[str, Decimal]] = []
    subtotal = ZERO
    item_tax_total = ZERO
    tds_total = ZERO
    for line in lines:
        quantity = decimal_value(line["quantity"])
        rate = decimal_value(line["rate"])
        discount_percent = decimal_value(line.get("discount_percent", 0))
        line_tax_percent = decimal_value(line.get("tax_percent", 0))
        tds_percent = decimal_value(line.get("tds_percent", 0))
        if quantity <= 0 or rate < 0:
            raise DomainError("Line quantity must be positive and rate cannot be negative", 422)
        if not Decimal(0) <= discount_percent <= HUNDRED:
            raise DomainError("Discount percent must be between 0 and 100", 422)
        if line_tax_percent < 0 or line_tax_percent > HUNDRED:
            raise DomainError("Tax rate must be between 0 and 100", 422)
        if tds_percent < 0 or tds_percent > HUNDRED:
            raise DomainError("TDS rate must be between 0 and 100", 422)
        if discount_scope != DiscountScope.ITEM and discount_percent != 0:
            raise DomainError("Line discounts are allowed only for ITEM discount scope", 422)

        gross = quantity * rate
        line_amount = money(gross * (HUNDRED - discount_percent) / HUNDRED)
        tax_percent = line_tax_percent if tax_level == TaxLevel.ITEM else ZERO
        line_tax = money(line_amount * tax_percent / HUNDRED)
        line_tds = money(line_amount * tds_percent / HUNDRED)
        subtotal += line_amount
        item_tax_total += line_tax
        tds_total += line_tds
        calculated_lines.append(
            {"line_amount": line_amount, "tax_amount": line_tax, "tds_amount": line_tds}
        )

    subtotal = money(subtotal)
    order_discount = money(order_discount)
    adjustment = money(adjustment)
    if discount_scope == DiscountScope.ORDER:
        if order_discount < 0 or order_discount > subtotal:
            raise DomainError("Order discount must be between zero and the subtotal", 422)
    elif order_discount != 0:
        raise DomainError("Order discount is allowed only for ORDER discount scope", 422)

    taxable_base = money(subtotal - order_discount)
    if tax_level == TaxLevel.TRANSACTION:
        tax_amount = money(taxable_base * transaction_tax_percent / HUNDRED)
    else:
        if transaction_tax_percent != 0:
            raise DomainError("Transaction tax rate is invalid for ITEM tax level", 422)
        tax_amount = money(item_tax_total)
    tcs_amount = money((taxable_base + tax_amount) * tcs_percent / HUNDRED)
    total = money(taxable_base + tax_amount + tcs_amount + adjustment)
    if total < 0:
        raise DomainError("Document total cannot be negative", 422)
    return {
        "lines": calculated_lines,
        "sub_total": subtotal,
        "discount_amount": order_discount,
        "tax_amount": tax_amount,
        "tds_amount": money(tds_total),
        "tcs_amount": tcs_amount,
        "adjustment": adjustment,
        "total": total,
    }


def assert_client_total(client_total: Decimal | None, computed_total: Decimal) -> None:
    if client_total is not None and money(client_total) != money(computed_total):
        raise DomainError("Client total does not match server-calculated total", 422)
