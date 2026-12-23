from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import (
    Account,
    AccountType,
    Bill,
    BillAdvanceAllocation,
    BillCreditAllocation,
    BillItem,
    BillStatus,
    DiscountScope,
    JournalEntry,
    JournalKind,
    Item,
    PaymentMade,
    PaymentStatus,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseOrderStatus,
    TaxCode,
    TaxLevel,
    TaxType,
    Vendor,
    VendorAdvance,
    VendorCredit,
    VendorCreditItem,
    VendorCreditStatus,
    VendorCreditType,
)
from app.schemas import (
    BillInput,
    BillSettlementInput,
    CreditAllocationInput,
    AdvanceAllocationInput,
    PaymentInput,
    VendorCreditInput,
)
from app.services.accounting import PostingLine, post_journal, reverse_journal
from app.services.calculations import assert_client_total, calculate_document, money
from app.services.common import (
    DomainError,
    document_snapshot,
    next_document_number,
    require_address,
    require_shop,
)


def _account(session: Session, shop_id: int, account_id: int) -> Account:
    account = session.scalar(
        select(Account).where(
            Account.shop_id == shop_id,
            Account.id == account_id,
            Account.deleted_at.is_(None),
        )
    )
    if account is None:
        raise DomainError("Account not found in this shop", 422)
    return account


def system_account(session: Session, shop_id: int, system_key: str) -> Account:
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


def _tax_code(
    session: Session, shop_id: int, tax_code_id: int | None, expected: TaxType
) -> TaxCode | None:
    if tax_code_id is None:
        return None
    code = session.scalar(
        select(TaxCode).where(
            TaxCode.shop_id == shop_id,
            TaxCode.id == tax_code_id,
            TaxCode.deleted_at.is_(None),
            TaxCode.is_active.is_(True),
            TaxCode.tax_type == expected,
        )
    )
    if code is None:
        raise DomainError(f"Tax code must be an active {expected.value} code in this shop", 422)
    return code


def _tax_account(
    session: Session, shop_id: int, tax_code_id: int | None, fallback_key: str
) -> int:
    code = session.scalar(
        select(TaxCode).where(
            TaxCode.shop_id == shop_id,
            TaxCode.id == tax_code_id,
        )
    ) if tax_code_id is not None else None
    if code is not None and code.account_id is not None:
        return code.account_id
    return system_account(session, shop_id, fallback_key).id


def _tax_rates_for_bill(session: Session, shop_id: int, payload: BillInput) -> tuple[dict, list[dict]]:
    vendor = session.scalar(
        select(Vendor).where(
            Vendor.shop_id == shop_id,
            Vendor.id == payload.vendor_id,
            Vendor.deleted_at.is_(None),
        )
    )
    if vendor is None:
        raise DomainError("Vendor not found in this shop", 422)
    po = None
    if payload.purchase_order_id is not None:
        po = session.scalar(
            select(PurchaseOrder).where(
                PurchaseOrder.shop_id == shop_id,
                PurchaseOrder.id == payload.purchase_order_id,
            )
        )
        if po is None or po.vendor_id != payload.vendor_id:
            raise DomainError("Bill must reference a purchase order for the same shop and vendor", 422)
        if po.status in (PurchaseOrderStatus.DRAFT, PurchaseOrderStatus.CANCELLED):
            raise DomainError("Bill requires a sent or received purchase order", 409)
    require_address(session, shop_id, payload.delivery_address_id)
    transaction_code = _tax_code(session, shop_id, payload.transaction_tax_id, TaxType.GST)
    line_inputs = []
    for line in payload.lines:
        _account(session, shop_id, line.account_id)
        item = None
        if line.item_id is not None:
            from app.models import Item

            item = session.scalar(
                select(Item).where(
                    Item.shop_id == shop_id,
                    Item.id == line.item_id,
                    Item.deleted_at.is_(None),
                )
            )
            if item is None:
                raise DomainError("Bill item not found in this shop", 422)
        tax_code = _tax_code(session, shop_id, line.tax_code_id, TaxType.GST)
        line_inputs.append(
            {
                "quantity": line.quantity,
                "rate": line.rate,
                "discount_percent": line.discount_percent,
                "tax_percent": line.gst_rate_percent if line.gst_rate_percent is not None else (
                    tax_code.rate_percent if tax_code else item.gst_rate_percent if item else Decimal(0)
                ),
            }
        )
    if payload.tax_level == TaxLevel.TRANSACTION:
        if any(line.tax_code_id is not None for line in payload.lines):
            raise DomainError("Line tax codes cannot be used with TRANSACTION tax level", 422)
    elif payload.transaction_tax_id is not None:
        raise DomainError("Transaction tax code requires TRANSACTION tax level", 422)
    return {
        "transaction_code": transaction_code,
        "line_inputs": line_inputs,
        "purchase_order": po,
    }, line_inputs


