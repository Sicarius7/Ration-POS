from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from collections import defaultdict
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import (
    Account,
    Bill,
    BillInventoryReceipt,
    BillInventoryReceiptItem,
    BillItem,
    BillStatus,
    InventoryBalance,
    InventoryAdjustmentDirection,
    InventoryAction,
    InventoryActionItem,
    InventoryActionType,
    InventoryMovement,
    Item,
    JournalEntry,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseOrderStatus,
    PurchaseReceive,
    PurchaseReceiveItem,
    PurchaseReceiveStatus,
    Unit,
    MovementKind,
    Vendor,
)
from app.schemas import BillInventoryReceiptInput, InventoryOpeningInput, PurchaseReceiveInput
from app.schemas import InventoryActionInput
from app.services.accounting import PostingLine, post_journal, reverse_journal
from app.services.calculations import money
from app.services.common import DomainError, next_document_number, require_shop


def _system_account(session: Session, shop_id: int, system_key: str) -> Account:
    account = session.scalar(
        select(Account).where(
            Account.shop_id == shop_id,
            Account.system_key == system_key,
            Account.deleted_at.is_(None),
        )
    )
    if account is None:
        raise DomainError(f"Required system account {system_key} is missing", 409)
    return account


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
        raise DomainError("Only sent or partially received POs can be received", 409)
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


def _purchase_order_line_costs(
    po: PurchaseOrder, po_lines: list[PurchaseOrderItem]
) -> dict[int, Decimal]:
    costs: dict[int, Decimal] = {}
    allocated_discount = Decimal("0.00")
    cumulative_base = Decimal("0.00")
    for index, po_line in enumerate(po_lines):
        if po.order_discount and po.sub_total:
            cumulative_base += po_line.line_amount
            cumulative_discount = money(
                po.order_discount * cumulative_base / po.sub_total
            )
            discount_share = (
                po.order_discount - allocated_discount
                if index == len(po_lines) - 1
                else cumulative_discount - allocated_discount
            )
            allocated_discount += discount_share
        else:
            discount_share = Decimal("0.00")
        costs[po_line.id] = max(
            Decimal("0.00"), po_line.line_amount - discount_share
        )
    return costs


