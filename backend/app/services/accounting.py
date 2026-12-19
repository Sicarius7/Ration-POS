from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import JournalEntry, JournalKind, JournalLine
from app.services.calculations import money
from app.services.common import DomainError


@dataclass(frozen=True)
class PostingLine:
    account_id: int
    debit: Decimal = Decimal("0.00")
    credit: Decimal = Decimal("0.00")
    memo: str | None = None


def post_journal(
    session: Session,
    *,
    shop_id: int,
    source_type: str,
    source_id: int,
    entry_date: date,
    lines: list[PostingLine],
    memo: str | None = None,
    kind: JournalKind = JournalKind.ORIGINAL,
    reverses_entry_id: int | None = None,
) -> JournalEntry:
    normalized = [
        PostingLine(
            account_id=line.account_id,
            debit=money(line.debit),
            credit=money(line.credit),
            memo=line.memo,
        )
        for line in lines
        if money(line.debit) or money(line.credit)
    ]
    debit_total = sum((line.debit for line in normalized), Decimal("0.00"))
    credit_total = sum((line.credit for line in normalized), Decimal("0.00"))
    if not normalized or debit_total <= 0 or debit_total != credit_total:
        raise DomainError("Journal entry must contain equal positive debits and credits", 422)
    if any((line.debit > 0) == (line.credit > 0) for line in normalized):
        raise DomainError("Each journal line must have exactly one positive side", 422)

    entry = JournalEntry(
        shop_id=shop_id,
        source_type=source_type,
        source_id=source_id,
        kind=kind,
        entry_date=entry_date,
        memo=memo,
        reverses_entry_id=reverses_entry_id,
    )
    session.add(entry)
    session.flush()
    session.add_all(
        [
            JournalLine(
                shop_id=shop_id,
                journal_entry_id=entry.id,
                account_id=line.account_id,
                debit=line.debit,
                credit=line.credit,
                memo=line.memo,
            )
            for line in normalized
        ]
    )
    session.flush()
    return entry


def reverse_journal(
    session: Session, entry: JournalEntry, *, entry_date: date, memo: str | None = None
) -> JournalEntry:
    locked = session.scalar(
        select(JournalEntry)
        .where(JournalEntry.id == entry.id, JournalEntry.shop_id == entry.shop_id)
        .with_for_update()
    )
    if locked is None:
        raise DomainError("Journal entry not found", 404)
    existing = session.scalar(
        select(JournalEntry).where(
            JournalEntry.shop_id == entry.shop_id,
            JournalEntry.source_type == entry.source_type,
            JournalEntry.source_id == entry.source_id,
            JournalEntry.kind == JournalKind.REVERSAL,
        )
    )
    if existing is not None:
        raise DomainError("Journal entry has already been reversed", 409)
    lines = session.scalars(
        select(JournalLine).where(
            JournalLine.shop_id == entry.shop_id,
            JournalLine.journal_entry_id == entry.id,
        )
    ).all()
    return post_journal(
        session,
        shop_id=entry.shop_id,
        source_type=entry.source_type,
        source_id=entry.source_id,
        entry_date=entry_date,
        lines=[
            PostingLine(
                account_id=line.account_id,
                debit=line.credit,
                credit=line.debit,
                memo=f"Reversal: {line.memo}" if line.memo else "Reversal",
            )
            for line in lines
        ],
        memo=memo or f"Reversal of {entry.source_type} {entry.source_id}",
        kind=JournalKind.REVERSAL,
        reverses_entry_id=entry.id,
    )