def _calculate_bill(
    session: Session,
    shop_id: int,
    payload: BillInput,
    exclude_bill_id: int | None = None,
) -> dict:
    refs, line_inputs = _tax_rates_for_bill(session, shop_id, payload)
    order_discount = payload.order_discount
    if payload.order_discount_percent is not None:
        subtotal = sum(
            (money(line.quantity * line.rate) for line in payload.lines), Decimal(0)
        )
        order_discount = money(subtotal * payload.order_discount_percent / Decimal(100))
    calculation = calculate_document(
        line_inputs,
        tax_level=payload.tax_level,
        discount_scope=payload.discount_scope,
        order_discount=order_discount,
        adjustment=payload.adjustment,
        transaction_tax_percent=(
            payload.transaction_gst_percent if payload.transaction_gst_percent is not None
            else refs["transaction_code"].rate_percent if refs["transaction_code"] else Decimal(0)
        ),
    )
    for calculated_line, line_input in zip(calculation["lines"], line_inputs, strict=True):
        calculated_line["gst_rate_percent"] = line_input["tax_percent"]
    assert_client_total(payload.client_total, calculation["total"])
    if refs["purchase_order"] is not None:
        _guard_overbilling(
            session, shop_id, payload, refs["purchase_order"].id, exclude_bill_id
        )
    return {"refs": refs, **calculation}


def _guard_overbilling(
    session: Session,
    shop_id: int,
    payload: BillInput,
    po_id: int,
    exclude_bill_id: int | None = None,
) -> None:
    new_quantities: dict[int, Decimal] = {}
    for line in payload.lines:
        if line.item_id is not None:
            new_quantities[line.item_id] = new_quantities.get(line.item_id, Decimal(0)) + line.quantity
    if not new_quantities:
        return
    po_items = session.scalars(
        select(PurchaseOrderItem).where(
            PurchaseOrderItem.shop_id == shop_id,
            PurchaseOrderItem.purchase_order_id == po_id,
        )
    ).all()
    ordered_by_item: dict[int, Decimal] = {}
    for po_item in po_items:
        ordered_by_item[po_item.item_id] = (
            ordered_by_item.get(po_item.item_id, Decimal(0)) + po_item.quantity
        )
    existing_query = (
        select(BillItem.item_id, func.sum(BillItem.quantity))
        .join(Bill, (Bill.shop_id == BillItem.shop_id) & (Bill.id == BillItem.bill_id))
        .where(
            Bill.shop_id == shop_id,
            Bill.purchase_order_id == po_id,
            Bill.status != BillStatus.VOID,
            BillItem.item_id.in_(new_quantities),
        )
    )
    if exclude_bill_id is not None:
        existing_query = existing_query.where(Bill.id != exclude_bill_id)
    existing_rows = session.execute(
        existing_query.group_by(BillItem.item_id)
    ).all()
    billed_by_item = {item_id: quantity for item_id, quantity in existing_rows}
    for item_id, quantity in new_quantities.items():
        if billed_by_item.get(item_id, Decimal(0)) + quantity > ordered_by_item.get(
            item_id, Decimal(0)
        ):
            raise DomainError("Bill quantity would exceed the PO quantity for an item", 409)


def _set_bill_lines(
    session: Session, shop_id: int, bill: Bill, payload: BillInput, calculation: dict
) -> None:
    item_ids = {line.item_id for line in payload.lines if line.item_id is not None}
    purchase_units = {}
    if payload.purchase_order_id is not None:
        po_items = session.scalars(
            select(PurchaseOrderItem).where(
                PurchaseOrderItem.shop_id == shop_id,
                PurchaseOrderItem.purchase_order_id == payload.purchase_order_id,
                PurchaseOrderItem.item_id.in_(item_ids),
            )
        ).all()
        for po_item in po_items:
            snapshot = (po_item.purchase_unit_id, po_item.purchase_conversion_factor)
            previous = purchase_units.setdefault(po_item.item_id, snapshot)
            if previous != snapshot:
                raise DomainError(
                    "A purchase order has inconsistent purchase units for an item", 409
                )
        if item_ids - purchase_units.keys():
            raise DomainError("Bill items must belong to the selected purchase order", 409)
    else:
        items = session.scalars(
            select(Item).where(Item.shop_id == shop_id, Item.id.in_(item_ids))
        ).all()
        purchase_units = {
            item.id: (item.purchase_unit_id, item.purchase_conversion_factor)
            for item in items
        }

    session.execute(
        delete(BillItem).where(BillItem.shop_id == shop_id, BillItem.bill_id == bill.id)
    )
    session.flush()
    session.add_all(
        [
            BillItem(
                shop_id=shop_id,
                bill_id=bill.id,
                item_id=line.item_id,
                purchase_unit_id=(
                    purchase_units[line.item_id][0] if line.item_id is not None else None
                ),
                purchase_conversion_factor=(
                    purchase_units[line.item_id][1] if line.item_id is not None else 1
                ),
                account_id=line.account_id,
                quantity=line.quantity,
                rate=line.rate,
                discount_percent=line.discount_percent,
                tax_code_id=line.tax_code_id,
                gst_rate_percent=values["gst_rate_percent"],
                line_amount=values["line_amount"],
                tax_amount=values["tax_amount"],
            )
            for line, values in zip(payload.lines, calculation["lines"], strict=True)
        ]
    )
    session.flush()


