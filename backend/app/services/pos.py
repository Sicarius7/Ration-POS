from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import (
    Account,
    AccountType,
    InventoryBalance,
    InventoryMovement,
    Item,
    ItemIdentifier,
    JournalEntry,
    MovementKind,
    POSPayment,
    POSPaymentMethod,
    POSReturn,
    POSReturnItem,
    POSSale,
    POSSaleItem,
    POSSaleStatus,
    Unit,
)
from app.schemas import (
    POSPaymentInput,
    POSReturnInput,
    POSUnlinkedReturnInput,
    POSSaleCompleteInput,
    POSSaleInput,
)
from app.services.accounting import PostingLine, post_journal
from app.services.calculations import money
from app.services.common import DomainError, next_document_number, require_shop
from app.services.inventory import _post_inventory_movement


def _system_account(session: Session, shop_id: int, key: str) -> Account:
    account = session.scalar(
        select(Account).where(
            Account.shop_id == shop_id,
            Account.system_key == key,
            Account.deleted_at.is_(None),
        )
    )
    if account is None:
        raise DomainError(f"Required system account {key} is missing", 409)
    return account


def list_pos_items(
    session: Session, shop_id: int, *, q: str | None, limit: int = 30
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
        .where(
            Item.shop_id == shop_id,
            Item.deleted_at.is_(None),
            Item.sales_info_enabled.is_(True),
        )
    )
    token = q.strip() if q else ""
    if token:
        pattern = f"%{token}%"
        identifier_match = select(ItemIdentifier.id).where(
            ItemIdentifier.shop_id == shop_id,
            ItemIdentifier.item_id == Item.id,
            ItemIdentifier.identifier.ilike(pattern),
        ).exists()
        exact_identifier = select(ItemIdentifier.id).where(
            ItemIdentifier.shop_id == shop_id,
            ItemIdentifier.item_id == Item.id,
            func.lower(ItemIdentifier.identifier) == token.lower(),
        ).exists()
        statement = statement.where(
            or_(Item.name.ilike(pattern), Item.sku.ilike(pattern), identifier_match)
        ).order_by(
            exact_identifier.desc(),
            (func.lower(Item.sku) == token.lower()).desc(),
            Item.name,
            Item.id,
        )
    else:
        statement = statement.order_by(Item.name, Item.id)
    result = []
    for item, unit, balance in session.execute(statement.limit(limit)).all():
        on_hand = balance.on_hand if balance is not None else Decimal(0)
        quarantined = balance.quarantined if balance is not None else Decimal(0)
        result.append(
            {
                "id": item.id,
                "item_id": item.id,
                "name": item.name,
                "sku": item.sku,
                "is_returnable": item.is_returnable,
                "selling_price": format(item.selling_price or Decimal(0), "f"),
                "gst_rate_percent": format(item.gst_rate_percent, "f"),
                "unit_abbreviation": unit.abbreviation,
                "available": format(on_hand - quarantined, "f"),
            }
        )
    return result


