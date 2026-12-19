from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import (
    Account,
    Bill,
    BillStatus,
    DiscountScope,
    PaymentTerms,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseOrderStatus,
    ShipmentPreference,
    TaxCode,
    TaxLevel,
    TaxType,
    Vendor,
)
from app.schemas import PurchaseOrderInput
from app.services.calculations import assert_client_total, calculate_document, money
from app.services.common import (
    DomainError,
    document_snapshot,
    next_document_number,
    require_address,
    require_shop,
)


def _tax_code(session: Session, shop_id: int, code_id: int | None, expected: TaxType) -> TaxCode | None:
    if code_id is None:
        return None
    code = session.scalar(
        select(TaxCode).where(
            TaxCode.shop_id == shop_id,
            TaxCode.id == code_id,
            TaxCode.deleted_at.is_(None),
            TaxCode.is_active.is_(True),
            TaxCode.tax_type == expected,
        )
    )
    if code is None:
        raise DomainError(f"Tax code must be an active {expected.value} code in this shop", 422)
    return code


def _resolve_shipment_preference(session: Session, shop_id: int, payload: PurchaseOrderInput) -> int | None:
    if payload.shipment_preference_new is not None:
        name = payload.shipment_preference_new.name.strip()
        if not name:
            raise DomainError("Shipment preference name cannot be blank", 422)
        preference = session.scalar(
            select(ShipmentPreference).where(
                ShipmentPreference.shop_id == shop_id,
                ShipmentPreference.name.ilike(name),
                ShipmentPreference.deleted_at.is_(None),
            )
        )
        if preference is None:
            preference = ShipmentPreference(shop_id=shop_id, name=name)
            session.add(preference)
            session.flush()
        return preference.id
    if payload.shipment_preference_id is None:
        return None
    preference = session.scalar(
        select(ShipmentPreference).where(
            ShipmentPreference.shop_id == shop_id,
            ShipmentPreference.id == payload.shipment_preference_id,
            ShipmentPreference.deleted_at.is_(None),
        )
    )
    if preference is None:
        raise DomainError("Shipment preference not found in this shop", 422)
    return preference.id


def _validated_po_lines(session: Session, shop_id: int, payload: PurchaseOrderInput):
    vendor = session.scalar(
        select(Vendor).where(
            Vendor.shop_id == shop_id,
            Vendor.id == payload.vendor_id,
            Vendor.deleted_at.is_(None),
        )
    )
    if vendor is None:
        raise DomainError("Vendor not found in this shop", 422)
    address = require_address(session, shop_id, payload.delivery_address_id)
    for line in payload.lines:
        for model, record_id in ((Account, line.account_id),):
            record = session.scalar(
                select(model).where(
                    model.shop_id == shop_id,
                    model.id == record_id,
                    model.deleted_at.is_(None),
                )
            )
            if record is None:
                raise DomainError("Line account not found in this shop", 422)
        from app.models import Item

        item = session.scalar(
            select(Item).where(
                Item.shop_id == shop_id,
                Item.id == line.item_id,
                Item.deleted_at.is_(None),
            )
        )
        if item is None:
            raise DomainError("Purchase order item not found in this shop", 422)
        _tax_code(session, shop_id, line.tax_code_id, TaxType.GST)
        _tax_code(session, shop_id, line.tds_tax_id, TaxType.TDS)
    if payload.tax_level == TaxLevel.TRANSACTION:
        _tax_code(session, shop_id, payload.transaction_tax_id, TaxType.GST)
        if any(line.tax_code_id is not None for line in payload.lines):
            raise DomainError("Line tax codes cannot be used with TRANSACTION tax level", 422)
    elif payload.transaction_tax_id is not None:
        raise DomainError("Transaction tax code requires TRANSACTION tax level", 422)
    _tax_code(session, shop_id, payload.tcs_tax_id, TaxType.TCS)
    return address


def _calculate_po(session: Session, shop_id: int, payload: PurchaseOrderInput) -> dict:
    address = _validated_po_lines(session, shop_id, payload)
    transaction_code = _tax_code(session, shop_id, payload.transaction_tax_id, TaxType.GST)
    tcs_code = _tax_code(session, shop_id, payload.tcs_tax_id, TaxType.TCS)
    line_inputs = []
    for line in payload.lines:
        tax_code = _tax_code(session, shop_id, line.tax_code_id, TaxType.GST)
        line_inputs.append(
            {
                "quantity": line.quantity,
                "rate": line.rate,
                "discount_percent": line.discount_percent,
                "tax_percent": tax_code.rate_percent if tax_code else Decimal(0),
            }
        )
    calculated = calculate_document(
        line_inputs,
        tax_level=payload.tax_level,
        discount_scope=payload.discount_scope,
        order_discount=payload.order_discount,
        adjustment=payload.adjustment,
        transaction_tax_percent=transaction_code.rate_percent if transaction_code else Decimal(0),
        tcs_percent=tcs_code.rate_percent if tcs_code else Decimal(0),
    )
    assert_client_total(payload.client_total, calculated["total"])
    return {"address": address, **calculated}


def _set_po_lines(
    session: Session, shop_id: int, po: PurchaseOrder, payload: PurchaseOrderInput, calculation: dict
) -> None:
    session.execute(
        delete(PurchaseOrderItem).where(
            PurchaseOrderItem.shop_id == shop_id,
            PurchaseOrderItem.purchase_order_id == po.id,
        )
    )
    session.flush()
    session.add_all(
        [
            PurchaseOrderItem(
                shop_id=shop_id,
                purchase_order_id=po.id,
                item_id=line.item_id,
                account_id=line.account_id,
                quantity=line.quantity,
                rate=line.rate,
                discount_percent=line.discount_percent,
                tax_code_id=line.tax_code_id,
                tds_tax_id=line.tds_tax_id,
                line_amount=values["line_amount"],
                tax_amount=values["tax_amount"],
            )
            for line, values in zip(payload.lines, calculation["lines"], strict=True)
        ]
    )
    session.flush()


