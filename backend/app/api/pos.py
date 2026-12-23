from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.utils import model_dict
from app.core.database import get_db
from app.models import (
    InventoryBalance,
    Item,
    POSPayment,
    POSReturn,
    POSReturnItem,
    POSSale,
    POSSaleItem,
    Unit,
)
from app.schemas import (
    POSPaymentInput,
    POSReturnInput,
    POSUnlinkedReturnInput,
    POSSaleCompleteInput,
    POSSaleInput,
)
from app.services.common import DomainError, require_shop
from app.services.pos import (
    add_pos_payment,
    complete_pos_sale,
    create_pos_return,
    create_pos_sale,
    create_pos_return_without_sale,
    list_pos_items,
    update_pos_sale,
)

router = APIRouter()


def _return_response(session: Session, record: POSReturn) -> dict:
    result = model_dict(record)
    if record.sale_id is not None:
        result["sale_number"] = session.scalar(
            select(POSSale.sale_number).where(
                POSSale.shop_id == record.shop_id,
                POSSale.id == record.sale_id,
            )
        )
    rows = session.execute(
        select(POSReturnItem, Item.name, Item.sku, Unit.abbreviation)
        .join(Item, (Item.shop_id == POSReturnItem.shop_id) & (Item.id == POSReturnItem.item_id))
        .join(Unit, (Unit.shop_id == Item.shop_id) & (Unit.id == Item.unit_id))
        .where(
            POSReturnItem.shop_id == record.shop_id,
            POSReturnItem.return_id == record.id,
        )
        .order_by(POSReturnItem.id)
    ).all()
    result["lines"] = [
        {**model_dict(line), "name": name, "sku": sku, "unit_abbreviation": unit}
        for line, name, sku, unit in rows
    ]
    return result


def _sale_response(session: Session, sale: POSSale) -> dict:
    result = model_dict(sale)
    lines = session.execute(
        select(
            POSSaleItem,
            Item.name,
            Item.sku,
            Item.is_returnable,
            Unit.abbreviation,
            InventoryBalance.on_hand,
        )
        .join(Item, (Item.shop_id == POSSaleItem.shop_id) & (Item.id == POSSaleItem.item_id))
        .join(Unit, (Unit.shop_id == Item.shop_id) & (Unit.id == Item.unit_id))
        .outerjoin(
            InventoryBalance,
            (InventoryBalance.shop_id == Item.shop_id)
            & (InventoryBalance.item_id == Item.id),
        )
        .where(POSSaleItem.shop_id == sale.shop_id, POSSaleItem.sale_id == sale.id)
        .order_by(POSSaleItem.id)
    ).all()
    returned = dict(
        session.execute(
            select(POSReturnItem.sale_item_id, func.sum(POSReturnItem.quantity))
            .join(
                POSReturn,
                (POSReturn.shop_id == POSReturnItem.shop_id)
                & (POSReturn.id == POSReturnItem.return_id),
            )
            .where(POSReturn.shop_id == sale.shop_id, POSReturn.sale_id == sale.id)
            .group_by(POSReturnItem.sale_item_id)
        ).all()
    )
    result["lines"] = [
        {
            **model_dict(line),
            "name": name,
            "sku": sku,
            "is_returnable": is_returnable,
            "unit_abbreviation": unit,
            "available": format(on_hand or 0, "f"),
            "returned_quantity": format(returned.get(line.id, 0), "f"),
        }
        for line, name, sku, is_returnable, unit, on_hand in lines
    ]
    result["payments"] = [
        model_dict(payment)
        for payment in session.scalars(
            select(POSPayment)
            .where(POSPayment.shop_id == sale.shop_id, POSPayment.sale_id == sale.id)
            .order_by(POSPayment.id)
        ).all()
    ]
    result["returns"] = [
        _return_response(session, record)
        for record in session.scalars(
            select(POSReturn)
            .where(POSReturn.shop_id == sale.shop_id, POSReturn.sale_id == sale.id)
            .order_by(POSReturn.id.desc())
        ).all()
    ]
    return result


