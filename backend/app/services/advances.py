from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AccountType, Bill, BillAdvanceAllocation, BillStatus, JournalEntry, JournalKind,
    DiscountScope, TaxLevel, Vendor, VendorAdvance, VendorAdvanceRefund, VendorCredit,
    VendorCreditStatus, VendorCreditType,
)
from app.schemas import AdvanceAllocationInput, AdvanceRefundInput, VendorAdvanceInput
from app.services.accounting import PostingLine, post_journal, reverse_journal
from app.services.calculations import money
from app.services.common import DomainError, next_document_number, require_shop
from app.services.payables import _account, _refresh_bill_status, system_account


def _cash_account(session: Session, shop_id: int, account_id: int):
    account = _account(session, shop_id, account_id)
    if account.account_type != AccountType.ASSET or account.system_key == "VENDOR_ADVANCES":
        raise DomainError("Payment account must be an asset account other than Vendor Advances", 422)
    return account


def _lock_advance(session: Session, shop_id: int, advance_id: int) -> tuple[VendorAdvance, VendorCredit]:
    credit_id = session.scalar(select(VendorAdvance.credit_id).where(
        VendorAdvance.shop_id == shop_id, VendorAdvance.id == advance_id
    ))
    if credit_id is None:
        raise DomainError("Vendor advance not found", 404)
    credit = session.scalar(select(VendorCredit).where(
        VendorCredit.shop_id == shop_id, VendorCredit.id == credit_id
    ).with_for_update())
    advance = session.scalar(select(VendorAdvance).where(
        VendorAdvance.shop_id == shop_id, VendorAdvance.id == advance_id
    ).with_for_update())
    if credit is None or advance is None or credit.credit_type != VendorCreditType.ADVANCE:
        raise DomainError("Vendor advance credit is missing or invalid", 409)
    return advance, credit


def _refresh_advance_status(credit: VendorCredit) -> None:
    if credit.credits_remaining == 0:
        credit.status = VendorCreditStatus.APPLIED
    elif credit.credits_remaining < credit.total:
        credit.status = VendorCreditStatus.PARTIALLY_APPLIED
    else:
        credit.status = VendorCreditStatus.OPEN


def create_advance(session: Session, shop_id: int, payload: VendorAdvanceInput) -> VendorAdvance:
    require_shop(session, shop_id)
    vendor = session.scalar(select(Vendor).where(
        Vendor.shop_id == shop_id, Vendor.id == payload.vendor_id, Vendor.deleted_at.is_(None)
    ))
    if vendor is None:
        raise DomainError("Vendor not found in this shop", 422)
    _cash_account(session, shop_id, payload.paid_through_account_id)
    advance_account = system_account(session, shop_id, "VENDOR_ADVANCES")
    amount = money(payload.amount)
    number = next_document_number(session, shop_id, "ADV")
    credit = VendorCredit(
        shop_id=shop_id, vendor_id=payload.vendor_id, credit_note_number=number,
        credit_type=VendorCreditType.ADVANCE, credit_date=payload.payment_date,
        tax_level=TaxLevel.ITEM, discount_scope=DiscountScope.NONE, custom_fields={},
        notes=payload.notes, total=amount, credits_remaining=amount,
        status=VendorCreditStatus.OPEN, opened_at=datetime.now(timezone.utc),
    )
    session.add(credit)
    session.flush()
    advance = VendorAdvance(
        shop_id=shop_id, vendor_id=payload.vendor_id, credit_id=credit.id,
        advance_number=number, amount=amount, payment_date=payload.payment_date,
        payment_mode=payload.payment_mode, paid_through_account_id=payload.paid_through_account_id,
        reference_number=payload.reference_number, notes=payload.notes,
    )
    session.add(advance)
    session.flush()
    post_journal(session, shop_id=shop_id, source_type="VENDOR_ADVANCE", source_id=advance.id,
                 entry_date=advance.payment_date, memo=f"Vendor advance {advance.advance_number}",
                 lines=[PostingLine(account_id=advance_account.id, debit=amount),
                        PostingLine(account_id=advance.paid_through_account_id, credit=amount)])
    return advance