def _sale_lines(
    session: Session,
    shop_id: int,
    sale_id: int,
    payload: POSSaleInput,
    price_snapshots: dict[int, tuple[Decimal, Decimal, int]] | None = None,
) -> tuple[list[POSSaleItem], Decimal, Decimal, Decimal]:
    item_ids = [line.item_id for line in payload.lines]
    if len(item_ids) != len(set(item_ids)):
        raise DomainError("An item may appear only once in a sale", 422)
    items = {
        item.id: item
        for item in session.scalars(
            select(Item).where(
                Item.shop_id == shop_id,
                Item.id.in_(item_ids),
                Item.deleted_at.is_(None),
            )
        ).all()
    }
    if len(items) != len(item_ids):
        raise DomainError("A sale item was not found in this shop", 404)
    sale_account = _system_account(session, shop_id, "SALES")
    line_values = []
    for line in payload.lines:
        item = items[line.item_id]
        if not item.sales_info_enabled or item.selling_price is None:
            raise DomainError(f"{item.name} is not enabled for sales", 409)
        rate, tax_rate, account_id = (price_snapshots or {}).get(
            item.id,
            (
                item.selling_price,
                item.gst_rate_percent,
                item.sales_account_id or sale_account.id,
            ),
        )
        account = session.scalar(
            select(Account).where(
                Account.shop_id == shop_id,
                Account.id == account_id,
                Account.deleted_at.is_(None),
            )
        )
        if account is None or account.account_type != AccountType.INCOME:
            raise DomainError(f"{item.name} has no active sales income account", 409)
        line_values.append(
            {
                "item": item,
                "quantity": line.quantity,
                "rate": rate,
                "tax_percent": tax_rate,
                "account_id": account_id,
            }
        )
    from app.models import DiscountScope, TaxLevel
    from app.services.calculations import calculate_document

    calculated = calculate_document(
        [
            {
                "quantity": value["quantity"],
                "rate": value["rate"],
                "tax_percent": value["tax_percent"],
            }
            for value in line_values
        ],
        tax_level=TaxLevel.ITEM,
        discount_scope=DiscountScope.NONE,
    )
    rows = [
        POSSaleItem(
            shop_id=shop_id,
            sale_id=sale_id,
            item_id=value["item"].id,
            sales_account_id=value["account_id"],
            quantity=value["quantity"],
            rate=value["rate"],
            gst_rate_percent=value["tax_percent"],
            line_amount=amounts["line_amount"],
            tax_amount=amounts["tax_amount"],
            unit_cost=Decimal("0"),
        )
        for value, amounts in zip(line_values, calculated["lines"])
    ]
    return rows, calculated["sub_total"], calculated["tax_amount"], calculated["total"]


def create_pos_sale(
    session: Session, shop_id: int, payload: POSSaleInput
) -> POSSale:
    require_shop(session, shop_id)
    sale = POSSale(
        shop_id=shop_id,
        sale_number=next_document_number(session, shop_id, "POS"),
        sale_date=payload.sale_date,
        customer_name=payload.customer_name,
        customer_phone=payload.customer_phone,
        status=POSSaleStatus.DRAFT,
    )
    session.add(sale)
    session.flush()
    lines, sale.sub_total, sale.tax_amount, sale.total = _sale_lines(
        session, shop_id, sale.id, payload
    )
    sale.balance_due = sale.total
    session.add_all(lines)
    session.flush()
    return sale


def update_pos_sale(
    session: Session, shop_id: int, sale_id: int, payload: POSSaleInput
) -> POSSale:
    sale = session.scalar(
        select(POSSale)
        .where(POSSale.shop_id == shop_id, POSSale.id == sale_id)
        .with_for_update()
    )
    if sale is None:
        raise DomainError("POS sale not found", 404)
    if sale.status != POSSaleStatus.DRAFT:
        raise DomainError("Only saved orders can be edited", 409)
    previous_lines = session.scalars(
        select(POSSaleItem).where(
            POSSaleItem.shop_id == shop_id, POSSaleItem.sale_id == sale_id
        )
    ).all()
    price_snapshots = {
        line.item_id: (line.rate, line.gst_rate_percent, line.sales_account_id)
        for line in previous_lines
    }
    from sqlalchemy import delete

    session.execute(
        delete(POSSaleItem).where(
            POSSaleItem.shop_id == shop_id, POSSaleItem.sale_id == sale_id
        )
    )
    sale.sale_date = payload.sale_date
    sale.customer_name = payload.customer_name
    sale.customer_phone = payload.customer_phone
    lines, sale.sub_total, sale.tax_amount, sale.total = _sale_lines(
        session, shop_id, sale.id, payload, price_snapshots
    )
    sale.balance_due = sale.total
    session.add_all(lines)
    session.flush()
    return sale


def _payment_lines(
    session: Session, shop_id: int, payments: list[POSPaymentInput]
) -> tuple[list[tuple[POSPaymentInput, Account, Decimal, datetime]], Decimal, list[PostingLine]]:
    payment_rows = []
    posting_lines = []
    total = Decimal("0.00")
    now = datetime.now(timezone.utc)
    for payment in payments:
        key = "CASH" if payment.method == POSPaymentMethod.CASH else "BANK"
        account = _system_account(session, shop_id, key)
        amount = money(payment.amount)
        total += amount
        payment_rows.append(
            (payment, account, amount, now)
        )
        posting_lines.append(
            PostingLine(account_id=account.id, debit=amount, memo=f"POS {payment.method.value} payment")
        )
    return payment_rows, total, posting_lines


