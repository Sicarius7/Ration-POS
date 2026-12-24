from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.utils import model_dict
from app.core.database import get_db
from app.models import (
    Bill,
    BillAdvanceAllocation,
    BillCreditAllocation,
    BillInventoryReceipt,
    BillInventoryReceiptItem,
    BillItem,
    BillStatus,
    PaymentMade,
    PaymentStatus,
    VendorCredit,
    VendorCreditItem,
    VendorCreditStatus,
    VendorCreditType,
    VendorAdvance,
    VendorAdvanceRefund,
)
from app.schemas import (
    BillInput,
    BillSettlementInput,
    BillUpdateSettlementInput,
    PaymentInput,
    VendorCreditInput,
    VendorAdvanceInput,
    AdvanceRefundInput,
)
from app.services.common import DomainError, require_shop
from app.services.audit import record_audit_log
from app.services.advances import apply_advance, create_advance, refund_advance, void_advance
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
    bill_items = session.scalars(
        select(BillItem).where(
            BillItem.shop_id == bill.shop_id, BillItem.bill_id == bill.id
        ).order_by(BillItem.id)
    ).all()
    result["lines"] = [model_dict(line) for line in bill_items]
    receipts = session.scalars(
        select(BillInventoryReceipt).where(
            BillInventoryReceipt.shop_id == bill.shop_id,
            BillInventoryReceipt.bill_id == bill.id,
        ).order_by(BillInventoryReceipt.id)
    ).all()
    receipt_ids = [receipt.id for receipt in receipts]
    receipt_lines = session.scalars(
        select(BillInventoryReceiptItem).where(
            BillInventoryReceiptItem.shop_id == bill.shop_id,
            BillInventoryReceiptItem.receipt_id.in_(receipt_ids),
        ).order_by(BillInventoryReceiptItem.id)
    ).all() if receipt_ids else []
    receipts_by_id = {receipt.id: receipt for receipt in receipts}
    receipt_lines_by_id: dict[int, list[BillInventoryReceiptItem]] = {}
    received_by_bill_item: dict[int, Decimal] = {}
    for line in receipt_lines:
        receipt_lines_by_id.setdefault(line.receipt_id, []).append(line)
        if receipts_by_id[line.receipt_id].voided_at is None:
            received_by_bill_item[line.bill_item_id] = (
                received_by_bill_item.get(line.bill_item_id, Decimal(0))
                + line.quantity_received
            )
    for line in result["lines"]:
        received = received_by_bill_item.get(line["id"], Decimal(0))
        quantity = Decimal(line["quantity"])
        line["received_quantity"] = format(received, "f")
        line["remaining_quantity"] = format(max(Decimal(0), quantity - received), "f")
    result["inventory_receipts"] = [
        {
            **model_dict(receipt),
            "lines": [
                model_dict(line)
                for line in receipt_lines_by_id.get(receipt.id, [])
            ],
        }
        for receipt in receipts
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
    result["advance_allocations"] = [
        model_dict(row)
        for row in session.scalars(
            select(BillAdvanceAllocation).where(
                BillAdvanceAllocation.shop_id == bill.shop_id,
                BillAdvanceAllocation.bill_id == bill.id,
            ).order_by(BillAdvanceAllocation.id)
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
    if credit.credit_type == VendorCreditType.ADVANCE:
        advance = session.scalar(select(VendorAdvance).where(
            VendorAdvance.shop_id == credit.shop_id, VendorAdvance.credit_id == credit.id
        ))
        if advance is None:
            raise DomainError("Advanced payment details not found", 409)
        result["advance"] = model_dict(advance)
    return result


def _advance_response(session: Session, advance: VendorAdvance) -> dict:
    credit = session.scalar(select(VendorCredit).where(
        VendorCredit.shop_id == advance.shop_id, VendorCredit.id == advance.credit_id
    ))
    if credit is None:
        raise DomainError("Advanced payment credit not found", 409)
    result = model_dict(advance)
    result["remaining"] = format(credit.credits_remaining, "f")
    return result


@router.post("/shops/{shop_id}/bills", status_code=201)
def create_bill_endpoint(
    shop_id: int, payload: BillInput, session: Session = Depends(get_db)
):
    with session.begin():
        bill = create_bill(session, shop_id, payload)
        response = _bill_response(session, bill)
        record_audit_log(
            session, shop_id=shop_id, entity_type="BILL",
            entity_id=bill.id, action="CREATED", before=None, after=response,
        )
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
        existing = session.scalar(
            select(Bill).where(Bill.shop_id == shop_id, Bill.id == bill_id)
        )
        before = _bill_response(session, existing) if existing else None
        bill = update_bill(session, shop_id, bill_id, payload)
        response = _bill_response(session, bill)
        record_audit_log(
            session, shop_id=shop_id, entity_type="BILL",
            entity_id=bill.id, action="UPDATED", before=before, after=response,
        )
    return response


@router.post("/shops/{shop_id}/bills/{bill_id}/open")
def open_bill_endpoint(
    shop_id: int,
    bill_id: int,
    settlement: BillSettlementInput | None = None,
    session: Session = Depends(get_db),
):
    with session.begin():
        existing = session.scalar(
            select(Bill).where(Bill.shop_id == shop_id, Bill.id == bill_id)
        )
        before = _bill_response(session, existing) if existing else None
        bill = open_bill(session, shop_id, bill_id, settlement)
        response = _bill_response(session, bill)
        record_audit_log(
            session, shop_id=shop_id, entity_type="BILL",
            entity_id=bill.id, action="OPENED", before=before, after=response,
        )
    return response


@router.post("/shops/{shop_id}/bills/{bill_id}/settlements")
def settle_bill_endpoint(
    shop_id: int,
    bill_id: int,
    payload: BillUpdateSettlementInput,
    session: Session = Depends(get_db),
):
    if sum(value is not None for value in (payload.payment, payload.credit_allocation, payload.advance_allocation)) != 1:
        raise DomainError("Provide exactly one payment, credit allocation, or advance allocation", 422)
    with session.begin():
        existing = session.scalar(
            select(Bill).where(Bill.shop_id == shop_id, Bill.id == bill_id)
        )
        before = _bill_response(session, existing) if existing else None
        if payload.payment is not None:
            if payload.payment.bill_id != bill_id:
                raise DomainError("Payment bill_id must match the URL", 422)
            payment = create_payment(session, shop_id, payload.payment)
            session.add(payment)
            session.flush()
            payment = post_payment(session, shop_id, payment.id)
            result = _payment_response(session, payment)
        elif payload.credit_allocation is not None:
            allocation = apply_credit_to_bill(
                session, shop_id, bill_id, payload.credit_allocation
            )
            result = model_dict(allocation)
        elif payload.advance_allocation is not None:
            result = model_dict(apply_advance(session, shop_id, bill_id, payload.advance_allocation))
        else:
            raise DomainError("Advance allocation is required", 422)
        bill = session.scalar(
            select(Bill).where(Bill.shop_id == shop_id, Bill.id == bill_id)
        )
        after = _bill_response(session, bill) if bill else None
        record_audit_log(
            session, shop_id=shop_id, entity_type="BILL",
            entity_id=bill_id, action="SETTLED", before=before, after=after,
        )
    return result


@router.post("/shops/{shop_id}/bills/{bill_id}/void")
def void_bill_endpoint(shop_id: int, bill_id: int, session: Session = Depends(get_db)):
    with session.begin():
        existing = session.scalar(
            select(Bill).where(Bill.shop_id == shop_id, Bill.id == bill_id)
        )
        before = _bill_response(session, existing) if existing else None
        bill = void_bill(session, shop_id, bill_id)
        response = _bill_response(session, bill)
        record_audit_log(
            session, shop_id=shop_id, entity_type="BILL",
            entity_id=bill.id, action="VOIDED", before=before, after=response,
        )
    return response


@router.post("/shops/{shop_id}/vendor-advances", status_code=201)
def create_advance_endpoint(shop_id: int, payload: VendorAdvanceInput, session: Session = Depends(get_db)):
    with session.begin():
        return _advance_response(session, create_advance(session, shop_id, payload))


@router.get("/shops/{shop_id}/vendor-advances")
def list_advances(
    shop_id: int, vendor_id: int | None = None,
    limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
):
    require_shop(session, shop_id)
    statement = select(VendorAdvance).where(VendorAdvance.shop_id == shop_id)
    if vendor_id is not None:
        statement = statement.where(VendorAdvance.vendor_id == vendor_id)
    return [_advance_response(session, row) for row in session.scalars(statement.order_by(VendorAdvance.id.desc()).limit(limit).offset(offset)).all()]


@router.get("/shops/{shop_id}/vendor-advances/{advance_id}")
def get_advance(shop_id: int, advance_id: int, session: Session = Depends(get_db)):
    advance = session.scalar(select(VendorAdvance).where(VendorAdvance.shop_id == shop_id, VendorAdvance.id == advance_id))
    if advance is None:
        raise DomainError("Vendor advance not found", 404)
    result = _advance_response(session, advance)
    result["allocations"] = [model_dict(row) for row in session.scalars(select(BillAdvanceAllocation).where(
        BillAdvanceAllocation.shop_id == shop_id, BillAdvanceAllocation.advance_id == advance_id
    ).order_by(BillAdvanceAllocation.id)).all()]
    result["refunds"] = [model_dict(row) for row in session.scalars(select(VendorAdvanceRefund).where(
        VendorAdvanceRefund.shop_id == shop_id, VendorAdvanceRefund.advance_id == advance_id
    ).order_by(VendorAdvanceRefund.id)).all()]
    return result


@router.post("/shops/{shop_id}/vendor-advances/{advance_id}/refunds", status_code=201)
def refund_advance_endpoint(shop_id: int, advance_id: int, payload: AdvanceRefundInput, session: Session = Depends(get_db)):
    with session.begin():
        return model_dict(refund_advance(session, shop_id, advance_id, payload))


@router.post("/shops/{shop_id}/vendor-advances/{advance_id}/void")
def void_advance_endpoint(shop_id: int, advance_id: int, session: Session = Depends(get_db)):
    with session.begin():
        return _advance_response(session, void_advance(session, shop_id, advance_id))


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
    shop_id: int, payload: VendorCreditInput | VendorAdvanceInput, session: Session = Depends(get_db)
):
    with session.begin():
        if isinstance(payload, VendorAdvanceInput):
            advance = create_advance(session, shop_id, payload)
            credit = session.get(VendorCredit, advance.credit_id)
            if credit is None:
                raise DomainError("Advanced payment credit not found", 409)
        else:
            credit = create_vendor_credit(session, shop_id, payload)
        response = _credit_response(session, credit)
        record_audit_log(
            session, shop_id=shop_id, entity_type="VENDOR_CREDIT",
            entity_id=credit.id, action="CREATED", before=None, after=response,
        )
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
        existing = session.scalar(
            select(VendorCredit).where(
                VendorCredit.shop_id == shop_id, VendorCredit.id == credit_id
            )
        )
        before = _credit_response(session, existing) if existing else None
        credit = update_vendor_credit(session, shop_id, credit_id, payload)
        response = _credit_response(session, credit)
        record_audit_log(
            session, shop_id=shop_id, entity_type="VENDOR_CREDIT",
            entity_id=credit.id, action="UPDATED", before=before, after=response,
        )
    return response


@router.post("/shops/{shop_id}/vendor-credits/{credit_id}/open")
def open_credit_endpoint(
    shop_id: int, credit_id: int, session: Session = Depends(get_db)
):
    with session.begin():
        existing = session.scalar(
            select(VendorCredit).where(
                VendorCredit.shop_id == shop_id, VendorCredit.id == credit_id
            )
        )
        before = _credit_response(session, existing) if existing else None
        credit = open_vendor_credit(session, shop_id, credit_id)
        response = _credit_response(session, credit)
        record_audit_log(
            session, shop_id=shop_id, entity_type="VENDOR_CREDIT",
            entity_id=credit.id, action="OPENED", before=before, after=response,
        )
    return response


@router.post("/shops/{shop_id}/vendor-credits/{credit_id}/void")
def void_credit_endpoint(
    shop_id: int, credit_id: int, session: Session = Depends(get_db)
):
    with session.begin():
        existing = session.scalar(
            select(VendorCredit).where(
                VendorCredit.shop_id == shop_id, VendorCredit.id == credit_id
            )
        )
        before = _credit_response(session, existing) if existing else None
        credit = void_vendor_credit(session, shop_id, credit_id)
        response = _credit_response(session, credit)
        record_audit_log(
            session, shop_id=shop_id, entity_type="VENDOR_CREDIT",
            entity_id=credit.id, action="VOIDED", before=before, after=response,
        )
    return response
