from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.utils import model_dict
from app.core.database import get_db
from app.models import (
    BillInventoryReceipt,
    BillInventoryReceiptItem,
    InventoryAction,
    InventoryActionItem,
)
from app.schemas import BillInventoryReceiptInput, InventoryActionInput, InventoryOpeningInput
from app.services.audit import record_audit_log
from app.services.inventory import (
    create_inventory_action,
    list_inventory,
    list_inventory_actions,
    receive_bill_inventory,
    set_opening_balances,
    void_inventory_action,
    void_bill_inventory_receipt,
)

router = APIRouter()


def _receipt_response(session: Session, receipt: BillInventoryReceipt) -> dict:
    result = model_dict(receipt)
    result["lines"] = [
        model_dict(line)
        for line in session.scalars(
            select(BillInventoryReceiptItem).where(
                BillInventoryReceiptItem.shop_id == receipt.shop_id,
                BillInventoryReceiptItem.receipt_id == receipt.id,
            ).order_by(BillInventoryReceiptItem.id)
        ).all()
    ]
    return result


def _action_response(session: Session, action: InventoryAction) -> dict:
    result = model_dict(action)
    result["lines"] = [
        model_dict(line)
        for line in session.scalars(
            select(InventoryActionItem).where(
                InventoryActionItem.shop_id == action.shop_id,
                InventoryActionItem.action_id == action.id,
            ).order_by(InventoryActionItem.id)
        ).all()
    ]
    return result


@router.get("/shops/{shop_id}/inventory")
def get_inventory(
    shop_id: int,
    q: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
):
    return list_inventory(session, shop_id, q=q, limit=limit, offset=offset)


@router.get("/shops/{shop_id}/inventory/actions")
def get_inventory_actions(
    shop_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
):
    return [
        _action_response(session, action)
        for action in list_inventory_actions(
            session, shop_id, limit=limit, offset=offset
        )
    ]


@router.post("/shops/{shop_id}/inventory/actions", status_code=201)
def post_inventory_action(
    shop_id: int, payload: InventoryActionInput, session: Session = Depends(get_db)
):
    with session.begin():
        action = create_inventory_action(session, shop_id, payload)
        result = _action_response(session, action)
    return result


@router.post("/shops/{shop_id}/inventory/actions/{action_id}/void")
def void_stock_action(
    shop_id: int, action_id: int, session: Session = Depends(get_db)
):
    with session.begin():
        action = void_inventory_action(session, shop_id, action_id)
        result = _action_response(session, action)
    return result


@router.post("/shops/{shop_id}/inventory/opening-balances", status_code=201)
def create_opening_balances(
    shop_id: int, payload: InventoryOpeningInput, session: Session = Depends(get_db)
):
    with session.begin():
        count = set_opening_balances(session, shop_id, payload)
    return {"items_updated": count}


@router.post(
    "/shops/{shop_id}/bills/{bill_id}/inventory-receipts", status_code=201
)
def create_bill_inventory_receipt(
    shop_id: int,
    bill_id: int,
    payload: BillInventoryReceiptInput,
    session: Session = Depends(get_db),
):
    with session.begin():
        receipt = receive_bill_inventory(session, shop_id, bill_id, payload)
        result = _receipt_response(session, receipt)
        record_audit_log(
            session, shop_id=shop_id, entity_type="BILL_INVENTORY_RECEIPT",
            entity_id=receipt.id, action="CREATED", before=None, after=result,
            parent_entity_type="BILL", parent_entity_id=bill_id,
        )
    return result


@router.post("/shops/{shop_id}/inventory-receipts/{receipt_id}/void")
def void_inventory_receipt(
    shop_id: int, receipt_id: int, session: Session = Depends(get_db)
):
    with session.begin():
        existing = session.scalar(
            select(BillInventoryReceipt).where(
                BillInventoryReceipt.shop_id == shop_id,
                BillInventoryReceipt.id == receipt_id,
            )
        )
        before = _receipt_response(session, existing) if existing else None
        receipt = void_bill_inventory_receipt(session, shop_id, receipt_id)
        result = _receipt_response(session, receipt)
        record_audit_log(
            session, shop_id=shop_id, entity_type="BILL_INVENTORY_RECEIPT",
            entity_id=receipt.id, action="VOIDED", before=before, after=result,
            parent_entity_type="BILL", parent_entity_id=receipt.bill_id,
        )
    return result
