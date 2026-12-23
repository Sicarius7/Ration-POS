from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import Account, AccountType, ShopDetails
from app.services.common import DomainError
from app.services.units import seed_predefined_units

SYSTEM_ACCOUNTS = (
    ("ACCOUNTS_PAYABLE", "2000", "Accounts Payable", AccountType.LIABILITY),
    ("CASH", "1000", "Cash", AccountType.ASSET),
    ("BANK", "1010", "Bank", AccountType.ASSET),
    ("ACCOUNTS_RECEIVABLE", "1100", "Accounts Receivable", AccountType.ASSET),
    ("INVENTORY", "1200", "Inventory", AccountType.ASSET),
    ("GST_INPUT", "1300", "Input GST", AccountType.ASSET),
    ("GST_OUTPUT", "2100", "Output GST", AccountType.LIABILITY),
    ("VENDOR_ADVANCES", "1400", "Vendor Advances", AccountType.ASSET),
    ("OPENING_BALANCE_EQUITY", "3000", "Opening Balance Equity", AccountType.EQUITY),
    ("SALES", "4000", "Sales", AccountType.INCOME),
    ("INVENTORY_ADJUSTMENT_GAIN", "4200", "Inventory Adjustment Gain", AccountType.INCOME),
    ("COGS", "5100", "Cost of Goods Sold", AccountType.EXPENSE),
    ("PURCHASES", "5000", "Purchases", AccountType.EXPENSE),
    ("INVENTORY_LOSS", "5200", "Inventory Loss / Damaged Goods", AccountType.EXPENSE),
)


def create_shop_with_accounts(session: Session, values: dict) -> ShopDetails:
    shop = ShopDetails(**values)
    session.add(shop)
    session.flush()
    seed_predefined_units(session, shop.id)
    session.add_all(
        [
            Account(
                shop_id=shop.id,
                system_key=system_key,
                code=code,
                name=name,
                account_type=account_type,
                is_system=True,
                description="System account; cannot be deleted",
            )
            for system_key, code, name, account_type in SYSTEM_ACCOUNTS
        ]
    )
    session.flush()
    return shop


def create_master(session: Session, model: type, shop_id: int, values: dict):
    cleaned = dict(values)
    if "name" in cleaned and isinstance(cleaned["name"], str):
        cleaned["name"] = cleaned["name"].strip()
        if not cleaned["name"]:
            raise DomainError("Name cannot be blank", 422)
        if hasattr(model, "name"):
            duplicate = session.scalar(
                select(model.id).where(
                    model.shop_id == shop_id,
                    func.lower(model.name) == cleaned["name"].lower(),
                    model.deleted_at.is_(None),
                ).limit(1)
            )
            if duplicate is not None:
                raise DomainError(f"{model.__tablename__} name already exists", 409)
    for code_field in ("code", "abbreviation"):
        if code_field in cleaned and isinstance(cleaned[code_field], str):
            cleaned[code_field] = cleaned[code_field].strip()
            duplicate = session.scalar(
                select(model.id).where(
                    model.shop_id == shop_id,
                    func.lower(getattr(model, code_field)) == cleaned[code_field].lower(),
                    model.deleted_at.is_(None),
                ).limit(1)
            )
            if duplicate is not None:
                raise DomainError(f"{code_field} already exists in this shop", 409)
    if model is Account and cleaned.get("is_system"):
        raise DomainError("System accounts are created by the server", 422)
    if model.__tablename__ == "tax_codes" and cleaned.get("account_id") is not None:
        account = session.scalar(
            select(Account).where(
                Account.shop_id == shop_id,
                Account.id == cleaned["account_id"],
                Account.deleted_at.is_(None),
            )
        )
        if account is None:
            raise DomainError("Tax account not found in this shop", 422)
    if model.__tablename__ == "categories" and cleaned.get("parent_id") is not None:
        parent = session.scalar(
            select(model).where(
                model.shop_id == shop_id,
                model.id == cleaned["parent_id"],
                model.deleted_at.is_(None),
            )
        )
        if parent is None:
            raise DomainError("Parent category not found in this shop", 422)
    record = model(shop_id=shop_id, **cleaned)
    session.add(record)
    session.flush()
    return record


def update_master(
    session: Session, model: type, shop_id: int, record_id: int, values: dict
):
    record = session.scalar(
        select(model).where(
            model.shop_id == shop_id,
            model.id == record_id,
            model.deleted_at.is_(None),
        ).with_for_update()
    )
    if record is None:
        raise DomainError("Record not found", 404)
    if model is Account and record.is_system:
        raise DomainError("System accounts cannot be changed", 409)
    for key, value in values.items():
        if key in {"is_system", "system_key", "shop_id", "id"}:
            raise DomainError(f"{key} cannot be changed", 422)
        if key == "name" and isinstance(value, str):
            value = value.strip()
            if not value:
                raise DomainError("Name cannot be blank", 422)
            duplicate = session.scalar(
                select(model.id).where(
                    model.shop_id == shop_id,
                    model.id != record_id,
                    func.lower(model.name) == value.lower(),
                    model.deleted_at.is_(None),
                ).limit(1)
            )
            if duplicate is not None:
                raise DomainError(f"{model.__tablename__} name already exists", 409)
        setattr(record, key, value)
    session.flush()
    return record


def list_masters(
    session: Session,
    model: type,
    shop_id: int,
    *,
    query: str | None,
    limit: int,
    offset: int,
    archived: bool = False,
):
    deletion_filter = model.deleted_at.is_not(None) if archived else model.deleted_at.is_(None)
    statement = select(model).where(model.shop_id == shop_id, deletion_filter)
    if query:
        searchable = [getattr(model, "name")] if hasattr(model, "name") else []
        if hasattr(model, "code"):
            searchable.append(getattr(model, "code"))
        if hasattr(model, "abbreviation"):
            searchable.append(getattr(model, "abbreviation"))
        if searchable:
            statement = statement.where(
                or_(*(column.ilike(f"%{query.strip()}%") for column in searchable))
            )
    return session.scalars(statement.order_by(model.id).limit(limit).offset(offset)).all()