def complete_pos_sale(
    session: Session,
    shop_id: int,
    sale_id: int,
    payload: POSSaleCompleteInput,
) -> POSSale:
    sale = session.scalar(
        select(POSSale)
        .where(POSSale.shop_id == shop_id, POSSale.id == sale_id)
        .with_for_update()
    )
    if sale is None:
        raise DomainError("POS sale not found", 404)
    if sale.status != POSSaleStatus.DRAFT:
        raise DomainError("Only saved orders can be checked out", 409)
    lines = session.scalars(
        select(POSSaleItem)
        .where(POSSaleItem.shop_id == shop_id, POSSaleItem.sale_id == sale.id)
        .order_by(POSSaleItem.item_id)
        .with_for_update()
    ).all()
    if not lines:
        raise DomainError("Add at least one item before checkout", 422)
    payment_rows, paid_total, journal_lines = _payment_lines(
        session, shop_id, payload.payments
    )
    if paid_total > sale.total:
        raise DomainError("Payments cannot exceed the sale total", 422)
    due = money(sale.total - paid_total)
    revenue_by_account: dict[int, Decimal] = defaultdict(Decimal)
    total_cogs = Decimal("0.00")

    for line in lines:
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
            raise DomainError("Sale item is no longer active", 409)
        balance = session.scalar(
            select(InventoryBalance)
            .where(
                InventoryBalance.shop_id == shop_id,
                InventoryBalance.item_id == line.item_id,
            )
            .with_for_update()
        )
        on_hand = balance.on_hand if balance is not None else Decimal(0)
        quarantined = balance.quarantined if balance is not None else Decimal(0)
        available = on_hand - quarantined
        if line.quantity > available:
            item = session.get(Item, line.item_id)
            raise DomainError(
                f"Not enough available stock for {item.name if item else 'an item'}", 409
            )
        stock_value = balance.stock_value if balance is not None else Decimal(0)
        value_amount = (
            stock_value
            if line.quantity == on_hand
            else money(stock_value * line.quantity / on_hand)
            if on_hand
            else Decimal("0.00")
        )
        unit_cost = (
            (value_amount / line.quantity).quantize(Decimal("0.0001"))
            if line.quantity
            else Decimal("0.0000")
        )
        line.unit_cost = unit_cost
        total_cogs += value_amount
        revenue_by_account[line.sales_account_id] += line.line_amount
        _post_inventory_movement(
            session,
            shop_id=shop_id,
            item_id=line.item_id,
            source_type="POS_SALE",
            source_id=sale.id,
            source_line_id=line.id,
            kind=MovementKind.ADJUSTMENT,
            quantity_delta=-line.quantity,
            quarantined_delta=Decimal("0"),
            value_delta=-value_amount,
        )

    if due:
        journal_lines.append(
            PostingLine(
                account_id=_system_account(session, shop_id, "ACCOUNTS_RECEIVABLE").id,
                debit=due,
                memo="POS amount due",
            )
        )
    journal_lines.extend(
        PostingLine(account_id=account_id, credit=amount, memo="POS sale")
        for account_id, amount in sorted(revenue_by_account.items())
        if amount
    )
    if sale.tax_amount:
        journal_lines.append(
            PostingLine(
                account_id=_system_account(session, shop_id, "GST_OUTPUT").id,
                credit=sale.tax_amount,
                memo="POS GST collected",
            )
        )
    if total_cogs:
        inventory_account = _system_account(session, shop_id, "INVENTORY")
        cogs_account = _system_account(session, shop_id, "COGS")
        journal_lines.extend(
            [
                PostingLine(account_id=cogs_account.id, debit=total_cogs, memo="POS cost of goods sold"),
                PostingLine(account_id=inventory_account.id, credit=total_cogs, memo="POS stock sold"),
            ]
        )
    journal = post_journal(
        session,
        shop_id=shop_id,
        source_type="POS_SALE",
        source_id=sale.id,
        entry_date=sale.sale_date,
        lines=journal_lines,
        memo=f"POS sale {sale.sale_number}",
    )
    sale.journal_entry_id = journal.id
    sale.balance_due = due
    sale.status = POSSaleStatus.COMPLETED
    sale.completed_at = datetime.now(timezone.utc)
    session.add_all(
        [
            POSPayment(
                shop_id=shop_id,
                sale_id=sale.id,
                method=payment.method,
                account_id=account.id,
                amount=amount,
                paid_at=paid_at,
                reference_number=payment.reference_number,
            )
            for payment, account, amount, paid_at in payment_rows
        ]
    )
    session.flush()
    return sale


