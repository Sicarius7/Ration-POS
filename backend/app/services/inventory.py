from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models import (
    InventoryBalance,
    InventoryMovement,
    MovementKind,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseOrderStatus,
    PurchaseReceive,
    PurchaseReceiveItem,
    PurchaseReceiveStatus,
)
from app.schemas import PurchaseReceiveInput
from app.services.common import DomainError, next_document_number


def create_purchase_receive(
    session: Session, shop_id: int, payload: PurchaseReceiveInput
) -> PurchaseReceive:
    po = session.scalar(
        select(PurchaseOrder).where(
            PurchaseOrder.shop_id == shop_id,
            PurchaseOrder.id == payload.purchase_order_id,
        ).with_for_update()
    )
    if po is None:
        raise DomainError("Purchase order not found in this shop", 404)
    if po.status not in (
        PurchaseOrderStatus.SENT,
        PurchaseOrderStatus.PARTIALLY_RECEIVED,
    ):
        raise DomainError("Only sent or partially received POs can receive stock", 409)
    line_ids = [line.purchase_order_item_id for line in payload.lines]
    if len(line_ids) != len(set(line_ids)):
        raise DomainError("A PO line may appear only once in a receive", 422)
    po_lines = {
        line.id: line
        for line in session.scalars(
            select(PurchaseOrderItem)
            .where(
                PurchaseOrderItem.shop_id == shop_id,
                PurchaseOrderItem.purchase_order_id == po.id,
                PurchaseOrderItem.id.in_(line_ids),
            )
            .with_for_update()
        ).all()
    }
    if len(po_lines) != len(line_ids):
        raise DomainError("A receive line does not belong to this purchase order", 422)
    for line in payload.lines:
        po_line = po_lines[line.purchase_order_item_id]
        if line.quantity_to_receive > po_line.quantity - po_line.received_qty:
            raise DomainError("Receive quantity would exceed the remaining PO quantity", 409)
    number = next_document_number(session, shop_id, "PR")
    receive = PurchaseReceive(
        shop_id=shop_id,
        purchase_order_id=po.id,
        vendor_id=po.vendor_id,
        receive_number=number,
        received_date=payload.received_date,
        tracking_number=payload.tracking_number,
        tracking_url=payload.tracking_url,
        internal_notes=payload.internal_notes,
        status=PurchaseReceiveStatus.DRAFT,
    )
    session.add(receive)
    session.flush()
    session.add_all(
        [
            PurchaseReceiveItem(
                shop_id=shop_id,
                purchase_receive_id=receive.id,
                purchase_order_id=po.id,
                purchase_order_item_id=line.purchase_order_item_id,
                item_id=po_lines[line.purchase_order_item_id].item_id,
                ordered_qty=po_lines[line.purchase_order_item_id].quantity,
                already_received_qty=po_lines[line.purchase_order_item_id].received_qty,
                in_transit_qty=0,
                quantity_to_receive=line.quantity_to_receive,
            )
            for line in payload.lines
        ]
    )
    session.flush()
    return receive


def update_purchase_receive(
    session: Session, shop_id: int, receive_id: int, payload: PurchaseReceiveInput
) -> PurchaseReceive:
    receive = session.scalar(
        select(PurchaseReceive)
        .where(PurchaseReceive.shop_id == shop_id, PurchaseReceive.id == receive_id)
        .with_for_update()
    )
    if receive is None:
        raise DomainError("Purchase receive not found", 404)
    if receive.status != PurchaseReceiveStatus.DRAFT:
        raise DomainError("Only draft purchase receives can be edited", 409)
    if payload.purchase_order_id != receive.purchase_order_id:
        raise DomainError("A draft receive cannot be moved to another purchase order", 409)

    po = session.scalar(
        select(PurchaseOrder)
        .where(PurchaseOrder.shop_id == shop_id, PurchaseOrder.id == receive.purchase_order_id)
        .with_for_update()
    )
    if po is None or po.status not in (
        PurchaseOrderStatus.SENT,
        PurchaseOrderStatus.PARTIALLY_RECEIVED,
    ):
        raise DomainError("Purchase order is not open for receiving", 409)

    line_ids = [line.purchase_order_item_id for line in payload.lines]
    if len(line_ids) != len(set(line_ids)):
        raise DomainError("A PO line may appear only once in a receive", 422)
    po_lines = {
        line.id: line
        for line in session.scalars(
            select(PurchaseOrderItem)
            .where(
                PurchaseOrderItem.shop_id == shop_id,
                PurchaseOrderItem.purchase_order_id == po.id,
                PurchaseOrderItem.id.in_(line_ids),
            )
            .with_for_update()
        ).all()
    }
    if len(po_lines) != len(line_ids):
        raise DomainError("A receive line does not belong to this purchase order", 422)
    for line in payload.lines:
        po_line = po_lines[line.purchase_order_item_id]
        if line.quantity_to_receive > po_line.quantity - po_line.received_qty:
            raise DomainError("Receive quantity would exceed the remaining PO quantity", 409)

    receive.received_date = payload.received_date
    receive.tracking_number = payload.tracking_number
    receive.tracking_url = payload.tracking_url
    receive.internal_notes = payload.internal_notes
    session.execute(
        delete(PurchaseReceiveItem).where(
            PurchaseReceiveItem.shop_id == shop_id,
            PurchaseReceiveItem.purchase_receive_id == receive_id,
        )
    )
    session.add_all(
        [
            PurchaseReceiveItem(
                shop_id=shop_id,
                purchase_receive_id=receive.id,
                purchase_order_id=po.id,
                purchase_order_item_id=line.purchase_order_item_id,
                item_id=po_lines[line.purchase_order_item_id].item_id,
                ordered_qty=po_lines[line.purchase_order_item_id].quantity,
                already_received_qty=po_lines[line.purchase_order_item_id].received_qty,
                in_transit_qty=0,
                quantity_to_receive=line.quantity_to_receive,
            )
            for line in payload.lines
        ]
    )
    session.flush()
    return receive


