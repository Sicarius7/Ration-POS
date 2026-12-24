from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.utils import model_dict
from app.core.database import get_db
from app.models import (
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseOrderStatus,
    PurchaseReceive,
    PurchaseReceiveItem,
    PurchaseReceiveStatus,
)
from app.schemas import (
    BulkPurchaseOrderItemsInput,
    PurchaseOrderInput,
    PurchaseReceiveInput,
)
from app.services.common import DomainError, require_shop
from app.services.audit import record_audit_log
from app.services.inventory import (
    cancel_purchase_receive,
    create_purchase_receive,
    lookup_item_for_scan,
    post_purchase_receive,
    update_purchase_receive,
)
from app.services.purchasing import (
    cancel_purchase_order,
    create_purchase_order,
    send_purchase_order,
    update_purchase_order,
)

router = APIRouter()


def _purchase_order_response(session: Session, po: PurchaseOrder) -> dict:
    result = model_dict(po)
    result["lines"] = [
        model_dict(line)
        for line in session.scalars(
            select(PurchaseOrderItem).where(
                PurchaseOrderItem.shop_id == po.shop_id,
                PurchaseOrderItem.purchase_order_id == po.id,
            ).order_by(PurchaseOrderItem.id)
        ).all()
    ]
    return result


def _receive_response(session: Session, receive: PurchaseReceive) -> dict:
    result = model_dict(receive)
    result["lines"] = [
        model_dict(line)
        for line in session.scalars(
            select(PurchaseReceiveItem).where(
                PurchaseReceiveItem.shop_id == receive.shop_id,
                PurchaseReceiveItem.purchase_receive_id == receive.id,
            ).order_by(PurchaseReceiveItem.id)
        ).all()
    ]
    return result


@router.post("/shops/{shop_id}/purchase-orders", status_code=201)
def create_po(
    shop_id: int, payload: PurchaseOrderInput, session: Session = Depends(get_db)
):
    with session.begin():
        po = create_purchase_order(session, shop_id, payload)
        response = _purchase_order_response(session, po)
        record_audit_log(
            session, shop_id=shop_id, entity_type="PURCHASE_ORDER",
            entity_id=po.id, action="CREATED", before=None, after=response,
        )
    return response


@router.get("/shops/{shop_id}/purchase-orders")
def list_pos(
    shop_id: int,
    status: PurchaseOrderStatus | None = None,
    q: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
):
    require_shop(session, shop_id)
    statement = select(PurchaseOrder).where(PurchaseOrder.shop_id == shop_id)
    if status is not None:
        statement = statement.where(PurchaseOrder.status == status)
    if q:
        statement = statement.where(PurchaseOrder.po_number.ilike(f"%{q.strip()}%"))
    rows = session.scalars(
        statement.order_by(PurchaseOrder.id.desc()).limit(limit).offset(offset)
    ).all()
    return [_purchase_order_response(session, po) for po in rows]


@router.get("/shops/{shop_id}/purchase-orders/{po_id}")
def get_po(shop_id: int, po_id: int, session: Session = Depends(get_db)):
    po = session.scalar(
        select(PurchaseOrder).where(
            PurchaseOrder.shop_id == shop_id, PurchaseOrder.id == po_id
        )
    )
    if po is None:
        raise DomainError("Purchase order not found", 404)
    return _purchase_order_response(session, po)


@router.put("/shops/{shop_id}/purchase-orders/{po_id}")
def update_po(
    shop_id: int,
    po_id: int,
    payload: PurchaseOrderInput,
    session: Session = Depends(get_db),
):
    with session.begin():
        existing = session.scalar(
            select(PurchaseOrder).where(
                PurchaseOrder.shop_id == shop_id, PurchaseOrder.id == po_id
            )
        )
        before = _purchase_order_response(session, existing) if existing else None
        po = update_purchase_order(session, shop_id, po_id, payload)
        response = _purchase_order_response(session, po)
        record_audit_log(
            session, shop_id=shop_id, entity_type="PURCHASE_ORDER",
            entity_id=po.id, action="UPDATED", before=before, after=response,
        )
    return response