def create_bill(session: Session, shop_id: int, payload: BillInput) -> Bill:
    require_shop(session, shop_id)
    calculation = _calculate_bill(session, shop_id, payload)
    bill = Bill(
        shop_id=shop_id,
        vendor_id=payload.vendor_id,
        purchase_order_id=payload.purchase_order_id,
        delivery_address_id=payload.delivery_address_id,
        bill_number=next_document_number(
            session, shop_id, "BILL", scope_key=str(payload.vendor_id)
        ),
        order_number=payload.order_number,
        bill_date=payload.bill_date,
        due_date=payload.due_date,
        payment_terms=payload.payment_terms,
        subject=payload.subject,
        tax_level=payload.tax_level,
        transaction_tax_id=payload.transaction_tax_id,
        transaction_gst_percent=payload.transaction_gst_percent,
        discount_scope=payload.discount_scope,
        order_discount_percent=payload.order_discount_percent,
        notes=payload.notes,
        pdf_template_id=payload.pdf_template_id,
        custom_fields=payload.custom_fields,
        sub_total=calculation["sub_total"],
        discount_amount=calculation["discount_amount"],
        adjustment=calculation["adjustment"],
        tax_amount=calculation["tax_amount"],
        total=calculation["total"],
        balance_due=0,
        status=BillStatus.DRAFT,
    )
    session.add(bill)
    session.flush()
    _set_bill_lines(session, shop_id, bill, payload, calculation)
    return bill


def update_bill(session: Session, shop_id: int, bill_id: int, payload: BillInput) -> Bill:
    bill = session.scalar(
        select(Bill)
        .where(Bill.shop_id == shop_id, Bill.id == bill_id)
        .with_for_update()
    )
    if bill is None:
        raise DomainError("Bill not found", 404)
    if bill.status != BillStatus.DRAFT:
        raise DomainError("Only draft bills can be edited", 409)
    calculation = _calculate_bill(session, shop_id, payload, exclude_bill_id=bill_id)
    if bill.vendor_id != payload.vendor_id:
        bill.bill_number = next_document_number(
            session, shop_id, "BILL", scope_key=str(payload.vendor_id)
        )
    bill.vendor_id = payload.vendor_id
    bill.purchase_order_id = payload.purchase_order_id
    bill.delivery_address_id = payload.delivery_address_id
    bill.order_number = payload.order_number
    bill.bill_date = payload.bill_date
    bill.due_date = payload.due_date
    bill.payment_terms = payload.payment_terms
    bill.subject = payload.subject
    bill.tax_level = payload.tax_level
    bill.transaction_tax_id = payload.transaction_tax_id
    bill.transaction_gst_percent = payload.transaction_gst_percent
    bill.discount_scope = payload.discount_scope
    bill.order_discount_percent = payload.order_discount_percent
    bill.notes = payload.notes
    bill.pdf_template_id = payload.pdf_template_id
    bill.custom_fields = payload.custom_fields
    bill.sub_total = calculation["sub_total"]
    bill.discount_amount = calculation["discount_amount"]
    bill.adjustment = calculation["adjustment"]
    bill.tax_amount = calculation["tax_amount"]
    bill.total = calculation["total"]
    _set_bill_lines(session, shop_id, bill, payload, calculation)
    session.flush()
    return bill


def _bill_journal_lines(session: Session, bill: Bill) -> list[PostingLine]:
    lines = session.scalars(
        select(BillItem).where(
            BillItem.shop_id == bill.shop_id, BillItem.bill_id == bill.id
        )
    ).all()
    first_account_id = lines[0].account_id
    postings = [
        PostingLine(account_id=line.account_id, debit=line.line_amount, memo="Bill expense")
        for line in lines
    ]
    if bill.tax_level == TaxLevel.ITEM:
        for line in lines:
            if line.tax_amount:
                postings.append(
                    PostingLine(
                        account_id=_tax_account(
                            session, bill.shop_id, line.tax_code_id, "GST_INPUT"
                        ),
                        debit=line.tax_amount,
                        memo="Input GST",
                    )
                )
    elif bill.tax_amount:
        postings.append(
            PostingLine(
                account_id=_tax_account(
                    session, bill.shop_id, bill.transaction_tax_id, "GST_INPUT"
                ),
                debit=bill.tax_amount,
                memo="Input GST",
            )
        )
    if bill.adjustment > 0:
        postings.append(
            PostingLine(account_id=first_account_id, debit=bill.adjustment, memo="Bill adjustment")
        )
    elif bill.adjustment < 0:
        postings.append(
            PostingLine(account_id=first_account_id, credit=abs(bill.adjustment), memo="Bill adjustment")
        )
    if bill.discount_amount:
        postings.append(
            PostingLine(
                account_id=first_account_id,
                credit=bill.discount_amount,
                memo="Bill discount",
            )
        )
    payable = money(bill.total)
    postings.append(
        PostingLine(
            account_id=system_account(session, bill.shop_id, "ACCOUNTS_PAYABLE").id,
            credit=payable,
            memo="Accounts payable",
        )
    )
    return postings