def add_pos_payment(
    session: Session, shop_id: int, sale_id: int, payload: POSPaymentInput
) -> POSSale:
    sale = session.scalar(
        select(POSSale)
        .where(POSSale.shop_id == shop_id, POSSale.id == sale_id)
        .with_for_update()
    )
    if sale is None:
        raise DomainError("POS sale not found", 404)
    if sale.status != POSSaleStatus.COMPLETED:
        raise DomainError("Payments can only be added to completed sales", 409)
    amount = money(payload.amount)
    if amount > sale.balance_due:
        raise DomainError("Payment exceeds the remaining balance", 422)
    key = "CASH" if payload.method == POSPaymentMethod.CASH else "BANK"
    account = _system_account(session, shop_id, key)
    now = datetime.now(timezone.utc)
    payment = POSPayment(
        shop_id=shop_id,
        sale_id=sale.id,
        method=payload.method,
        account_id=account.id,
        amount=amount,
        paid_at=now,
        reference_number=payload.reference_number,
    )
    session.add(payment)
    session.flush()
    post_journal(
        session,
        shop_id=shop_id,
        source_type="POS_PAYMENT",
        source_id=payment.id,
        entry_date=now.date(),
        lines=[
            PostingLine(account_id=account.id, debit=amount, memo=f"POS {payload.method.value} payment"),
            PostingLine(
                account_id=_system_account(session, shop_id, "ACCOUNTS_RECEIVABLE").id,
                credit=amount,
                memo="POS balance collected",
            ),
        ],
        memo=f"Payment collected for {sale.sale_number}",
    )
    sale.balance_due = money(sale.balance_due - amount)
    session.flush()
    return sale


def create_pos_return(
    session: Session, shop_id: int, sale_id: int, payload: POSReturnInput
) -> POSReturn:
    sale = session.scalar(
        select(POSSale)
        .where(POSSale.shop_id == shop_id, POSSale.id == sale_id)
        .with_for_update()
    )
    if sale is None:
        raise DomainError("POS sale not found", 404)
    if sale.status != POSSaleStatus.COMPLETED:
        raise DomainError("Only completed sales can be returned", 409)
    requested_ids = [line.sale_item_id for line in payload.lines]
    if len(requested_ids) != len(set(requested_ids)):
        raise DomainError("A sale item may appear only once in a return", 422)
    sale_items = {
        line.id: line
        for line in session.scalars(
            select(POSSaleItem)
            .where(
                POSSaleItem.shop_id == shop_id,
                POSSaleItem.sale_id == sale.id,
                POSSaleItem.id.in_(requested_ids),
            )
            .with_for_update()
        ).all()
    }
    if len(sale_items) != len(requested_ids):
        raise DomainError("A return item does not belong to this sale", 422)

    returned = {
        sale_item_id: (quantity, amount, tax_amount)
        for sale_item_id, quantity, amount, tax_amount in session.execute(
            select(
                POSReturnItem.sale_item_id,
                func.sum(POSReturnItem.quantity),
                func.sum(POSReturnItem.line_amount),
                func.sum(POSReturnItem.tax_amount),
            )
            .join(
                POSReturn,
                (POSReturn.shop_id == POSReturnItem.shop_id)
                & (POSReturn.id == POSReturnItem.return_id),
            )
            .where(POSReturn.shop_id == shop_id, POSReturn.sale_id == sale.id)
            .group_by(POSReturnItem.sale_item_id)
        ).all()
    }
    item_rows = []
    total = Decimal("0.00")
    inventory_value = Decimal("0.00")
    for requested in payload.lines:
        sale_item = sale_items[requested.sale_item_id]
        sold_item = session.scalar(
            select(Item).where(
                Item.shop_id == shop_id,
                Item.id == sale_item.item_id,
            )
        )
        if sold_item is None or not sold_item.is_returnable:
            raise DomainError("This item cannot be returned", 409)
        previous_quantity, previous_amount, previous_tax = returned.get(
            sale_item.id, (Decimal(0), Decimal(0), Decimal(0))
        )
        remaining = sale_item.quantity - previous_quantity
        if requested.quantity > remaining:
            raise DomainError("Return quantity exceeds the unreturned sale quantity", 409)
        cumulative_quantity = previous_quantity + requested.quantity
        cumulative_share = min(
            Decimal(1), cumulative_quantity / sale_item.quantity
        )
        cumulative_amount = (
            sale_item.line_amount
            if cumulative_share == 1
            else money(sale_item.line_amount * cumulative_share)
        )
        cumulative_tax = (
            sale_item.tax_amount
            if cumulative_share == 1
            else money(sale_item.tax_amount * cumulative_share)
        )
        line_amount = money(cumulative_amount - previous_amount)
        tax_amount = money(cumulative_tax - previous_tax)
        unit_cost = sale_item.unit_cost
        inventory_value += money(unit_cost * requested.quantity)
        total += line_amount + tax_amount
        item_rows.append(
            {
                "sale_item": sale_item,
                "sale_item_id": sale_item.id,
                "item_id": sale_item.item_id,
                "sales_account_id": sale_item.sales_account_id,
                "quantity": requested.quantity,
                "reason": requested.reason,
                "restock": requested.restock,
                "rate": sale_item.rate,
                "gst_rate_percent": sale_item.gst_rate_percent,
                "line_amount": line_amount,
                "tax_amount": tax_amount,
                "unit_cost": unit_cost,
            }
        )
    total = money(total)
    if total <= 0:
        raise DomainError("Return amount must be greater than zero", 422)
    balance_adjusted = min(total, sale.balance_due)
    refund_amount = money(total - balance_adjusted)
    sale.balance_due = money(sale.balance_due - balance_adjusted)

    return _post_pos_return(
        session,
        shop_id=shop_id,
        sale_id=sale.id,
        return_date=payload.return_date,
        item_rows=item_rows,
        total=total,
        refund_amount=refund_amount,
        balance_adjusted=balance_adjusted,
    )