@router.put("/shops/{shop_id}/purchase-orders/{po_id}/bulk-items")
def replace_po_items(
    shop_id: int,
    po_id: int,
    payload: BulkPurchaseOrderItemsInput,
    session: Session = Depends(get_db),
):
    with session.begin():
        po = session.scalar(
            select(PurchaseOrder)
            .where(PurchaseOrder.shop_id == shop_id, PurchaseOrder.id == po_id)
            .with_for_update()
        )
        if po is None:
            raise DomainError("Purchase order not found", 404)
        before = _purchase_order_response(session, po)
        update_data = {
            "vendor_id": po.vendor_id,
            "delivery_address_id": po.delivery_address_id,
            "reference_number": po.reference_number,
            "order_date": po.order_date,
            "delivery_date": po.delivery_date,
            "payment_terms": po.payment_terms,
            "shipment_preference_id": po.shipment_preference_id,
            "tax_level": po.tax_level,
            "transaction_tax_id": po.transaction_tax_id,
            "transaction_gst_percent": po.transaction_gst_percent,
            "discount_scope": po.discount_scope,
            "order_discount": po.order_discount,
            "order_discount_percent": po.order_discount_percent,
            "adjustment": po.adjustment,
            "notes": po.notes,
            "terms_and_conditions": po.terms_and_conditions,
            "pdf_template_id": po.pdf_template_id,
            "custom_fields": po.custom_fields,
            "lines": [line.model_dump() for line in payload.lines],
            "client_total": payload.client_total,
        }
        complete_payload = PurchaseOrderInput.model_validate(update_data)
        updated = update_purchase_order(session, shop_id, po_id, complete_payload)
        response = _purchase_order_response(session, updated)
        record_audit_log(
            session, shop_id=shop_id, entity_type="PURCHASE_ORDER",
            entity_id=updated.id, action="UPDATED", before=before, after=response,
        )
    return response


@router.post("/shops/{shop_id}/purchase-orders/{po_id}/send")
def send_po(shop_id: int, po_id: int, session: Session = Depends(get_db)):
    with session.begin():
        existing = session.scalar(
            select(PurchaseOrder).where(
                PurchaseOrder.shop_id == shop_id, PurchaseOrder.id == po_id
            )
        )
        before = _purchase_order_response(session, existing) if existing else None
        po = send_purchase_order(session, shop_id, po_id)
        response = _purchase_order_response(session, po)
        record_audit_log(
            session, shop_id=shop_id, entity_type="PURCHASE_ORDER",
            entity_id=po.id, action="SENT", before=before, after=response,
        )
    return response


@router.post("/shops/{shop_id}/purchase-orders/{po_id}/cancel")
def cancel_po(shop_id: int, po_id: int, session: Session = Depends(get_db)):
    with session.begin():
        existing = session.scalar(
            select(PurchaseOrder).where(
                PurchaseOrder.shop_id == shop_id, PurchaseOrder.id == po_id
            )
        )
        before = _purchase_order_response(session, existing) if existing else None
        po = cancel_purchase_order(session, shop_id, po_id)
        response = _purchase_order_response(session, po)
        record_audit_log(
            session, shop_id=shop_id, entity_type="PURCHASE_ORDER",
            entity_id=po.id, action="CANCELLED", before=before, after=response,
        )
    return response


@router.post("/shops/{shop_id}/purchase-receives", status_code=201)
def create_receive(
    shop_id: int, payload: PurchaseReceiveInput, session: Session = Depends(get_db)
):
    with session.begin():
        receive = create_purchase_receive(session, shop_id, payload)
        response = _receive_response(session, receive)
        record_audit_log(
            session, shop_id=shop_id, entity_type="PURCHASE_RECEIVE",
            entity_id=receive.id, action="CREATED", before=None, after=response,
            parent_entity_type="PURCHASE_ORDER",
            parent_entity_id=receive.purchase_order_id,
        )
    return response