def _refresh_bill_status(bill: Bill) -> None:
    if bill.status in (BillStatus.DRAFT, BillStatus.VOID):
        return
    if bill.balance_due <= 0:
        bill.balance_due = Decimal("0.00")
        bill.status = BillStatus.PAID
    elif bill.balance_due < bill.total:
        bill.status = BillStatus.PARTIALLY_PAID
    else:
        bill.status = BillStatus.OPEN


def apply_credit_to_bill(
    session: Session, shop_id: int, bill_id: int, allocation: CreditAllocationInput
) -> BillCreditAllocation | BillAdvanceAllocation:
    bill = session.scalar(
        select(Bill)
        .where(Bill.shop_id == shop_id, Bill.id == bill_id)
        .with_for_update()
    )
    if bill is None or bill.status in (BillStatus.DRAFT, BillStatus.VOID):
        raise DomainError("Bill is not open for settlement", 409)
    credit = session.scalar(
        select(VendorCredit)
        .where(
            VendorCredit.shop_id == shop_id,
            VendorCredit.id == allocation.vendor_credit_id,
        )
        .with_for_update()
    )
    if credit is None or credit.vendor_id != bill.vendor_id:
        raise DomainError("Vendor credit must belong to the same shop and vendor", 422)
    if credit.credit_type == VendorCreditType.ADVANCE:
        from app.services.advances import apply_advance

        advance_id = session.scalar(select(VendorAdvance.id).where(
            VendorAdvance.shop_id == shop_id, VendorAdvance.credit_id == credit.id
        ))
        if advance_id is None:
            raise DomainError("Advanced payment details not found", 409)
        return apply_advance(session, shop_id, bill_id, AdvanceAllocationInput(
            advance_id=advance_id, amount=allocation.amount
        ))
    if credit.status not in (
        VendorCreditStatus.OPEN,
        VendorCreditStatus.PARTIALLY_APPLIED,
    ):
        raise DomainError("Vendor credit is not available for application", 409)
    amount = money(allocation.amount)
    if amount <= 0 or amount > min(bill.balance_due, credit.credits_remaining):
        raise DomainError("Credit allocation exceeds bill due or available vendor credit", 409)
    credit.credits_remaining = money(credit.credits_remaining - amount)
    credit.status = (
        VendorCreditStatus.APPLIED
        if credit.credits_remaining == 0
        else VendorCreditStatus.PARTIALLY_APPLIED
    )
    bill.balance_due = money(bill.balance_due - amount)
    session.flush()
    applied = BillCreditAllocation(
        shop_id=shop_id,
        bill_id=bill.id,
        vendor_credit_id=credit.id,
        vendor_id=bill.vendor_id,
        amount=amount,
    )
    session.add(applied)
    _refresh_bill_status(bill)
    session.flush()
    return applied


def create_payment(session: Session, shop_id: int, payload: PaymentInput) -> PaymentMade:
    bill = session.scalar(
        select(Bill).where(Bill.shop_id == shop_id, Bill.id == payload.bill_id)
    )
    if bill is None or bill.vendor_id != payload.vendor_id:
        raise DomainError("Payment must reference a bill for the same shop and vendor", 422)
    account = _account(session, shop_id, payload.paid_through_account_id)
    if account.account_type != AccountType.ASSET:
        raise DomainError("Paid-through account must be an asset account", 422)
    return PaymentMade(
        shop_id=shop_id,
        vendor_id=payload.vendor_id,
        bill_id=payload.bill_id,
        payment_number=next_document_number(session, shop_id, "PAY"),
        payment_amount=money(payload.payment_amount),
        payment_date=payload.payment_date,
        payment_mode=payload.payment_mode,
        paid_through_account_id=payload.paid_through_account_id,
        reference_number=payload.reference_number,
        internal_notes=payload.internal_notes,
        custom_fields=payload.custom_fields,
        status=PaymentStatus.DRAFT,
    )


def update_payment(
    session: Session, shop_id: int, payment_id: int, payload: PaymentInput
) -> PaymentMade:
    payment = session.scalar(
        select(PaymentMade)
        .where(PaymentMade.shop_id == shop_id, PaymentMade.id == payment_id)
        .with_for_update()
    )
    if payment is None:
        raise DomainError("Payment not found", 404)
    if payment.status != PaymentStatus.DRAFT:
        raise DomainError("Only draft payments can be edited", 409)

    bill = session.scalar(
        select(Bill)
        .where(Bill.shop_id == shop_id, Bill.id == payload.bill_id)
        .with_for_update()
    )
    if bill is None or bill.vendor_id != payload.vendor_id:
        raise DomainError("Payment must reference a bill for the same shop and vendor", 422)
    if bill.status in (BillStatus.DRAFT, BillStatus.VOID):
        raise DomainError("Payment bill must be open", 409)
    account = _account(session, shop_id, payload.paid_through_account_id)
    if account.account_type != AccountType.ASSET:
        raise DomainError("Paid-through account must be an asset account", 422)
    if payload.payment_amount > bill.balance_due:
        raise DomainError("Payment amount exceeds the bill balance", 409)

    payment.vendor_id = payload.vendor_id
    payment.bill_id = payload.bill_id
    payment.payment_amount = money(payload.payment_amount)
    payment.payment_date = payload.payment_date
    payment.payment_mode = payload.payment_mode
    payment.paid_through_account_id = payload.paid_through_account_id
    payment.reference_number = payload.reference_number
    payment.internal_notes = payload.internal_notes
    payment.custom_fields = payload.custom_fields
    session.flush()
    return payment