def _lock_or_create_balance(session: Session, shop_id: int, item_id: int) -> InventoryBalance:
    table = InventoryBalance.__table__
    values = {"shop_id": shop_id, "item_id": item_id, "on_hand": 0}
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        statement = pg_insert(table).values(**values).on_conflict_do_nothing(
            index_elements=["shop_id", "item_id"]
        )
    elif dialect == "sqlite":
        statement = sqlite_insert(table).values(**values).on_conflict_do_nothing(
            index_elements=["shop_id", "item_id"]
        )
    else:
        raise DomainError(f"Unsupported database dialect for stock balances: {dialect}", 500)
    session.execute(statement)
    balance = session.scalar(
        select(InventoryBalance)
        .where(InventoryBalance.shop_id == shop_id, InventoryBalance.item_id == item_id)
        .with_for_update()
    )
    if balance is None:
        raise DomainError("Unable to lock inventory balance", 500)
    return balance


def _refresh_po_status(session: Session, po: PurchaseOrder) -> None:
    items = session.scalars(
        select(PurchaseOrderItem).where(
            PurchaseOrderItem.shop_id == po.shop_id,
            PurchaseOrderItem.purchase_order_id == po.id,
        )
    ).all()
    received_any = any(item.received_qty > 0 for item in items)
    fully_received = bool(items) and all(item.received_qty >= item.quantity for item in items)
    po.status = (
        PurchaseOrderStatus.RECEIVED
        if fully_received
        else PurchaseOrderStatus.PARTIALLY_RECEIVED
        if received_any
        else PurchaseOrderStatus.SENT
    )


def post_purchase_receive(
    session: Session, shop_id: int, receive_id: int
) -> PurchaseReceive:
    receive = session.scalar(
        select(PurchaseReceive)
        .where(PurchaseReceive.shop_id == shop_id, PurchaseReceive.id == receive_id)
        .with_for_update()
    )
    if receive is None:
        raise DomainError("Purchase receive not found", 404)
    if receive.status != PurchaseReceiveStatus.DRAFT:
        raise DomainError("Only draft receives can be posted", 409)
    po = session.scalar(
        select(PurchaseOrder)
        .where(
            PurchaseOrder.shop_id == shop_id,
            PurchaseOrder.id == receive.purchase_order_id,
        )
        .with_for_update()
    )
    if po is None or po.status in (PurchaseOrderStatus.CANCELLED, PurchaseOrderStatus.RECEIVED):
        raise DomainError("Purchase order is not open for receiving", 409)
    receive_lines = session.scalars(
        select(PurchaseReceiveItem)
        .where(
            PurchaseReceiveItem.shop_id == shop_id,
            PurchaseReceiveItem.purchase_receive_id == receive.id,
        )
        .order_by(PurchaseReceiveItem.item_id, PurchaseReceiveItem.id)
        .order_by(PurchaseReceiveItem.purchase_order_item_id)
        .with_for_update()
    ).all()
    if not any(line.quantity_to_receive > 0 for line in receive_lines):
        raise DomainError("At least one receive quantity must be greater than zero", 422)
    for line in receive_lines:
        if line.quantity_to_receive == 0:
            continue
        po_line = session.scalar(
            select(PurchaseOrderItem)
            .where(
                PurchaseOrderItem.shop_id == shop_id,
                PurchaseOrderItem.id == line.purchase_order_item_id,
                PurchaseOrderItem.purchase_order_id == po.id,
            )
            .with_for_update()
        )
        if po_line is None:
            raise DomainError("Purchase order line not found", 409)
        if po_line.received_qty + line.quantity_to_receive > po_line.quantity:
            raise DomainError("Receive quantity would exceed the ordered quantity", 409)
        balance = _lock_or_create_balance(session, shop_id, line.item_id)
        balance.on_hand += line.quantity_to_receive
        po_line.received_qty += line.quantity_to_receive
        session.add(
            InventoryMovement(
                shop_id=shop_id,
                item_id=line.item_id,
                source_type="PURCHASE_RECEIVE",
                source_id=receive.id,
                source_line_id=line.id,
                kind=MovementKind.RECEIPT,
                quantity_delta=line.quantity_to_receive,
            )
        )
    receive.status = PurchaseReceiveStatus.RECEIVED
    receive.received_at = datetime.now(timezone.utc)
    _refresh_po_status(session, po)
    session.flush()
    return receive