@router.get("/shops/{shop_id}/purchase-receives")
def list_receives(
    shop_id: int,
    purchase_order_id: int | None = None,
    status: PurchaseReceiveStatus | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
):
    require_shop(session, shop_id)
    statement = select(PurchaseReceive).where(PurchaseReceive.shop_id == shop_id)
    if purchase_order_id is not None:
        statement = statement.where(PurchaseReceive.purchase_order_id == purchase_order_id)
    if status is not None:
        statement = statement.where(PurchaseReceive.status == status)
    rows = session.scalars(
        statement.order_by(PurchaseReceive.id.desc()).limit(limit).offset(offset)
    ).all()
    return [_receive_response(session, receive) for receive in rows]


@router.get("/shops/{shop_id}/purchase-receives/{receive_id}")
def get_receive(shop_id: int, receive_id: int, session: Session = Depends(get_db)):
    receive = session.scalar(
        select(PurchaseReceive).where(
            PurchaseReceive.shop_id == shop_id, PurchaseReceive.id == receive_id
        )
    )
    if receive is None:
        raise DomainError("Purchase receive not found", 404)
    return _receive_response(session, receive)


@router.put("/shops/{shop_id}/purchase-receives/{receive_id}")
def update_receive(
    shop_id: int,
    receive_id: int,
    payload: PurchaseReceiveInput,
    session: Session = Depends(get_db),
):
    with session.begin():
        existing = session.scalar(
            select(PurchaseReceive).where(
                PurchaseReceive.shop_id == shop_id,
                PurchaseReceive.id == receive_id,
            )
        )
        before = _receive_response(session, existing) if existing else None
        receive = update_purchase_receive(session, shop_id, receive_id, payload)
        response = _receive_response(session, receive)
        record_audit_log(
            session, shop_id=shop_id, entity_type="PURCHASE_RECEIVE",
            entity_id=receive.id, action="UPDATED", before=before, after=response,
            parent_entity_type="PURCHASE_ORDER",
            parent_entity_id=receive.purchase_order_id,
        )
    return response


@router.post("/shops/{shop_id}/purchase-receives/{receive_id}/receive")
def post_receive(shop_id: int, receive_id: int, session: Session = Depends(get_db)):
    with session.begin():
        existing = session.scalar(
            select(PurchaseReceive).where(
                PurchaseReceive.shop_id == shop_id,
                PurchaseReceive.id == receive_id,
            )
        )
        before = _receive_response(session, existing) if existing else None
        receive = post_purchase_receive(session, shop_id, receive_id)
        response = _receive_response(session, receive)
        record_audit_log(
            session, shop_id=shop_id, entity_type="PURCHASE_RECEIVE",
            entity_id=receive.id, action="RECEIVED", before=before, after=response,
            parent_entity_type="PURCHASE_ORDER",
            parent_entity_id=receive.purchase_order_id,
        )
    return response


@router.post("/shops/{shop_id}/purchase-receives/{receive_id}/cancel")
def cancel_receive(shop_id: int, receive_id: int, session: Session = Depends(get_db)):
    with session.begin():
        existing = session.scalar(
            select(PurchaseReceive).where(
                PurchaseReceive.shop_id == shop_id,
                PurchaseReceive.id == receive_id,
            )
        )
        before = _receive_response(session, existing) if existing else None
        receive = cancel_purchase_receive(session, shop_id, receive_id)
        response = _receive_response(session, receive)
        record_audit_log(
            session, shop_id=shop_id, entity_type="PURCHASE_RECEIVE",
            entity_id=receive.id, action="CANCELLED", before=before, after=response,
            parent_entity_type="PURCHASE_ORDER",
            parent_entity_id=receive.purchase_order_id,
        )
    return response


@router.get("/shops/{shop_id}/items/scan/{value}")
def scan_item(shop_id: int, value: str, session: Session = Depends(get_db)):
    require_shop(session, shop_id)
    item = lookup_item_for_scan(session, shop_id, value)
    if item is None:
        raise DomainError("No item matches this SKU or identifier", 404)
    return {"id": item.id, "name": item.name, "sku": item.sku}