def post_payment(
    session: Session, shop_id: int, payment_id: int, payment_date: date | None = None
) -> PaymentMade:
    payment = session.scalar(
        select(PaymentMade)
        .where(PaymentMade.shop_id == shop_id, PaymentMade.id == payment_id)
        .with_for_update()
    )
    if payment is None:
        raise DomainError("Payment not found", 404)
    if payment.status != PaymentStatus.DRAFT:
        raise DomainError("Only draft payments can be posted", 409)
    bill = session.scalar(
        select(Bill)
        .where(Bill.shop_id == shop_id, Bill.id == payment.bill_id)
        .with_for_update()
    )
    if bill is None or bill.vendor_id != payment.vendor_id:
        raise DomainError("Payment bill/vendor relationship is invalid", 409)
    if bill.status in (BillStatus.DRAFT, BillStatus.VOID):
        raise DomainError("Payment requires an open bill", 409)
    amount = money(payment.payment_amount)
    if amount <= 0 or amount > bill.balance_due:
        raise DomainError("Payment amount exceeds bill balance due", 409)
    ap_account_id = system_account(session, shop_id, "ACCOUNTS_PAYABLE").id
    post_journal(
        session,
        shop_id=shop_id,
        source_type="PAYMENT",
        source_id=payment.id,
        entry_date=payment_date or payment.payment_date,
        lines=[
            PostingLine(account_id=ap_account_id, debit=amount, memo="Settle vendor bill"),
            PostingLine(
                account_id=payment.paid_through_account_id,
                credit=amount,
                memo=payment.payment_mode,
            ),
        ],
        memo=f"Payment {payment.payment_number}",
    )
    bill.balance_due = money(bill.balance_due - amount)
    _refresh_bill_status(bill)
    payment.status = PaymentStatus.PAID
    payment.paid_at = datetime.now(timezone.utc)
    session.flush()
    return payment


def direct_payment_for_settlement(
    session: Session, shop_id: int, payload: PaymentInput
) -> PaymentMade:
    payment = create_payment(session, shop_id, payload)
    session.add(payment)
    session.flush()
    return post_payment(session, shop_id, payment.id)


def open_bill(
    session: Session,
    shop_id: int,
    bill_id: int,
    settlement: BillSettlementInput | None = None,
) -> Bill:
    bill = session.scalar(
        select(Bill).where(Bill.shop_id == shop_id, Bill.id == bill_id).with_for_update()
    )
    if bill is None:
        raise DomainError("Bill not found", 404)
    if bill.status != BillStatus.DRAFT:
        raise DomainError("Only draft bills can be opened", 409)
    shop = require_shop(session, shop_id)
    address = require_address(session, shop_id, bill.delivery_address_id)
    bill.shop_snapshot, bill.delivery_address_snapshot = document_snapshot(shop, address)
    bill.balance_due = money(bill.total)
    bill.status = BillStatus.OPEN
    bill.opened_at = datetime.now(timezone.utc)
    post_journal(
        session,
        shop_id=shop_id,
        source_type="BILL",
        source_id=bill.id,
        entry_date=bill.bill_date,
        lines=_bill_journal_lines(session, bill),
        memo=f"Open bill {bill.bill_number}",
    )
    if bill.balance_due == 0:
        bill.status = BillStatus.PAID
    if settlement is not None:
        for allocation in settlement.credit_allocations:
            apply_credit_to_bill(session, shop_id, bill.id, allocation)
        for payment in settlement.payments:
            if payment.bill_id != bill.id or payment.vendor_id != bill.vendor_id:
                raise DomainError("Initial settlement payment must match the bill", 422)
            direct_payment_for_settlement(session, shop_id, payment)
    session.flush()
    return bill


