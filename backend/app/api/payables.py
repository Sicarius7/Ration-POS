from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.utils import model_dict
from app.core.database import get_db
from app.models import (
    Bill,
    BillCreditAllocation,
    BillItem,
    BillStatus,
    PaymentMade,
    PaymentStatus,
    VendorCredit,
    VendorCreditItem,
    VendorCreditStatus,
)
from app.schemas import (
    BillInput,
    BillSettlementInput,
    BillUpdateSettlementInput,
    PaymentInput,
    VendorCreditInput,
)
from app.services.common import DomainError, require_shop
from app.services.payables import (
    apply_credit_to_bill,
    create_bill,
    create_payment,
    create_vendor_credit,
    list_open_vendor_credits,
    open_bill,
    open_vendor_credit,
    post_payment,
    update_bill,
    update_payment,
    update_vendor_credit,
    void_bill,
    void_payment,
    void_vendor_credit,
)

router = APIRouter()


def _bill_response(session: Session, bill: Bill) -> dict:
    result = model_dict(bill)
    result["lines"] = [
        model_dict(line)
        for line in session.scalars(
            select(BillItem).where(
                BillItem.shop_id == bill.shop_id, BillItem.bill_id == bill.id
            ).order_by(BillItem.id)
        ).all()
    ]
    result["credit_allocations"] = [
        model_dict(row)
        for row in session.scalars(
            select(BillCreditAllocation).where(
                BillCreditAllocation.shop_id == bill.shop_id,
                BillCreditAllocation.bill_id == bill.id,
            ).order_by(BillCreditAllocation.id)
        ).all()
    ]
    result["payments"] = [
        model_dict(row)
        for row in session.scalars(
            select(PaymentMade).where(
                PaymentMade.shop_id == bill.shop_id,
                PaymentMade.bill_id == bill.id,
            ).order_by(PaymentMade.id)
        ).all()
    ]
    return result


def _payment_response(session: Session, payment: PaymentMade) -> dict:
    return model_dict(payment)


def _credit_response(session: Session, credit: VendorCredit) -> dict:
    result = model_dict(credit)
    result["lines"] = [
        model_dict(line)
        for line in session.scalars(
            select(VendorCreditItem).where(
                VendorCreditItem.shop_id == credit.shop_id,
                VendorCreditItem.vendor_credit_id == credit.id,
            ).order_by(VendorCreditItem.id)
        ).all()
    ]
    return result


@router.post("/shops/{shop_id}/bills", status_code=201)
def create_bill_endpoint(
    shop_id: int, payload: BillInput, session: Session = Depends(get_db)
):
    with session.begin():
        bill = create_bill(session, shop_id, payload)
        response = _bill_response(session, bill)
    return response


@router.get("/shops/{shop_id}/bills")
def list_bills(
    shop_id: int,
    vendor_id: int | None = None,
    status: BillStatus | None = None,
    q: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
):
    require_shop(session, shop_id)
    statement = select(Bill).where(Bill.shop_id == shop_id)
    if vendor_id is not None:
        statement = statement.where(Bill.vendor_id == vendor_id)
    if status is not None:
        statement = statement.where(Bill.status == status)
    if q:
        statement = statement.where(Bill.bill_number.ilike(f"%{q.strip()}%"))
    rows = session.scalars(
        statement.order_by(Bill.id.desc()).limit(limit).offset(offset)
    ).all()
    return [_bill_response(session, bill) for bill in rows]


@router.get("/shops/{shop_id}/bills/{bill_id}")
def get_bill(shop_id: int, bill_id: int, session: Session = Depends(get_db)):
    bill = session.scalar(
        select(Bill).where(Bill.shop_id == shop_id, Bill.id == bill_id)
    )
    if bill is None:
        raise DomainError("Bill not found", 404)
    return _bill_response(session, bill)


@router.put("/shops/{shop_id}/bills/{bill_id}")
def update_bill_endpoint(
    shop_id: int,
    bill_id: int,
    payload: BillInput,
    session: Session = Depends(get_db),
):
    with session.begin():
        bill = update_bill(session, shop_id, bill_id, payload)
        response = _bill_response(session, bill)
    return response


@router.post("/shops/{shop_id}/bills/{bill_id}/open")
def open_bill_endpoint(
    shop_id: int,
    bill_id: int,
    settlement: BillSettlementInput | None = None,
    session: Session = Depends(get_db),
):
    with session.begin():
        bill = open_bill(session, shop_id, bill_id, settlement)
        response = _bill_response(session, bill)
    return response


@router.post("/shops/{shop_id}/bills/{bill_id}/settlements")
def settle_bill_endpoint(
    shop_id: int,
    bill_id: int,
    payload: BillUpdateSettlementInput,
    session: Session = Depends(get_db),
):
    if (payload.payment is None) == (payload.credit_allocation is None):
        raise DomainError("Provide exactly one payment or vendor-credit allocation", 422)
    with session.begin():
        if payload.payment is not None:
            if payload.payment.bill_id != bill_id:
                raise DomainError("Payment bill_id must match the URL", 422)
            payment = create_payment(session, shop_id, payload.payment)
            session.add(payment)
            session.flush()
            payment = post_payment(session, shop_id, payment.id)
            result = _payment_response(session, payment)
        else:
            allocation = apply_credit_to_bill(
                session, shop_id, bill_id, payload.credit_allocation
            )
            result = model_dict(allocation)
    return result