def _purchase_receive_movement_totals(
    session: Session, shop_id: int, po_line_id: int
) -> tuple[Decimal, Decimal]:
    quantity, value = session.execute(
        select(
            func.coalesce(func.sum(InventoryMovement.quantity_delta), 0),
            func.coalesce(func.sum(InventoryMovement.value_delta), 0),
        )
        .join(
            PurchaseReceiveItem,
            (PurchaseReceiveItem.shop_id == InventoryMovement.shop_id)
            & (PurchaseReceiveItem.purchase_receive_id == InventoryMovement.source_id)
            & (PurchaseReceiveItem.id == InventoryMovement.source_line_id),
        )
        .where(
            PurchaseReceiveItem.shop_id == shop_id,
            PurchaseReceiveItem.purchase_order_item_id == po_line_id,
            InventoryMovement.source_type == "PURCHASE_RECEIVE",
        )
    ).one()
    return Decimal(quantity or 0), Decimal(value or 0)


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
    po_lines = session.scalars(
        select(PurchaseOrderItem)
        .where(
            PurchaseOrderItem.shop_id == shop_id,
            PurchaseOrderItem.purchase_order_id == po.id,
        )
        .order_by(PurchaseOrderItem.id)
        .with_for_update()
    ).all()
    po_line_by_id = {line.id: line for line in po_lines}
    line_costs = _purchase_order_line_costs(po, po_lines)
    received_value_by_account: dict[int, Decimal] = defaultdict(Decimal)
    for line in receive_lines:
        if line.quantity_to_receive == 0:
            continue
        po_line = po_line_by_id.get(line.purchase_order_item_id)
        if po_line is None:
            raise DomainError("Purchase order line not found", 409)
        remaining_quantity = po_line.quantity - po_line.received_qty
        if line.quantity_to_receive > remaining_quantity:
            raise DomainError("Receive quantity would exceed the ordered quantity", 409)
        stock_quantity = (
            line.quantity_to_receive * po_line.purchase_conversion_factor
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if stock_quantity <= 0:
            raise DomainError(
                "Received quantity rounds to zero at two-decimal precision", 422
            )
        movement_quantity, movement_value = _purchase_receive_movement_totals(
            session, shop_id, po_line.id
        )
        line_cost = line_costs[po_line.id]
        if movement_quantity / po_line.purchase_conversion_factor < po_line.received_qty:
            value_amount = money(
                line_cost * line.quantity_to_receive / po_line.quantity
            )
        elif line.quantity_to_receive == remaining_quantity:
            value_amount = money(line_cost - movement_value)
        else:
            value_amount = money(
                line_cost * line.quantity_to_receive / po_line.quantity
            )
        if value_amount < 0:
            raise DomainError("Previously received value exceeds the PO line cost", 409)
        po_line.received_qty += line.quantity_to_receive
        _post_inventory_movement(
            session,
            shop_id=shop_id,
            item_id=po_line.item_id,
            source_type="PURCHASE_RECEIVE",
            source_id=receive.id,
            source_line_id=line.id,
            kind=MovementKind.RECEIPT,
            quantity_delta=stock_quantity,
            value_delta=value_amount,
        )
        received_value_by_account[po_line.account_id] += value_amount

    inventory_value = sum(received_value_by_account.values(), Decimal("0.00"))
    if inventory_value:
        post_journal(
            session,
            shop_id=shop_id,
            source_type="PURCHASE_RECEIVE",
            source_id=receive.id,
            entry_date=receive.received_date,
            lines=[
                PostingLine(
                    account_id=_system_account(session, shop_id, "INVENTORY").id,
                    debit=inventory_value,
                    memo="Received purchase-order stock",
                ),
                *[
                    PostingLine(
                        account_id=account_id,
                        credit=amount,
                        memo="Capitalize received purchase-order items",
                    )
                    for account_id, amount in received_value_by_account.items()
                    if amount
                ],
            ],
            memo=f"Purchase receipt {receive.receive_number}",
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
        movements = session.scalars(
            select(InventoryMovement)
            .where(
                InventoryMovement.shop_id == shop_id,
                InventoryMovement.source_type == "PURCHASE_RECEIVE",
                InventoryMovement.source_id == receive.id,
                InventoryMovement.kind == MovementKind.RECEIPT,
            )
            .order_by(InventoryMovement.id)
            .with_for_update()
        ).all()
        expected_line_ids = {
            line.id for line in receive_lines if line.quantity_to_receive > 0
        }
        if movements and {movement.source_line_id for movement in movements} != expected_line_ids:
            raise DomainError("Purchase receipt inventory movements are inconsistent", 409)
        for line in receive_lines:
            if line.quantity_to_receive == 0:
                continue
            po_line = session.scalar(
                select(PurchaseOrderItem)
                .where(
                    PurchaseOrderItem.shop_id == shop_id,
                    PurchaseOrderItem.id == line.purchase_order_item_id,
                )
                .with_for_update()
            )
            if po_line is None or po_line.received_qty < line.quantity_to_receive:
                raise DomainError("Purchase order received quantity is inconsistent", 409)
            po_line.received_qty -= line.quantity_to_receive
        for movement in movements:
            _post_inventory_movement(
                session,
                shop_id=shop_id,
                item_id=movement.item_id,
                source_type="PURCHASE_RECEIVE",
                source_id=receive.id,
                source_line_id=movement.source_line_id,
                kind=MovementKind.REVERSAL,
                quantity_delta=-movement.quantity_delta,
                value_delta=-movement.value_delta,
                reverses_movement_id=movement.id,
            )
        journal_entry = session.scalar(
            select(JournalEntry).where(
                JournalEntry.shop_id == shop_id,
                JournalEntry.source_type == "PURCHASE_RECEIVE",
                JournalEntry.source_id == receive.id,
                JournalEntry.reverses_entry_id.is_(None),
            )
        )
        if journal_entry is not None:
            reverse_journal(
                session,
                journal_entry,
                entry_date=date.today(),
                memo=f"Cancel purchase receipt {receive.receive_number}",
            )
        _refresh_po_status(session, po)
    receive.status = PurchaseReceiveStatus.CANCELLED
    session.flush()
    return receive


def lookup_item_for_scan(session: Session, shop_id: int, value: str):
    from app.models import ItemIdentifier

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


def _post_inventory_movement(
    session: Session,
    *,
    shop_id: int,
    item_id: int,
    source_type: str,
    source_id: int,
    source_line_id: int,
    kind: MovementKind,
    quantity_delta: Decimal,
    value_delta: Decimal = Decimal("0.00"),
    reverses_movement_id: int | None = None,
) -> InventoryMovement:
    item = session.scalar(
        select(Item).where(
            Item.shop_id == shop_id, Item.id == item_id, Item.deleted_at.is_(None)
        ).with_for_update()
    )
    if item is None:
        raise DomainError("Inventory item not found in this shop", 404)
    balance = session.scalar(
        select(InventoryBalance).where(
            InventoryBalance.shop_id == shop_id, InventoryBalance.item_id == item_id
        ).with_for_update()
    )
    if balance is None:
        balance = InventoryBalance(shop_id=shop_id, item_id=item_id, on_hand=Decimal(0))
        session.add(balance)
        session.flush()

    next_on_hand = balance.on_hand + quantity_delta
    next_stock_value = balance.stock_value + value_delta
    if (
        next_on_hand < 0
        or next_stock_value < 0
        or (next_on_hand == 0 and next_stock_value != 0)
    ):
        raise DomainError("Inventory movement would make the stock balance invalid", 409)
    balance.on_hand = next_on_hand
    balance.stock_value = next_stock_value
    movement = InventoryMovement(
        shop_id=shop_id,
        item_id=item_id,
        source_type=source_type,
        source_id=source_id,
        source_line_id=source_line_id,
        kind=kind,
        quantity_delta=quantity_delta,
        value_delta=value_delta,
        reverses_movement_id=reverses_movement_id,
    )
    session.add(movement)
    session.flush()
    return movement


def list_inventory(
    session: Session, shop_id: int, *, q: str | None, limit: int, offset: int
) -> list[dict]:
    require_shop(session, shop_id)
    statement = (
        select(Item, Unit, InventoryBalance)
        .join(Unit, (Unit.shop_id == Item.shop_id) & (Unit.id == Item.unit_id))
        .outerjoin(
            InventoryBalance,
            (InventoryBalance.shop_id == Item.shop_id)
            & (InventoryBalance.item_id == Item.id),
        )
        .where(Item.shop_id == shop_id, Item.deleted_at.is_(None))
    )
    if q and q.strip():
        token = f"%{q.strip()}%"
        statement = statement.where(Item.name.ilike(token) | Item.sku.ilike(token))
    rows = session.execute(
        statement.order_by(Item.name, Item.id).limit(limit).offset(offset)
    ).all()
    moved_item_ids = set(session.scalars(
        select(InventoryMovement.item_id).where(InventoryMovement.shop_id == shop_id)
    ).all())
    result = []
    for item, unit, balance in rows:
        on_hand = balance.on_hand if balance is not None else Decimal(0)
        stock_value = balance.stock_value if balance is not None else Decimal(0)
        result.append({
            "id": item.id,
            "item_id": item.id,
            "name": item.name,
            "sku": item.sku,
            "unit_id": item.unit_id,
            "unit_name": unit.name,
            "unit_abbreviation": unit.abbreviation,
            "on_hand": format(on_hand, "f"),
            "available": format(on_hand, "f"),
            "stock_value": format(stock_value, "f"),
            "average_unit_cost": format(
                (stock_value / on_hand).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                if on_hand else Decimal(0),
                "f",
            ),
            "opening_balance_allowed": item.id not in moved_item_ids,
        })
    return result


def set_opening_balances(
    session: Session, shop_id: int, payload: InventoryOpeningInput
) -> int:
    require_shop(session, shop_id)
    item_ids = [line.item_id for line in payload.lines]
    if len(item_ids) != len(set(item_ids)):
        raise DomainError("An item may appear only once in opening stock", 422)
    for line in sorted(payload.lines, key=lambda entry: entry.item_id):
        item = session.scalar(
            select(Item)
            .where(
                Item.shop_id == shop_id,
                Item.id == line.item_id,
                Item.deleted_at.is_(None),
            )
            .with_for_update()
        )
        if item is None:
            raise DomainError("Inventory item not found in this shop", 404)
        existing_movement = session.scalar(
            select(InventoryMovement.id).where(
                InventoryMovement.shop_id == shop_id,
                InventoryMovement.item_id == line.item_id,
            ).limit(1)
        )
        if existing_movement is not None:
            raise DomainError(
                "Opening stock can only be entered before an item has stock activity", 409
            )
        _post_inventory_movement(
            session,
            shop_id=shop_id,
            item_id=line.item_id,
            source_type="OPENING_BALANCE",
            source_id=shop_id,
            source_line_id=line.item_id,
            kind=MovementKind.ADJUSTMENT,
            quantity_delta=line.quantity,
            value_delta=money(line.quantity * line.unit_cost),
        )
        value_amount = money(line.quantity * line.unit_cost)
        if value_amount:
            post_journal(
                session,
                shop_id=shop_id,
                source_type="INVENTORY_OPENING",
                source_id=line.item_id,
                entry_date=date.today(),
                lines=[
                    PostingLine(
                        account_id=_system_account(session, shop_id, "INVENTORY").id,
                        debit=value_amount,
                        memo="Opening inventory value",
                    ),
                    PostingLine(
                        account_id=_system_account(
                            session, shop_id, "OPENING_BALANCE_EQUITY"
                        ).id,
                        credit=value_amount,
                        memo="Opening stock offset",
                    ),
                ],
                memo=f"Opening stock for item {line.item_id}",
            )
    return len(payload.lines)


def _bill_inventory_costs(bill: Bill, bill_items: list[BillItem]) -> dict[int, Decimal]:
    costs: dict[int, Decimal] = {}
    allocated_discount = Decimal("0.00")
    cumulative_base = Decimal("0.00")
    for index, bill_item in enumerate(bill_items):
        if bill.discount_amount and bill.sub_total:
            cumulative_base += bill_item.line_amount
            cumulative_discount = money(
                bill.discount_amount * cumulative_base / bill.sub_total
            )
            discount_share = (
                bill.discount_amount - allocated_discount
                if index == len(bill_items) - 1
                else cumulative_discount - allocated_discount
            )
            allocated_discount += discount_share
        else:
            discount_share = Decimal("0.00")
        costs[bill_item.id] = max(Decimal("0.00"), bill_item.line_amount - discount_share)
    return costs


def receive_bill_inventory(
    session: Session,
    shop_id: int,
    bill_id: int,
    payload: BillInventoryReceiptInput,
) -> BillInventoryReceipt:
    bill = session.scalar(
        select(Bill).where(Bill.shop_id == shop_id, Bill.id == bill_id).with_for_update()
    )
    if bill is None:
        raise DomainError("Bill not found", 404)
    if bill.status in (BillStatus.DRAFT, BillStatus.VOID):
        raise DomainError("Only an open bill can be received into inventory", 409)
    if bill.purchase_order_id is not None:
        raise DomainError(
            "Receive stock for PO-linked bills through the purchase-order receipt",
            409,
        )
    requested_ids = [line.bill_item_id for line in payload.lines]
    if len(requested_ids) != len(set(requested_ids)):
        raise DomainError("A bill item may appear only once in a receipt", 422)
    bill_item_rows = session.scalars(
        select(BillItem)
        .where(BillItem.shop_id == shop_id, BillItem.bill_id == bill_id)
        .order_by(BillItem.id)
        .with_for_update()
    ).all()
    bill_items = {item.id: item for item in bill_item_rows}
    line_costs = _bill_inventory_costs(bill, bill_item_rows)
    receipt_values: dict[int, tuple[Decimal, Decimal, Decimal]] = {}
    if any(bill_item_id not in bill_items for bill_item_id in requested_ids):
        raise DomainError("A receipt line does not belong to this bill", 422)

    for line in payload.lines:
        bill_item = bill_items[line.bill_item_id]
        if bill_item.item_id is None:
            raise DomainError("Only bill lines linked to catalog items can be received", 422)
        already_received, already_value = session.execute(
            select(
                func.coalesce(func.sum(BillInventoryReceiptItem.quantity_received), 0),
                func.coalesce(func.sum(BillInventoryReceiptItem.value_amount), 0),
            )
            .join(
                BillInventoryReceipt,
                (BillInventoryReceipt.shop_id == BillInventoryReceiptItem.shop_id)
                & (BillInventoryReceipt.id == BillInventoryReceiptItem.receipt_id),
            )
            .where(
                BillInventoryReceiptItem.shop_id == shop_id,
                BillInventoryReceiptItem.bill_item_id == bill_item.id,
                BillInventoryReceipt.voided_at.is_(None),
            )
        ).one()
        remaining_quantity = bill_item.quantity - Decimal(already_received or 0)
        remaining_value = line_costs[bill_item.id] - Decimal(already_value or 0)
        if line.quantity_received > remaining_quantity:
            raise DomainError("Receipt quantity exceeds the remaining bill quantity", 409)
        value_amount = (
            remaining_value
            if line.quantity_received == remaining_quantity
            else money(line_costs[bill_item.id] * line.quantity_received / bill_item.quantity)
        )
        if value_amount < 0:
            raise DomainError("Previously received value exceeds the bill line cost", 409)
        unit_cost = (line_costs[bill_item.id] / bill_item.quantity).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        stock_quantity = (
            line.quantity_received * bill_item.purchase_conversion_factor
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if stock_quantity <= 0:
            raise DomainError(
                "Received quantity rounds to zero at two-decimal precision", 422
            )
        receipt_values[bill_item.id] = (unit_cost, value_amount, stock_quantity)

    receipt = BillInventoryReceipt(
        shop_id=shop_id,
        bill_id=bill_id,
        receipt_number=next_document_number(session, shop_id, "IR"),
        receipt_date=payload.receipt_date,
    )
    session.add(receipt)
    session.flush()
    receipt_items = [
        BillInventoryReceiptItem(
            shop_id=shop_id,
            receipt_id=receipt.id,
            bill_item_id=line.bill_item_id,
            item_id=bill_items[line.bill_item_id].item_id,
            quantity_received=line.quantity_received,
            unit_cost=receipt_values[line.bill_item_id][0],
            value_amount=receipt_values[line.bill_item_id][1],
        )
        for line in payload.lines
    ]
    session.add_all(receipt_items)
    session.flush()
    for line in receipt_items:
        _post_inventory_movement(
            session,
            shop_id=shop_id,
            item_id=line.item_id,
            source_type="BILL_RECEIPT",
            source_id=receipt.id,
            source_line_id=line.id,
            kind=MovementKind.RECEIPT,
            quantity_delta=receipt_values[line.bill_item_id][2],
            value_delta=line.value_amount,
        )
    inventory_value = sum(
        (line.value_amount for line in receipt_items), Decimal("0.00")
    )
    if inventory_value:
        credit_by_account: dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))
        for line in receipt_items:
            credit_by_account[bill_items[line.bill_item_id].account_id] += line.value_amount
        receipt.journal_entry_id = post_journal(
            session,
            shop_id=shop_id,
            source_type="BILL_INVENTORY_RECEIPT",
            source_id=receipt.id,
            entry_date=payload.receipt_date,
            lines=[
                PostingLine(
                    account_id=_system_account(session, shop_id, "INVENTORY").id,
                    debit=inventory_value,
                    memo="Received stock",
                ),
                *[
                    PostingLine(
                        account_id=account_id,
                        credit=amount,
                        memo="Capitalize received bill items",
                    )
                    for account_id, amount in credit_by_account.items()
                    if amount
                ],
            ],
            memo=f"Inventory receipt {receipt.receipt_number}",
        ).id
    return receipt


def void_bill_inventory_receipt(
    session: Session, shop_id: int, receipt_id: int
) -> BillInventoryReceipt:
    receipt = session.scalar(
        select(BillInventoryReceipt).where(
            BillInventoryReceipt.shop_id == shop_id,
            BillInventoryReceipt.id == receipt_id,
        ).with_for_update()
    )
    if receipt is None:
        raise DomainError("Inventory receipt not found", 404)
    if receipt.voided_at is not None:
        raise DomainError("Inventory receipt is already voided", 409)
    movements = session.scalars(
        select(InventoryMovement).where(
            InventoryMovement.shop_id == shop_id,
            InventoryMovement.source_type == "BILL_RECEIPT",
            InventoryMovement.source_id == receipt.id,
            InventoryMovement.kind == MovementKind.RECEIPT,
        ).order_by(InventoryMovement.id).with_for_update()
    ).all()
    if not movements:
        raise DomainError("Inventory receipt movements are missing", 409)
    for movement in movements:
        _post_inventory_movement(
            session,
            shop_id=shop_id,
            item_id=movement.item_id,
            source_type="BILL_RECEIPT",
            source_id=receipt.id,
            source_line_id=movement.source_line_id,
            kind=MovementKind.REVERSAL,
            quantity_delta=-movement.quantity_delta,
            value_delta=-movement.value_delta,
            reverses_movement_id=movement.id,
        )
    if receipt.journal_entry_id is not None:
        journal_entry = session.scalar(
            select(JournalEntry).where(
                JournalEntry.shop_id == shop_id,
                JournalEntry.id == receipt.journal_entry_id,
            )
        )
        if journal_entry is None:
            raise DomainError("Inventory receipt journal entry is missing", 409)
        reverse_journal(
            session,
            journal_entry,
            entry_date=date.today(),
            memo=f"Void inventory receipt {receipt.receipt_number}",
        )
    receipt.voided_at = datetime.now(timezone.utc)
    session.flush()
    return receipt


def list_inventory_actions(
    session: Session, shop_id: int, *, limit: int, offset: int
) -> list[InventoryAction]:
    require_shop(session, shop_id)
    return session.scalars(
        select(InventoryAction)
        .where(InventoryAction.shop_id == shop_id)
        .order_by(InventoryAction.action_date.desc(), InventoryAction.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()


def create_inventory_action(
    session: Session, shop_id: int, payload: InventoryActionInput
) -> InventoryAction:
    require_shop(session, shop_id)
    action = InventoryAction(
        shop_id=shop_id,
        action_number=next_document_number(session, shop_id, "STOCK_ACTION"),
        action_type=payload.action_type,
        action_date=payload.action_date,
        reason=payload.reason,
        adjustment_direction=payload.adjustment_direction,
        reason_code=payload.reason_code,
    )
    session.add(action)
    session.flush()
    inventory_account_id = _system_account(session, shop_id, "INVENTORY").id
    total_value = Decimal("0.00")
    manual_value_by_account: dict[int, Decimal] = defaultdict(Decimal)

    for line in sorted(payload.lines, key=lambda entry: entry.item_id):
        item = session.scalar(
            select(Item)
            .where(
                Item.shop_id == shop_id,
                Item.id == line.item_id,
                Item.deleted_at.is_(None),
            )
            .with_for_update()
        )
        if item is None:
            raise DomainError("Inventory item not found in this shop", 404)
        balance = session.scalar(
            select(InventoryBalance)
            .where(
                InventoryBalance.shop_id == shop_id,
                InventoryBalance.item_id == item.id,
            )
            .with_for_update()
        )
        on_hand = balance.on_hand if balance is not None else Decimal("0.00")
        stock_value = balance.stock_value if balance is not None else Decimal("0.00")

        quantity_delta = Decimal("0.00")
        unit_cost = Decimal("0.00")
        value_amount = Decimal("0.00")
        if payload.action_type == InventoryActionType.MANUAL_RECEIPT:
            unit_cost = line.unit_cost or Decimal("0.00")
            value_amount = money(line.quantity * unit_cost)
            quantity_delta = line.quantity
            purchase_account_id = item.purchase_account_id or _system_account(
                session, shop_id, "PURCHASES"
            ).id
            manual_value_by_account[purchase_account_id] += value_amount
        elif payload.action_type == InventoryActionType.STOCK_ADJUSTMENT:
            if payload.adjustment_direction == InventoryAdjustmentDirection.INCREASE:
                if on_hand > 0:
                    if line.unit_cost is not None:
                        raise DomainError(
                            "Unit cost is not used when increasing existing stock",
                            422,
                        )
                    unit_cost = (stock_value / on_hand).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                elif line.unit_cost is not None:
                    unit_cost = line.unit_cost
                elif item.cost_price is not None:
                    unit_cost = (
                        item.cost_price / item.purchase_conversion_factor
                    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                else:
                    raise DomainError(
                        "A unit cost is required to increase stock when no cost is available",
                        422,
                    )
                quantity_delta = line.quantity
                value_amount = money(line.quantity * unit_cost)
            else:
                if line.quantity > on_hand:
                    raise DomainError("Stock adjustment quantity exceeds on-hand stock", 409)
                if on_hand <= 0:
                    raise DomainError("No stock is available to decrease", 409)
                quantity_delta = -line.quantity
                value_amount = (
                    stock_value
                    if line.quantity == on_hand
                    else money(stock_value * line.quantity / on_hand)
                )
                if value_amount > 0:
                    unit_cost = (value_amount / line.quantity).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )

        action_item = InventoryActionItem(
            shop_id=shop_id,
            action_id=action.id,
            item_id=item.id,
            quantity=line.quantity,
            unit_cost=unit_cost,
            value_amount=value_amount,
        )
        session.add(action_item)
        session.flush()
        total_value += value_amount
        _post_inventory_movement(
            session,
            shop_id=shop_id,
            item_id=item.id,
            source_type="INVENTORY_ACTION",
            source_id=action.id,
            source_line_id=action_item.id,
            kind=MovementKind.ADJUSTMENT,
            quantity_delta=quantity_delta,
            value_delta=(
                value_amount
                if payload.action_type == InventoryActionType.MANUAL_RECEIPT
                else value_amount
                if payload.adjustment_direction == InventoryAdjustmentDirection.INCREASE
                else -value_amount
            ),
        )

    if total_value:
        if payload.action_type == InventoryActionType.MANUAL_RECEIPT:
            journal_lines = [
                PostingLine(
                    account_id=inventory_account_id,
                    debit=total_value,
                    memo="Manual stock addition",
                ),
                *[
                    PostingLine(
                        account_id=account_id,
                        credit=amount,
                        memo="Manual stock addition to purchase account",
                    )
                    for account_id, amount in sorted(manual_value_by_account.items())
                    if amount
                ],
            ]
        elif (
            payload.action_type == InventoryActionType.STOCK_ADJUSTMENT
            and payload.adjustment_direction == InventoryAdjustmentDirection.DECREASE
        ):
            journal_lines = [
                PostingLine(
                    account_id=_system_account(session, shop_id, "INVENTORY_LOSS").id,
                    debit=total_value,
                    memo="Inventory loss / damaged goods",
                ),
                PostingLine(
                    account_id=inventory_account_id,
                    credit=total_value,
                    memo="Write off inventory",
                ),
            ]
        elif payload.action_type == InventoryActionType.STOCK_ADJUSTMENT:
            journal_lines = [
                PostingLine(
                    account_id=inventory_account_id,
                    debit=total_value,
                    memo="Stock increase adjustment",
                ),
                PostingLine(
                    account_id=_system_account(
                        session, shop_id, "INVENTORY_ADJUSTMENT_GAIN"
                    ).id,
                    credit=total_value,
                    memo="Inventory adjustment gain",
                ),
            ]
        else:
            journal_lines = []
        if journal_lines:
            action.journal_entry_id = post_journal(
                session,
                shop_id=shop_id,
                source_type=f"INVENTORY_{payload.action_type.value}",
                source_id=action.id,
                entry_date=payload.action_date,
                lines=journal_lines,
                memo=f"{payload.action_type.value.replace('_', ' ').title()} {action.action_number}",
            ).id
    session.flush()
    return action


def void_inventory_action(
    session: Session, shop_id: int, action_id: int
) -> InventoryAction:
    action = session.scalar(
        select(InventoryAction)
        .where(InventoryAction.shop_id == shop_id, InventoryAction.id == action_id)
        .with_for_update()
    )
    if action is None:
        raise DomainError("Inventory action not found", 404)
    if action.voided_at is not None:
        raise DomainError("Inventory action is already voided", 409)
    movements = session.scalars(
        select(InventoryMovement)
        .where(
            InventoryMovement.shop_id == shop_id,
            InventoryMovement.source_type == "INVENTORY_ACTION",
            InventoryMovement.source_id == action.id,
            InventoryMovement.kind == MovementKind.ADJUSTMENT,
        )
        .order_by(InventoryMovement.id)
        .with_for_update()
    ).all()
    if not movements:
        raise DomainError("Inventory action movements are missing", 409)
    for movement in movements:
        _post_inventory_movement(
            session,
            shop_id=shop_id,
            item_id=movement.item_id,
            source_type="INVENTORY_ACTION",
            source_id=action.id,
            source_line_id=movement.source_line_id,
            kind=MovementKind.REVERSAL,
            quantity_delta=-movement.quantity_delta,
            value_delta=-movement.value_delta,
            reverses_movement_id=movement.id,
        )
    if action.journal_entry_id is not None:
        journal_entry = session.scalar(
            select(JournalEntry).where(
                JournalEntry.shop_id == shop_id,
                JournalEntry.id == action.journal_entry_id,
            )
        )
        if journal_entry is None:
            raise DomainError("Inventory action journal entry is missing", 409)
        reverse_journal(
            session,
            journal_entry,
            entry_date=date.today(),
            memo=f"Void inventory action {action.action_number}",
        )
    action.voided_at = datetime.now(timezone.utc)
    session.flush()
    return action


def void_bill_inventory_receipts(session: Session, bill: Bill) -> None:
    receipts = session.scalars(
        select(BillInventoryReceipt).where(
            BillInventoryReceipt.shop_id == bill.shop_id,
            BillInventoryReceipt.bill_id == bill.id,
            BillInventoryReceipt.voided_at.is_(None),
        ).order_by(BillInventoryReceipt.id).with_for_update()
    ).all()
    for receipt in receipts:
        void_bill_inventory_receipt(session, bill.shop_id, receipt.id)