def void_bill(session: Session, shop_id: int, bill_id: int) -> Bill:
    bill = session.scalar(
        select(Bill).where(Bill.shop_id == shop_id, Bill.id == bill_id).with_for_update()
    )
    if bill is None:
        raise DomainError("Bill not found", 404)
    if bill.status in (BillStatus.DRAFT, BillStatus.VOID):
        raise DomainError("Only posted bills can be voided", 409)
    paid_payment = session.scalar(
        select(PaymentMade.id).where(
            PaymentMade.shop_id == shop_id,
            PaymentMade.bill_id == bill.id,
            PaymentMade.status == PaymentStatus.PAID,
        ).limit(1)
    )
    if paid_payment is not None:
        raise DomainError("Void paid bill payments before voiding the bill", 409)
    from app.services.advances import reverse_bill_advances
    from app.services.inventory import void_bill_inventory_receipts

    void_bill_inventory_receipts(session, bill)
    reverse_bill_advances(session, bill)
    allocations = session.scalars(
        select(BillCreditAllocation)
        .where(
            BillCreditAllocation.shop_id == shop_id,
            BillCreditAllocation.bill_id == bill.id,
            BillCreditAllocation.reversed_at.is_(None),
        )
        .with_for_update()
    ).all()
    for allocation in allocations:
        credit = session.scalar(
            select(VendorCredit)
            .where(
                VendorCredit.shop_id == shop_id,
                VendorCredit.id == allocation.vendor_credit_id,
            )
            .with_for_update()
        )
        if credit is None or credit.status == VendorCreditStatus.VOID:
            raise DomainError("Cannot restore an allocation to a void vendor credit", 409)
        credit.credits_remaining = money(credit.credits_remaining + allocation.amount)
        if credit.credits_remaining > credit.total:
            raise DomainError("Vendor credit restoration exceeds original total", 409)
        credit.status = (
            VendorCreditStatus.OPEN
            if credit.credits_remaining == credit.total
            else VendorCreditStatus.PARTIALLY_APPLIED
        )
        allocation.reversed_at = datetime.now(timezone.utc)
    original = session.scalar(
        select(JournalEntry).where(
            JournalEntry.shop_id == shop_id,
            JournalEntry.source_type == "BILL",
            JournalEntry.source_id == bill.id,
            JournalEntry.kind == JournalKind.ORIGINAL,
        )
    )
    if original is None:
        raise DomainError("Posted bill journal entry not found", 409)
    reverse_journal(session, original, entry_date=date.today(), memo=f"Void bill {bill.bill_number}")
    bill.balance_due = Decimal("0.00")
    bill.status = BillStatus.VOID
    session.flush()
    return bill


def void_payment(session: Session, shop_id: int, payment_id: int) -> PaymentMade:
    payment = session.scalar(
        select(PaymentMade).where(
            PaymentMade.shop_id == shop_id, PaymentMade.id == payment_id
        ).with_for_update()
    )
    if payment is None:
        raise DomainError("Payment not found", 404)
    if payment.status != PaymentStatus.PAID:
        raise DomainError("Only paid payments can be voided", 409)
    bill = session.scalar(
        select(Bill).where(Bill.shop_id == shop_id, Bill.id == payment.bill_id).with_for_update()
    )
    if bill is None or bill.status == BillStatus.VOID:
        raise DomainError("Cannot restore payment to a void or missing bill", 409)
    entry = session.scalar(
        select(JournalEntry).where(
            JournalEntry.shop_id == shop_id,
            JournalEntry.source_type == "PAYMENT",
            JournalEntry.source_id == payment.id,
            JournalEntry.kind == JournalKind.ORIGINAL,
        )
    )
    if entry is None:
        raise DomainError("Payment journal entry not found", 409)
    reverse_journal(session, entry, entry_date=date.today(), memo=f"Void payment {payment.payment_number}")
    bill.balance_due = money(bill.balance_due + payment.payment_amount)
    if bill.balance_due > bill.total:
        raise DomainError("Payment reversal exceeds bill balance", 409)
    _refresh_bill_status(bill)
    payment.status = PaymentStatus.VOID
    session.flush()
    return payment


def _credit_calculation(session: Session, shop_id: int, payload: VendorCreditInput) -> dict:
    vendor = session.scalar(
        select(Vendor).where(
            Vendor.shop_id == shop_id,
            Vendor.id == payload.vendor_id,
            Vendor.deleted_at.is_(None),
        )
    )
    if vendor is None:
        raise DomainError("Vendor not found in this shop", 422)
    require_address(session, shop_id, payload.delivery_address_id)
    transaction_code = _tax_code(session, shop_id, payload.transaction_tax_id, TaxType.GST)
    line_inputs = []
    for line in payload.lines:
        _account(session, shop_id, line.account_id)
        item = None
        if line.item_id is not None:
            from app.models import Item

            item = session.scalar(
                select(Item).where(
                    Item.shop_id == shop_id,
                    Item.id == line.item_id,
                    Item.deleted_at.is_(None),
                )
            )
            if item is None:
                raise DomainError("Vendor credit item not found in this shop", 422)
        tax = _tax_code(session, shop_id, line.tax_code_id, TaxType.GST)
        line_inputs.append(
            {
                "quantity": line.quantity,
                "rate": line.rate,
                "discount_percent": line.discount_percent,
                "tax_percent": line.gst_rate_percent if line.gst_rate_percent is not None else (
                    tax.rate_percent if tax else item.gst_rate_percent if item else Decimal(0)
                ),
            }
        )
    if payload.tax_level == TaxLevel.TRANSACTION:
        if any(line.tax_code_id is not None for line in payload.lines):
            raise DomainError("Line tax codes cannot be used with TRANSACTION tax level", 422)
    elif payload.transaction_tax_id is not None:
        raise DomainError("Transaction tax code requires TRANSACTION tax level", 422)
    discount_scope = payload.discount_scope or (
        DiscountScope.ORDER if payload.discount_amount else DiscountScope.NONE
    )
    discount_amount = payload.discount_amount
    if payload.order_discount_percent is not None:
        subtotal = sum((money(line.quantity * line.rate) for line in payload.lines), Decimal(0))
        discount_amount = money(subtotal * payload.order_discount_percent / Decimal(100))
    calculation = calculate_document(
        line_inputs,
        tax_level=payload.tax_level,
        discount_scope=discount_scope,
        order_discount=discount_amount,
        adjustment=payload.adjustment,
        transaction_tax_percent=(
            payload.transaction_gst_percent if payload.transaction_gst_percent is not None
            else transaction_code.rate_percent if transaction_code else Decimal(0)
        ),
    )
    for calculated_line, line_input in zip(calculation["lines"], line_inputs, strict=True):
        calculated_line["gst_rate_percent"] = line_input["tax_percent"]
    assert_client_total(payload.client_total, calculation["total"])
    return {"discount_scope": discount_scope, **calculation}