def apply_advance(session: Session, shop_id: int, bill_id: int, payload: AdvanceAllocationInput) -> BillAdvanceAllocation:
    bill = session.scalar(select(Bill).where(Bill.shop_id == shop_id, Bill.id == bill_id).with_for_update())
    if bill is None or bill.status in (BillStatus.DRAFT, BillStatus.VOID):
        raise DomainError("Bill is not open for settlement", 409)
    advance, credit = _lock_advance(session, shop_id, payload.advance_id)
    if advance.vendor_id != bill.vendor_id:
        raise DomainError("Advance must belong to the same shop and vendor", 422)
    if advance.voided_at is not None:
        raise DomainError("Advance has been voided", 409)
    amount = money(payload.amount)
    if amount > min(bill.balance_due, credit.credits_remaining):
        raise DomainError("Advance allocation exceeds bill due or available advance", 409)
    allocation = BillAdvanceAllocation(
        shop_id=shop_id, bill_id=bill.id, advance_id=advance.id,
        vendor_id=bill.vendor_id, amount=amount,
    )
    session.add(allocation)
    session.flush()
    post_journal(session, shop_id=shop_id, source_type="ADVANCE_ALLOCATION", source_id=allocation.id,
                 entry_date=date.today(), memo=f"Apply advance {advance.advance_number}",
                 lines=[PostingLine(account_id=system_account(session, shop_id, "ACCOUNTS_PAYABLE").id, debit=amount),
                        PostingLine(account_id=system_account(session, shop_id, "VENDOR_ADVANCES").id, credit=amount)])
    credit.credits_remaining = money(credit.credits_remaining - amount)
    _refresh_advance_status(credit)
    bill.balance_due = money(bill.balance_due - amount)
    _refresh_bill_status(bill)
    session.flush()
    return allocation


def reverse_bill_advances(session: Session, bill: Bill) -> None:
    allocations = session.scalars(select(BillAdvanceAllocation).where(
        BillAdvanceAllocation.shop_id == bill.shop_id, BillAdvanceAllocation.bill_id == bill.id,
        BillAdvanceAllocation.reversed_at.is_(None),
    ).order_by(BillAdvanceAllocation.advance_id, BillAdvanceAllocation.id).with_for_update()).all()
    for allocation in allocations:
        advance, credit = _lock_advance(session, bill.shop_id, allocation.advance_id)
        if advance.voided_at is not None:
            raise DomainError("Cannot restore an allocation to a void or missing advance", 409)
        original = session.scalar(select(JournalEntry).where(
            JournalEntry.shop_id == bill.shop_id, JournalEntry.source_type == "ADVANCE_ALLOCATION",
            JournalEntry.source_id == allocation.id, JournalEntry.kind == JournalKind.ORIGINAL,
        ))
        if original is None:
            raise DomainError("Advance allocation journal entry not found", 409)
        reverse_journal(session, original, entry_date=date.today(), memo="Reverse bill advance allocation")
        credit.credits_remaining = money(credit.credits_remaining + allocation.amount)
        if credit.credits_remaining > credit.total:
            raise DomainError("Advance restoration exceeds original amount", 409)
        _refresh_advance_status(credit)
        allocation.reversed_at = datetime.now(timezone.utc)


def refund_advance(session: Session, shop_id: int, advance_id: int, payload: AdvanceRefundInput) -> VendorAdvanceRefund:
    advance, credit = _lock_advance(session, shop_id, advance_id)
    if advance.voided_at is not None:
        raise DomainError("Advance has been voided", 409)
    if payload.refund_date < advance.payment_date:
        raise DomainError("Refund date cannot precede the advance payment", 422)
    _cash_account(session, shop_id, payload.received_account_id)
    amount = money(payload.amount)
    if amount > credit.credits_remaining:
        raise DomainError("Refund exceeds the unused advance balance", 409)
    refund = VendorAdvanceRefund(shop_id=shop_id, advance_id=advance.id, amount=amount,
                                 refund_date=payload.refund_date, received_account_id=payload.received_account_id,
                                 reference_number=payload.reference_number)
    session.add(refund)
    session.flush()
    post_journal(session, shop_id=shop_id, source_type="ADVANCE_REFUND", source_id=refund.id,
                 entry_date=refund.refund_date, memo=f"Refund of advance {advance.advance_number}",
                 lines=[PostingLine(account_id=refund.received_account_id, debit=amount),
                        PostingLine(account_id=system_account(session, shop_id, "VENDOR_ADVANCES").id, credit=amount)])
    credit.credits_remaining = money(credit.credits_remaining - amount)
    _refresh_advance_status(credit)
    session.flush()
    return refund


def void_advance(session: Session, shop_id: int, advance_id: int) -> VendorAdvance:
    advance, credit = _lock_advance(session, shop_id, advance_id)
    if advance.voided_at is not None:
        raise DomainError("Advance has already been voided", 409)
    if credit.credits_remaining != credit.total:
        raise DomainError("Only an unused, unrefunded advance can be voided", 409)
    original = session.scalar(select(JournalEntry).where(
        JournalEntry.shop_id == shop_id, JournalEntry.source_type == "VENDOR_ADVANCE",
        JournalEntry.source_id == advance.id, JournalEntry.kind == JournalKind.ORIGINAL,
    ))
    if original is None:
        raise DomainError("Advance journal entry not found", 409)
    reverse_journal(session, original, entry_date=date.today(), memo=f"Void advance {advance.advance_number}")
    credit.credits_remaining = 0
    credit.status = VendorCreditStatus.VOID
    advance.voided_at = datetime.now(timezone.utc)
    session.flush()
    return advance