def _post_pos_return(
    session: Session,
    *,
    shop_id: int,
    sale_id: int | None,
    return_date: date,
    item_rows: list[dict],
    total: Decimal,
    refund_amount: Decimal,
    balance_adjusted: Decimal,
) -> POSReturn:
    record = POSReturn(
        shop_id=shop_id,
        sale_id=sale_id,
        return_number=next_document_number(session, shop_id, "POS_RETURN"),
        return_date=return_date,
        total=total,
        refund_amount=refund_amount,
        balance_adjusted=balance_adjusted,
    )
    session.add(record)
    session.flush()
    return_item_records = [
        POSReturnItem(
            shop_id=shop_id,
            return_id=record.id,
            sale_item_id=value["sale_item_id"],
            item_id=value["item_id"],
            sales_account_id=value["sales_account_id"],
            quantity=value["quantity"],
            reason=value["reason"],
            restock=value["restock"],
            rate=value["rate"],
            gst_rate_percent=value["gst_rate_percent"],
            line_amount=value["line_amount"],
            tax_amount=value["tax_amount"],
            unit_cost=value["unit_cost"],
        )
        for value in item_rows
    ]
    session.add_all(return_item_records)
    session.flush()
    return_lines_by_account: dict[int, Decimal] = defaultdict(Decimal)
    total_tax = Decimal("0.00")
    inventory_value = Decimal("0.00")
    for value, return_item in zip(item_rows, return_item_records):
        return_lines_by_account[value["sales_account_id"]] += value["line_amount"]
        total_tax += value["tax_amount"]
        inventory_value += money(value["unit_cost"] * value["quantity"])
        _post_inventory_movement(
            session,
            shop_id=shop_id,
            item_id=value["item_id"],
            source_type="POS_RETURN",
            source_id=record.id,
            source_line_id=return_item.id,
            kind=MovementKind.ADJUSTMENT,
            quantity_delta=value["quantity"],
            quarantined_delta=(
                Decimal("0") if value["restock"] else value["quantity"]
            ),
            value_delta=money(value["unit_cost"] * value["quantity"]),
        )

    journal_lines = [
        PostingLine(account_id=account_id, debit=amount, memo="POS sales return")
        for account_id, amount in sorted(return_lines_by_account.items())
        if amount
    ]
    if total_tax:
        journal_lines.append(
            PostingLine(
                account_id=_system_account(session, shop_id, "GST_OUTPUT").id,
                debit=total_tax,
                memo="Reverse GST on POS return",
            )
        )
    if balance_adjusted:
        journal_lines.append(
            PostingLine(
                account_id=_system_account(session, shop_id, "ACCOUNTS_RECEIVABLE").id,
                credit=balance_adjusted,
                memo="Reduce amount due for POS return",
            )
        )
    if refund_amount:
        journal_lines.append(
            PostingLine(
                account_id=_system_account(session, shop_id, "CASH").id,
                credit=refund_amount,
                memo="Cash refund",
            )
        )
    if inventory_value:
        journal_lines.extend(
            [
                PostingLine(
                    account_id=_system_account(session, shop_id, "INVENTORY").id,
                    debit=inventory_value,
                    memo="Returned goods",
                ),
                PostingLine(
                    account_id=_system_account(session, shop_id, "COGS").id,
                    credit=inventory_value,
                    memo="Reverse cost of returned goods",
                ),
            ]
        )
    journal = post_journal(
        session,
        shop_id=shop_id,
        source_type="POS_RETURN",
        source_id=record.id,
        entry_date=return_date,
        lines=journal_lines,
        memo=f"POS return {record.return_number}",
    )
    record.journal_entry_id = journal.id
    session.flush()
    return record