def _set_credit_lines(
    session: Session, shop_id: int, credit: VendorCredit, payload: VendorCreditInput, calculation: dict
) -> None:
    item_ids = {line.item_id for line in payload.lines if line.item_id is not None}
    items = {
        item.id: item
        for item in session.scalars(
            select(Item).where(Item.shop_id == shop_id, Item.id.in_(item_ids))
        ).all()
    }
    session.execute(
        delete(VendorCreditItem).where(
            VendorCreditItem.shop_id == shop_id,
            VendorCreditItem.vendor_credit_id == credit.id,
        )
    )
    session.flush()
    session.add_all(
        [
            VendorCreditItem(
                shop_id=shop_id,
                vendor_credit_id=credit.id,
                item_id=line.item_id,
                purchase_unit_id=(
                    items[line.item_id].purchase_unit_id if line.item_id is not None else None
                ),
                purchase_conversion_factor=(
                    items[line.item_id].purchase_conversion_factor
                    if line.item_id is not None else 1
                ),
                account_id=line.account_id,
                quantity=line.quantity,
                rate=line.rate,
                discount_percent=line.discount_percent,
                tax_code_id=line.tax_code_id,
                gst_rate_percent=result["gst_rate_percent"],
                line_amount=result["line_amount"],
                tax_amount=result["tax_amount"],
            )
            for line, result in zip(payload.lines, calculation["lines"], strict=True)
        ]
    )
    session.flush()


def create_vendor_credit(
    session: Session, shop_id: int, payload: VendorCreditInput
) -> VendorCredit:
    require_shop(session, shop_id)
    calculation = _credit_calculation(session, shop_id, payload)
    credit = VendorCredit(
        shop_id=shop_id,
        vendor_id=payload.vendor_id,
        delivery_address_id=payload.delivery_address_id,
        credit_note_number=next_document_number(session, shop_id, "CREDIT"),
        order_number=payload.order_number,
        credit_date=payload.credit_date,
        subject=payload.subject,
        tax_level=payload.tax_level,
        transaction_tax_id=payload.transaction_tax_id,
        transaction_gst_percent=payload.transaction_gst_percent,
        notes=payload.notes,
        custom_fields=payload.custom_fields,
        sub_total=calculation["sub_total"],
        discount_amount=calculation["discount_amount"],
        discount_scope=calculation["discount_scope"],
        order_discount_percent=payload.order_discount_percent,
        adjustment=calculation["adjustment"],
        tax_amount=calculation["tax_amount"],
        total=calculation["total"],
        credits_remaining=0,
        status=VendorCreditStatus.DRAFT,
    )
    session.add(credit)
    session.flush()
    _set_credit_lines(session, shop_id, credit, payload, calculation)
    return credit


def update_vendor_credit(
    session: Session, shop_id: int, credit_id: int, payload: VendorCreditInput
) -> VendorCredit:
    credit = session.scalar(
        select(VendorCredit)
        .where(VendorCredit.shop_id == shop_id, VendorCredit.id == credit_id)
        .with_for_update()
    )
    if credit is None:
        raise DomainError("Vendor credit not found", 404)
    if credit.credit_type != VendorCreditType.CREDIT:
        raise DomainError("Advanced payments cannot be edited as credit notes", 409)
    if credit.status != VendorCreditStatus.DRAFT:
        raise DomainError("Only draft vendor credits can be edited", 409)
    calculation = _credit_calculation(session, shop_id, payload)
    for field in (
        "vendor_id",
        "delivery_address_id",
        "order_number",
        "credit_date",
        "subject",
        "tax_level",
        "transaction_tax_id",
        "transaction_gst_percent",
        "order_discount_percent",
        "notes",
        "custom_fields",
    ):
        setattr(credit, field, getattr(payload, field))
    for field in (
        "sub_total",
        "discount_amount",
        "discount_scope",
        "adjustment",
        "tax_amount",
        "total",
    ):
        setattr(credit, field, calculation[field])
    _set_credit_lines(session, shop_id, credit, payload, calculation)
    session.flush()
    return credit