@router.post("/shops/{shop_id}/bills/{bill_id}/void")
def void_bill_endpoint(shop_id: int, bill_id: int, session: Session = Depends(get_db)):
    with session.begin():
        bill = void_bill(session, shop_id, bill_id)
        response = _bill_response(session, bill)
    return response


@router.post("/shops/{shop_id}/payments-made", status_code=201)
def create_payment_endpoint(
    shop_id: int, payload: PaymentInput, session: Session = Depends(get_db)
):
    with session.begin():
        payment = create_payment(session, shop_id, payload)
        session.add(payment)
        session.flush()
        response = _payment_response(session, payment)
    return response


@router.get("/shops/{shop_id}/payments-made")
def list_payments(
    shop_id: int,
    bill_id: int | None = None,
    status: PaymentStatus | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
):
    require_shop(session, shop_id)
    statement = select(PaymentMade).where(PaymentMade.shop_id == shop_id)
    if bill_id is not None:
        statement = statement.where(PaymentMade.bill_id == bill_id)
    if status is not None:
        statement = statement.where(PaymentMade.status == status)
    rows = session.scalars(
        statement.order_by(PaymentMade.id.desc()).limit(limit).offset(offset)
    ).all()
    return [_payment_response(session, payment) for payment in rows]


@router.get("/shops/{shop_id}/payments-made/{payment_id}")
def get_payment(shop_id: int, payment_id: int, session: Session = Depends(get_db)):
    payment = session.scalar(
        select(PaymentMade).where(
            PaymentMade.shop_id == shop_id, PaymentMade.id == payment_id
        )
    )
    if payment is None:
        raise DomainError("Payment not found", 404)
    return _payment_response(session, payment)


@router.put("/shops/{shop_id}/payments-made/{payment_id}")
def update_payment_endpoint(
    shop_id: int,
    payment_id: int,
    payload: PaymentInput,
    session: Session = Depends(get_db),
):
    with session.begin():
        payment = update_payment(session, shop_id, payment_id, payload)
        response = _payment_response(session, payment)
    return response


@router.post("/shops/{shop_id}/payments-made/{payment_id}/paid")
def pay_payment_endpoint(
    shop_id: int, payment_id: int, session: Session = Depends(get_db)
):
    with session.begin():
        payment = post_payment(session, shop_id, payment_id)
        response = _payment_response(session, payment)
    return response


@router.post("/shops/{shop_id}/payments-made/{payment_id}/void")
def void_payment_endpoint(
    shop_id: int, payment_id: int, session: Session = Depends(get_db)
):
    with session.begin():
        payment = void_payment(session, shop_id, payment_id)
        response = _payment_response(session, payment)
    return response


@router.post("/shops/{shop_id}/vendor-credits", status_code=201)
def create_credit_endpoint(
    shop_id: int, payload: VendorCreditInput, session: Session = Depends(get_db)
):
    with session.begin():
        credit = create_vendor_credit(session, shop_id, payload)
        response = _credit_response(session, credit)
    return response


@router.get("/shops/{shop_id}/vendor-credits")
def list_credits(
    shop_id: int,
    vendor_id: int | None = None,
    status: VendorCreditStatus | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
):
    require_shop(session, shop_id)
    statement = select(VendorCredit).where(VendorCredit.shop_id == shop_id)
    if vendor_id is not None:
        statement = statement.where(VendorCredit.vendor_id == vendor_id)
    if status is not None:
        statement = statement.where(VendorCredit.status == status)
    rows = session.scalars(
        statement.order_by(VendorCredit.id.desc()).limit(limit).offset(offset)
    ).all()
    return [_credit_response(session, credit) for credit in rows]


@router.get("/shops/{shop_id}/vendor-credits/available/{vendor_id}")
def available_credits(
    shop_id: int, vendor_id: int, session: Session = Depends(get_db)
):
    require_shop(session, shop_id)
    return [
        _credit_response(session, credit)
        for credit in list_open_vendor_credits(session, shop_id, vendor_id)
    ]


@router.get("/shops/{shop_id}/vendor-credits/{credit_id}")
def get_credit(shop_id: int, credit_id: int, session: Session = Depends(get_db)):
    credit = session.scalar(
        select(VendorCredit).where(
            VendorCredit.shop_id == shop_id, VendorCredit.id == credit_id
        )
    )
    if credit is None:
        raise DomainError("Vendor credit not found", 404)
    return _credit_response(session, credit)


@router.put("/shops/{shop_id}/vendor-credits/{credit_id}")
def update_credit_endpoint(
    shop_id: int,
    credit_id: int,
    payload: VendorCreditInput,
    session: Session = Depends(get_db),
):
    with session.begin():
        credit = update_vendor_credit(session, shop_id, credit_id, payload)
        response = _credit_response(session, credit)
    return response


@router.post("/shops/{shop_id}/vendor-credits/{credit_id}/open")
def open_credit_endpoint(
    shop_id: int, credit_id: int, session: Session = Depends(get_db)
):
    with session.begin():
        credit = open_vendor_credit(session, shop_id, credit_id)
        response = _credit_response(session, credit)
    return response


@router.post("/shops/{shop_id}/vendor-credits/{credit_id}/void")
def void_credit_endpoint(
    shop_id: int, credit_id: int, session: Session = Depends(get_db)
):
    with session.begin():
        credit = void_vendor_credit(session, shop_id, credit_id)
        response = _credit_response(session, credit)
    return response