def create_pos_return_without_sale(
    session: Session, shop_id: int, payload: POSUnlinkedReturnInput
) -> POSReturn:
    require_shop(session, shop_id)
    item_ids = [line.item_id for line in payload.lines]
    if len(item_ids) != len(set(item_ids)):
        raise DomainError("An item may appear only once in a return", 422)
    items = {
        item.id: item
        for item in session.scalars(
            select(Item)
            .where(
                Item.shop_id == shop_id,
                Item.id.in_(item_ids),
                Item.deleted_at.is_(None),
            )
            .order_by(Item.id)
            .with_for_update()
        ).all()
    }
    if len(items) != len(item_ids):
        raise DomainError("A return item was not found in this shop", 404)
    default_sales_account = _system_account(session, shop_id, "SALES")
    item_rows = []
    total = Decimal("0.00")
    for requested in sorted(payload.lines, key=lambda line: line.item_id):
        item = items[requested.item_id]
        if not item.is_returnable:
            raise DomainError(f"{item.name} cannot be returned", 409)
        if not item.sales_info_enabled or item.selling_price is None:
            raise DomainError(f"{item.name} is not enabled for sales", 409)
        sales_account_id = item.sales_account_id or default_sales_account.id
        sales_account = session.scalar(
            select(Account).where(
                Account.shop_id == shop_id,
                Account.id == sales_account_id,
                Account.deleted_at.is_(None),
            )
        )
        if sales_account is None or sales_account.account_type != AccountType.INCOME:
            raise DomainError(f"{item.name} has no active sales income account", 409)

        balance = session.scalar(
            select(InventoryBalance)
            .where(
                InventoryBalance.shop_id == shop_id,
                InventoryBalance.item_id == item.id,
            )
            .with_for_update()
        )
        on_hand = balance.on_hand if balance is not None else Decimal(0)
        stock_value = balance.stock_value if balance is not None else Decimal(0)
        unit_cost = (
            (stock_value / on_hand).quantize(Decimal("0.0001"))
            if on_hand > 0
            else (item.cost_price or Decimal(0)).quantize(Decimal("0.0001"))
        )
        line_amount = money(requested.quantity * item.selling_price)
        tax_amount = money(line_amount * item.gst_rate_percent / Decimal(100))
        total += line_amount + tax_amount
        item_rows.append(
            {
                "sale_item_id": None,
                "item_id": item.id,
                "sales_account_id": sales_account_id,
                "quantity": requested.quantity,
                "reason": requested.reason,
                "restock": requested.restock,
                "rate": item.selling_price,
                "gst_rate_percent": item.gst_rate_percent,
                "line_amount": line_amount,
                "tax_amount": tax_amount,
                "unit_cost": unit_cost,
            }
        )
    total = money(total)
    if total <= 0:
        raise DomainError("Return amount must be greater than zero", 422)
    return _post_pos_return(
        session,
        shop_id=shop_id,
        sale_id=None,
        return_date=payload.return_date,
        item_rows=item_rows,
        total=total,
        refund_amount=total,
        balance_adjusted=Decimal("0.00"),
    )