def _credit_journal_lines(session: Session, credit: VendorCredit) -> list[PostingLine]:
    lines = session.scalars(
        select(VendorCreditItem).where(
            VendorCreditItem.shop_id == credit.shop_id,
            VendorCreditItem.vendor_credit_id == credit.id,
        )
    ).all()
    first_account_id = lines[0].account_id
    postings = [
        PostingLine(account_id=system_account(session, credit.shop_id, "ACCOUNTS_PAYABLE").id,
                    debit=credit.total, memo="Vendor credit against AP")
    ]
    postings.extend(
        PostingLine(account_id=line.account_id, credit=line.line_amount, memo="Purchase credit")
        for line in lines
    )
    if credit.discount_amount:
        postings.append(
            PostingLine(account_id=first_account_id, debit=credit.discount_amount, memo="Credit discount")
        )
    if credit.adjustment > 0:
        postings.append(
            PostingLine(account_id=first_account_id, credit=credit.adjustment, memo="Credit adjustment")
        )
    elif credit.adjustment < 0:
        postings.append(
            PostingLine(account_id=first_account_id, debit=abs(credit.adjustment), memo="Credit adjustment")
        )
    if credit.tax_level == TaxLevel.ITEM:
        for line in lines:
            if line.tax_amount:
                postings.append(
                    PostingLine(
                        account_id=_tax_account(
                            session, credit.shop_id, line.tax_code_id, "GST_INPUT"
                        ),
                        credit=line.tax_amount,
                        memo="Reverse input GST",
                    )
                )
    elif credit.tax_amount:
        postings.append(
            PostingLine(
                account_id=_tax_account(
                    session, credit.shop_id, credit.transaction_tax_id, "GST_INPUT"
                ),
                credit=credit.tax_amount,
                memo="Reverse input GST",
            )
        )
    return postings


def open_vendor_credit(
    session: Session, shop_id: int, credit_id: int
) -> VendorCredit:
    credit = session.scalar(
        select(VendorCredit)
        .where(VendorCredit.shop_id == shop_id, VendorCredit.id == credit_id)
        .with_for_update()
    )
    if credit is None:
        raise DomainError("Vendor credit not found", 404)
    if credit.credit_type != VendorCreditType.CREDIT:
        raise DomainError("Advanced payments cannot be opened as credit notes", 409)
    if credit.status != VendorCreditStatus.DRAFT:
        raise DomainError("Only draft vendor credits can be opened", 409)
    shop = require_shop(session, shop_id)
    if credit.delivery_address_id is None:
        raise DomainError("Vendor credit delivery address is required", 409)
    address = require_address(session, shop_id, credit.delivery_address_id)
    credit.shop_snapshot, credit.delivery_address_snapshot = document_snapshot(shop, address)
    credit.credits_remaining = credit.total
    credit.status = VendorCreditStatus.OPEN
    credit.opened_at = datetime.now(timezone.utc)
    post_journal(
        session,
        shop_id=shop_id,
        source_type="VENDOR_CREDIT",
        source_id=credit.id,
        entry_date=credit.credit_date,
        lines=_credit_journal_lines(session, credit),
        memo=f"Open vendor credit {credit.credit_note_number}",
    )
    session.flush()
    return credit


def void_vendor_credit(session: Session, shop_id: int, credit_id: int) -> VendorCredit:
    credit = session.scalar(
        select(VendorCredit)
        .where(VendorCredit.shop_id == shop_id, VendorCredit.id == credit_id)
        .with_for_update()
    )
    if credit is None:
        raise DomainError("Vendor credit not found", 404)
    if credit.credit_type == VendorCreditType.ADVANCE:
        from app.services.advances import void_advance

        advance_id = session.scalar(select(VendorAdvance.id).where(
            VendorAdvance.shop_id == shop_id, VendorAdvance.credit_id == credit.id
        ))
        if advance_id is None:
            raise DomainError("Advanced payment details not found", 409)
        void_advance(session, shop_id, advance_id)
        return credit
    if credit.status in (VendorCreditStatus.DRAFT, VendorCreditStatus.VOID):
        raise DomainError("Only open vendor credits can be voided", 409)
    active_allocation = session.scalar(
        select(BillCreditAllocation.id).where(
            BillCreditAllocation.shop_id == shop_id,
            BillCreditAllocation.vendor_credit_id == credit.id,
            BillCreditAllocation.reversed_at.is_(None),
        ).limit(1)
    )
    if active_allocation is not None or credit.credits_remaining != credit.total:
        raise DomainError("Unapply all vendor credit allocations before voiding", 409)
    original = session.scalar(
        select(JournalEntry).where(
            JournalEntry.shop_id == shop_id,
            JournalEntry.source_type == "VENDOR_CREDIT",
            JournalEntry.source_id == credit.id,
            JournalEntry.kind == JournalKind.ORIGINAL,
        )
    )
    if original is None:
        raise DomainError("Vendor credit journal entry not found", 409)
    reverse_journal(
        session,
        original,
        entry_date=date.today(),
        memo=f"Void vendor credit {credit.credit_note_number}",
    )
    credit.credits_remaining = Decimal("0.00")
    credit.status = VendorCreditStatus.VOID
    session.flush()
    return credit


def list_open_vendor_credits(session: Session, shop_id: int, vendor_id: int) -> list[VendorCredit]:
    return session.scalars(
        select(VendorCredit).where(
            VendorCredit.shop_id == shop_id,
            VendorCredit.vendor_id == vendor_id,
            VendorCredit.credits_remaining > 0,
            VendorCredit.status.in_(
                (VendorCreditStatus.OPEN, VendorCreditStatus.PARTIALLY_APPLIED)
            ),
        )
    ).all()