@router.get("/shops/{shop_id}/pos/returns")
def get_pos_returns(shop_id: int, session: Session = Depends(get_db)):
    require_shop(session, shop_id)
    returns = session.scalars(
        select(POSReturn)
        .where(POSReturn.shop_id == shop_id, POSReturn.sale_id.is_(None))
        .order_by(POSReturn.id.desc())
    ).all()
    return [_return_response(session, record) for record in returns]


@router.get("/shops/{shop_id}/pos/items")
def get_pos_items(
    shop_id: int,
    q: str | None = None,
    limit: int = Query(default=30, ge=1, le=100),
    session: Session = Depends(get_db),
):
    return list_pos_items(session, shop_id, q=q, limit=limit)


@router.get("/shops/{shop_id}/pos/sales")
def get_pos_sales(
    shop_id: int,
    limit: int = Query(default=100, ge=1, le=200),
    session: Session = Depends(get_db),
):
    require_shop(session, shop_id)
    sales = session.scalars(
        select(POSSale)
        .where(POSSale.shop_id == shop_id)
        .order_by(POSSale.id.desc())
        .limit(limit)
    ).all()
    return [_sale_response(session, sale) for sale in sales]


@router.get("/shops/{shop_id}/pos/sales/{sale_id}")
def get_pos_sale(shop_id: int, sale_id: int, session: Session = Depends(get_db)):
    sale = session.scalar(
        select(POSSale).where(POSSale.shop_id == shop_id, POSSale.id == sale_id)
    )
    if sale is None:
        raise DomainError("POS sale not found", 404)
    return _sale_response(session, sale)


@router.post("/shops/{shop_id}/pos/sales", status_code=201)
def post_pos_sale(
    shop_id: int, payload: POSSaleInput, session: Session = Depends(get_db)
):
    with session.begin():
        sale = create_pos_sale(session, shop_id, payload)
        result = _sale_response(session, sale)
    return result


@router.put("/shops/{shop_id}/pos/sales/{sale_id}")
def put_pos_sale(
    shop_id: int,
    sale_id: int,
    payload: POSSaleInput,
    session: Session = Depends(get_db),
):
    with session.begin():
        sale = update_pos_sale(session, shop_id, sale_id, payload)
        result = _sale_response(session, sale)
    return result


@router.post("/shops/{shop_id}/pos/sales/{sale_id}/complete")
def post_pos_sale_complete(
    shop_id: int,
    sale_id: int,
    payload: POSSaleCompleteInput,
    session: Session = Depends(get_db),
):
    with session.begin():
        sale = complete_pos_sale(session, shop_id, sale_id, payload)
        result = _sale_response(session, sale)
    return result


@router.post("/shops/{shop_id}/pos/sales/{sale_id}/payments")
def post_pos_sale_payment(
    shop_id: int,
    sale_id: int,
    payload: POSPaymentInput,
    session: Session = Depends(get_db),
):
    with session.begin():
        sale = add_pos_payment(session, shop_id, sale_id, payload)
        result = _sale_response(session, sale)
    return result


@router.post("/shops/{shop_id}/pos/sales/{sale_id}/returns", status_code=201)
def post_pos_return(
    shop_id: int,
    sale_id: int,
    payload: POSReturnInput,
    session: Session = Depends(get_db),
):
    with session.begin():
        record = create_pos_return(session, shop_id, sale_id, payload)
        result = _return_response(session, record)
    return result


@router.post("/shops/{shop_id}/pos/returns", status_code=201)
def post_pos_return_without_sale(
    shop_id: int,
    payload: POSUnlinkedReturnInput,
    session: Session = Depends(get_db),
):
    with session.begin():
        record = create_pos_return_without_sale(session, shop_id, payload)
        result = _return_response(session, record)
    return result
