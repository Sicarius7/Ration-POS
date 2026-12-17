from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    Invoice,
    InvoiceItem,
    InvoiceStatus,
    Customer,
    Payment,
    Product,
    ProductUnit,
    StockBatch,
)
from app.schemas import CheckoutRequest
from app.services.tax import ZERO, calculate_line, money, quantity


def _lock_stock(db: Session, product: Product, amount: Decimal) -> None:
    batches = list(
        db.scalars(
            select(StockBatch)
            .where(StockBatch.product_id == product.id)
            .order_by(StockBatch.expiry_date.asc().nulls_last(), StockBatch.id.asc())
            .with_for_update()
        )
    )
    remaining = amount
    for batch in batches:
        if batch.quantity_available <= ZERO:
            continue
        deduction = min(batch.quantity_available, remaining)
        batch.quantity_available -= deduction
        remaining -= deduction
        if remaining <= ZERO:
            break
    if remaining > ZERO and product.needs_review:
        if not batches:
            batches.append(
                StockBatch(
                    product_id=product.id,
                    quantity_available=ZERO,
                )
            )
            db.add(batches[-1])
        batches[-1].quantity_available -= remaining
        return
    if remaining > ZERO:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Insufficient stock for {product.name}",
        )


def checkout(db: Session, payload: CheckoutRequest) -> Invoice:
    if payload.status == InvoiceStatus.ON_HOLD and payload.payments:
        raise HTTPException(status_code=422, detail="Held bills cannot contain payments")

    with db.begin():
        if payload.customer_id is not None and db.get(Customer, payload.customer_id) is None:
            raise HTTPException(status_code=404, detail="Customer not found")

        if payload.invoice_id is None:
            invoice = Invoice(
                invoice_number=f"TMP-{uuid4().hex}",
                status=InvoiceStatus.ON_HOLD,
            )
            db.add(invoice)
            db.flush()
            invoice.invoice_number = f"INV-{date.today():%Y%m%d}-{invoice.id:06d}"
        else:
            invoice = db.scalar(
                select(Invoice)
                .where(Invoice.id == payload.invoice_id)
                .options(selectinload(Invoice.items), selectinload(Invoice.payments))
                .with_for_update()
            )
            if invoice is None or invoice.status != InvoiceStatus.ON_HOLD:
                raise HTTPException(status_code=404, detail="Held bill not found")
            invoice.items.clear()
            invoice.payments.clear()

        invoice.status = payload.status
        invoice.customer_id = payload.customer_id
        subtotal = ZERO
        discounts = ZERO
        cgst_total = ZERO
        sgst_total = ZERO
        line_data: list[
            tuple[Product, ProductUnit, Decimal, Decimal, dict[str, Decimal]]
        ] = []

        for line in payload.items:
            product = db.scalar(
                select(Product).where(Product.id == line.product_id, Product.is_active.is_(True))
            )
            if product is None:
                raise HTTPException(status_code=404, detail=f"Product {line.product_id} not found")
            unit = db.scalar(
                select(ProductUnit).where(
                    ProductUnit.id == line.unit_id,
                    ProductUnit.product_id == product.id,
                )
            )
            if unit is None:
                raise HTTPException(
                    status_code=422,
                    detail=f"Selected unit is not available for {product.name}",
                )
            item_quantity = quantity(line.quantity)
            if item_quantity <= ZERO:
                raise HTTPException(status_code=422, detail="Quantity must be at least 0.001")
            discount_percent = (
                line.discount_percent
                if line.discount_percent is not None
                else unit.default_discount_percent
            )
            values = calculate_line(
                unit.selling_price,
                item_quantity,
                discount_percent,
                product.gst_percent,
            )
            subtotal += values["gross"]
            discounts += values["discount"]
            cgst_total += values["cgst"]
            sgst_total += values["sgst"]
            line_data.append((product, unit, item_quantity, discount_percent, values))

        invoice.subtotal = money(subtotal)
        invoice.discount_total = money(discounts)
        invoice.cgst_total = money(cgst_total)
        invoice.sgst_total = money(sgst_total)
        invoice.total = money(sum((values["total"] for _, _, _, _, values in line_data), ZERO))
        invoice.items.extend(
            InvoiceItem(
                product_id=product.id,
                product_name=product.name,
                quantity=item_quantity,
                unit_name=unit.name,
                unit_factor_to_base=unit.conversion_factor_to_base,
                unit_price=unit.selling_price,
                discount_percent=discount_percent,
                gst_percent=product.gst_percent,
                line_total=values["total"],
                cgst=values["cgst"],
                sgst=values["sgst"],
            )
            for product, unit, item_quantity, discount_percent, values in line_data
        )

        if payload.status == InvoiceStatus.COMPLETED:
            payment_total = money(sum((payment.amount for payment in payload.payments), ZERO))
            if payment_total != invoice.total:
                raise HTTPException(
                    status_code=422,
                    detail=f"Payment total ({payment_total}) must equal invoice total ({invoice.total})",
                )
            for product, unit, item_quantity, _, _ in line_data:
                _lock_stock(
                    db,
                    product,
                    quantity(item_quantity * unit.conversion_factor_to_base),
                )
            invoice.payments.extend(
                Payment(method=payment.method, amount=money(payment.amount))
                for payment in payload.payments
            )
            invoice.completed_at = datetime.now(timezone.utc)
        else:
            invoice.completed_at = None

    return db.scalar(
        select(Invoice)
        .where(Invoice.id == invoice.id)
        .options(selectinload(Invoice.items), selectinload(Invoice.payments))
    )