def cancel_purchase_receive(
    session: Session, shop_id: int, receive_id: int
) -> PurchaseReceive:
    receive = session.scalar(
        select(PurchaseReceive)
        .where(PurchaseReceive.shop_id == shop_id, PurchaseReceive.id == receive_id)
        .with_for_update()
    )
    if receive is None:
        raise DomainError("Purchase receive not found", 404)
    if receive.status == PurchaseReceiveStatus.CANCELLED:
        raise DomainError("Purchase receive is already cancelled", 409)
    po = session.scalar(
        select(PurchaseOrder)
        .where(
            PurchaseOrder.shop_id == shop_id,
            PurchaseOrder.id == receive.purchase_order_id,
        )
        .with_for_update()
    )
    if po is None:
        raise DomainError("Purchase order not found", 409)
    if receive.status == PurchaseReceiveStatus.RECEIVED:
        receive_lines = session.scalars(
            select(PurchaseReceiveItem)
            .where(
                PurchaseReceiveItem.shop_id == shop_id,
                PurchaseReceiveItem.purchase_receive_id == receive.id,
            )
            .order_by(PurchaseReceiveItem.item_id, PurchaseReceiveItem.id)
            .with_for_update()
        ).all()
        for line in receive_lines:
            original = session.scalar(
                select(InventoryMovement).where(
                    InventoryMovement.shop_id == shop_id,
                    InventoryMovement.source_type == "PURCHASE_RECEIVE",
                    InventoryMovement.source_id == receive.id,
                    InventoryMovement.source_line_id == line.id,
                    InventoryMovement.kind == MovementKind.RECEIPT,
                )
            )
            if original is None:
                continue
            balance = _lock_or_create_balance(session, shop_id, line.item_id)
            if balance.on_hand < original.quantity_delta:
                raise DomainError(
                    "Cannot cancel receive because the stock has since been consumed", 409
                )
            balance.on_hand -= original.quantity_delta
            po_line = session.scalar(
                select(PurchaseOrderItem)
                .where(
                    PurchaseOrderItem.shop_id == shop_id,
                    PurchaseOrderItem.id == line.purchase_order_item_id,
                )
                .with_for_update()
            )
            if po_line is None or po_line.received_qty < original.quantity_delta:
                raise DomainError("Purchase order received quantity is inconsistent", 409)
            po_line.received_qty -= original.quantity_delta
            session.add(
                InventoryMovement(
                    shop_id=shop_id,
                    item_id=line.item_id,
                    source_type="PURCHASE_RECEIVE",
                    source_id=receive.id,
                    source_line_id=line.id,
                    kind=MovementKind.REVERSAL,
                    quantity_delta=-original.quantity_delta,
                    reverses_movement_id=original.id,
                )
            )
        _refresh_po_status(session, po)
    receive.status = PurchaseReceiveStatus.CANCELLED
    session.flush()
    return receive


def lookup_item_for_scan(session: Session, shop_id: int, value: str):
    from app.models import Item, ItemIdentifier

    return session.scalar(
        select(Item)
        .outerjoin(
            ItemIdentifier,
            (ItemIdentifier.shop_id == Item.shop_id)
            & (ItemIdentifier.item_id == Item.id)
            & (ItemIdentifier.identifier == value),
        )
        .where(
            Item.shop_id == shop_id,
            Item.deleted_at.is_(None),
            (Item.sku == value) | (ItemIdentifier.id.is_not(None)),
        )
        .limit(1)
    )
