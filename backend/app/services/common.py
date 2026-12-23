from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models import Address, AddressOwner, DocumentSequence, ShopDetails


class DomainError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def require_shop(session: Session, shop_id: int) -> ShopDetails:
    shop = session.scalar(
        select(ShopDetails).where(ShopDetails.id == shop_id, ShopDetails.deleted_at.is_(None))
    )
    if shop is None:
        raise DomainError("Shop not found", 404)
    return shop


def require_address(session: Session, shop_id: int, address_id: int) -> Address:
    address = session.scalar(
        select(Address).where(
            Address.shop_id == shop_id,
            Address.id == address_id,
            Address.deleted_at.is_(None),
        )
    )
    if address is None or address.owner_type != AddressOwner.SHOP or address.owner_id != shop_id:
        raise DomainError("Delivery address must belong to this shop", 422)
    return address


def document_snapshot(shop: ShopDetails, address: Address) -> tuple[dict, dict]:
    shop_snapshot = {
        "shop_name": shop.shop_name,
        "legal_name": shop.legal_name,
        "tax_registration_id": shop.tax_registration_id,
        "contact_email": shop.contact_email,
        "contact_phone": shop.contact_phone,
        "currency": shop.default_currency,
    }
    address_snapshot = {
        "label": address.label,
        "line1": address.line1,
        "line2": address.line2,
        "city": address.city,
        "state": address.state,
        "postal_code": address.postal_code,
        "country": address.country,
    }
    return shop_snapshot, address_snapshot


def next_document_number(
    session: Session, shop_id: int, document_type: str, scope_key: str = ""
) -> str:
    table = DocumentSequence.__table__
    values = {
        "shop_id": shop_id,
        "document_type": document_type,
        "scope_key": scope_key,
        "next_value": 1,
    }
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        statement = pg_insert(table).values(**values).on_conflict_do_nothing(
            index_elements=["shop_id", "document_type", "scope_key"]
        )
    elif dialect == "sqlite":
        statement = sqlite_insert(table).values(**values).on_conflict_do_nothing(
            index_elements=["shop_id", "document_type", "scope_key"]
        )
    else:
        raise DomainError(f"Unsupported database dialect for numbering: {dialect}", 500)
    session.execute(statement)
    sequence = session.scalar(
        select(DocumentSequence)
        .where(
            DocumentSequence.shop_id == shop_id,
            DocumentSequence.document_type == document_type,
            DocumentSequence.scope_key == scope_key,
        )
        .with_for_update()
    )
    if sequence is None:
        raise DomainError("Unable to allocate document number", 500)
    number = sequence.next_value
    sequence.next_value += 1
    session.flush()
    prefix = {
        "PO": "PO",
        "PR": "PR",
        "BILL": "BILL",
        "PAYMENT": "PAY",
        "CREDIT": "VC",
    }.get(document_type, document_type)
    return f"{prefix}-{number:06d}"


def decimal_value(value: Decimal | int | str) -> Decimal:
    if isinstance(value, float):
        raise TypeError("Float values are not supported for decimal calculations")
    return value if isinstance(value, Decimal) else Decimal(str(value))