def create_purchase_order(session: Session, shop_id: int, payload: PurchaseOrderInput) -> PurchaseOrder:
    require_shop(session, shop_id)
    calculation = _calculate_po(session, shop_id, payload)
    shipment_id = _resolve_shipment_preference(session, shop_id, payload)
    po = PurchaseOrder(
        shop_id=shop_id,
        vendor_id=payload.vendor_id,
        delivery_address_id=payload.delivery_address_id,
        po_number=next_document_number(session, shop_id, "PO"),
        reference_number=payload.reference_number,
        order_date=payload.order_date,
        delivery_date=payload.delivery_date,
        payment_terms=payload.payment_terms,
        shipment_preference_id=shipment_id,
        tax_level=payload.tax_level,
        transaction_tax_id=payload.transaction_tax_id,
        discount_scope=payload.discount_scope,
        order_discount=calculation["discount_amount"],
        adjustment=calculation["adjustment"],
        tcs_tax_id=payload.tcs_tax_id,
        sub_total=calculation["sub_total"],
        tax_amount=calculation["tax_amount"],
        tcs_amount=calculation["tcs_amount"],
        total=calculation["total"],
        notes=payload.notes,
        terms_and_conditions=payload.terms_and_conditions,
        pdf_template_id=payload.pdf_template_id,
        custom_fields=payload.custom_fields,
        status=PurchaseOrderStatus.DRAFT,
    )
    session.add(po)
    session.flush()
    _set_po_lines(session, shop_id, po, payload, calculation)
    return po


def update_purchase_order(
    session: Session, shop_id: int, po_id: int, payload: PurchaseOrderInput
) -> PurchaseOrder:
    po = session.scalar(
        select(PurchaseOrder)
        .where(PurchaseOrder.shop_id == shop_id, PurchaseOrder.id == po_id)
        .with_for_update()
    )
    if po is None:
        raise DomainError("Purchase order not found", 404)
    if po.status != PurchaseOrderStatus.DRAFT:
        raise DomainError("Only draft purchase orders can be edited", 409)
    calculation = _calculate_po(session, shop_id, payload)
    shipment_id = _resolve_shipment_preference(session, shop_id, payload)
    po.vendor_id = payload.vendor_id
    po.delivery_address_id = payload.delivery_address_id
    po.reference_number = payload.reference_number
    po.order_date = payload.order_date
    po.delivery_date = payload.delivery_date
    po.payment_terms = payload.payment_terms
    po.shipment_preference_id = shipment_id
    po.tax_level = payload.tax_level
    po.transaction_tax_id = payload.transaction_tax_id
    po.discount_scope = payload.discount_scope
    po.order_discount = calculation["discount_amount"]
    po.adjustment = calculation["adjustment"]
    po.tcs_tax_id = payload.tcs_tax_id
    po.sub_total = calculation["sub_total"]
    po.tax_amount = calculation["tax_amount"]
    po.tcs_amount = calculation["tcs_amount"]
    po.total = calculation["total"]
    po.notes = payload.notes
    po.terms_and_conditions = payload.terms_and_conditions
    po.pdf_template_id = payload.pdf_template_id
    po.custom_fields = payload.custom_fields
    _set_po_lines(session, shop_id, po, payload, calculation)
    session.flush()
    return po


def send_purchase_order(session: Session, shop_id: int, po_id: int) -> PurchaseOrder:
    po = session.scalar(
        select(PurchaseOrder)
        .where(PurchaseOrder.shop_id == shop_id, PurchaseOrder.id == po_id)
        .with_for_update()
    )
    if po is None:
        raise DomainError("Purchase order not found", 404)
    if po.status != PurchaseOrderStatus.DRAFT:
        raise DomainError("Only draft purchase orders can be sent", 409)
    shop = require_shop(session, shop_id)
    address = require_address(session, shop_id, po.delivery_address_id)
    shop_snapshot, address_snapshot = document_snapshot(shop, address)
    po.shop_snapshot = shop_snapshot
    po.delivery_address_snapshot = address_snapshot
    po.status = PurchaseOrderStatus.SENT
    po.sent_at = datetime.now(timezone.utc)
    session.flush()
    return po


def cancel_purchase_order(session: Session, shop_id: int, po_id: int) -> PurchaseOrder:
    po = session.scalar(
        select(PurchaseOrder)
        .where(PurchaseOrder.shop_id == shop_id, PurchaseOrder.id == po_id)
        .with_for_update()
    )
    if po is None:
        raise DomainError("Purchase order not found", 404)
    if po.status in (PurchaseOrderStatus.CANCELLED, PurchaseOrderStatus.RECEIVED):
        raise DomainError("Purchase order cannot be cancelled in its current state", 409)
    active_bill = session.scalar(
        select(Bill.id).where(
            Bill.shop_id == shop_id,
            Bill.purchase_order_id == po.id,
            Bill.status != BillStatus.VOID,
        ).limit(1)
    )
    if active_bill is not None:
        raise DomainError("Void bills against this PO before cancelling it", 409)
    po.status = PurchaseOrderStatus.CANCELLED
    session.flush()
    return po
