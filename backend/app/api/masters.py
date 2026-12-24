from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.utils import model_dict
from app.core.database import get_db
from app.models import (
    Account,
    Address,
    AddressOwner,
    Brand,
    Category,
    Manufacturer,
    ShipmentPreference,
    ShopDetails,
    TaxCode,
    Unit,
    Vendor,
)
from app.schemas import (
    AccountInput,
    AddressInput,
    NameInput,
    ShopCreate,
    ShopUpdate,
    TaxCodeInput,
    UnitInput,
    VendorInput,
)
from app.services.common import DomainError, require_shop
from app.services.audit import record_audit_log
from app.services.items import restore_master, soft_delete_master
from app.services.masters import create_master, create_shop_with_accounts, list_masters, update_master

router = APIRouter()

MASTER_CONFIG = {
    "accounts": (Account, AccountInput),
    "vendors": (Vendor, VendorInput),
    "manufacturers": (Manufacturer, NameInput),
    "brands": (Brand, NameInput),
    "categories": (Category, NameInput),
    "units": (Unit, UnitInput),
    "shipment-preferences": (ShipmentPreference, NameInput),
    "tax-codes": (TaxCode, TaxCodeInput),
}


def _parse_master_payload(kind: str, values: dict):
    schema = MASTER_CONFIG[kind][1]
    try:
        return schema.model_validate(values)
    except ValidationError as error:
        raise RequestValidationError(error.errors()) from error


def _master_audit_type(kind: str) -> str:
    return kind.replace("-", "_").upper().removesuffix("S")


@router.post("/shops", status_code=201)
def create_shop(payload: ShopCreate, session: Session = Depends(get_db)):
    with session.begin():
        shop = create_shop_with_accounts(session, payload.model_dump())
    return shop


@router.get("/shops")
def list_shops(
    q: str | None = None,
    session: Session = Depends(get_db),
):
    statement = select(ShopDetails).where(ShopDetails.deleted_at.is_(None))
    if q:
        statement = statement.where(ShopDetails.shop_name.ilike(f"%{q.strip()}%"))
    return session.scalars(statement.order_by(ShopDetails.id)).all()


@router.get("/shops/{shop_id}")
def get_shop(shop_id: int, session: Session = Depends(get_db)):
    return require_shop(session, shop_id)


@router.patch("/shops/{shop_id}")
def update_shop(shop_id: int, payload: ShopUpdate, session: Session = Depends(get_db)):
    values = payload.model_dump(exclude_unset=True)
    with session.begin():
        shop = require_shop(session, shop_id)
        if "default_address_id" in values and values["default_address_id"] is not None:
            address = session.scalar(
                select(Address).where(
                    Address.shop_id == shop_id,
                    Address.id == values["default_address_id"],
                    Address.deleted_at.is_(None),
                    Address.owner_type == AddressOwner.SHOP,
                    Address.owner_id == shop_id,
                )
            )
            if address is None:
                raise DomainError("Default address must belong to this shop", 422)
        for key, value in values.items():
            setattr(shop, key, value)
        session.flush()
    return shop


@router.delete("/shops/{shop_id}", status_code=204)
def delete_shop(shop_id: int, session: Session = Depends(get_db)):
    from app.models import Bill, PaymentMade, PurchaseOrder, PurchaseReceive, VendorAdvance, VendorCredit

    with session.begin():
        shop = require_shop(session, shop_id)
        for model in (PurchaseOrder, PurchaseReceive, Bill, PaymentMade, VendorCredit, VendorAdvance):
            if session.scalar(select(model.id).where(model.shop_id == shop_id).limit(1)) is not None:
                raise DomainError("Shop has transactional records and cannot be deleted", 409)
        shop.deleted_at = datetime.now(timezone.utc)


@router.post("/shops/{shop_id}/addresses", status_code=201)
def create_address(shop_id: int, payload: AddressInput, session: Session = Depends(get_db)):
    values = payload.model_dump()
    with session.begin():
        require_shop(session, shop_id)
        if payload.owner_type == AddressOwner.SHOP:
            if payload.owner_id != shop_id:
                raise DomainError("Shop address owner_id must match the URL shop", 422)
        elif payload.owner_type == AddressOwner.VENDOR:
            if session.scalar(
                select(Vendor.id).where(
                    Vendor.shop_id == shop_id,
                    Vendor.id == payload.owner_id,
                    Vendor.deleted_at.is_(None),
                )
            ) is None:
                raise DomainError("Address vendor not found in this shop", 422)
        else:
            raise DomainError("Customer addresses are outside v1 scope", 422)
        address = Address(shop_id=shop_id, **values)
        if address.is_default:
            session.query(Address).filter(
                Address.shop_id == shop_id,
                Address.owner_type == address.owner_type,
                Address.owner_id == address.owner_id,
                Address.is_default.is_(True),
                Address.deleted_at.is_(None),
            ).update({"is_default": False}, synchronize_session=False)
        session.add(address)
        session.flush()
        if address.owner_type == AddressOwner.SHOP and address.is_default:
            shop = session.get(ShopDetails, shop_id)
            if shop is None:
                raise DomainError("Shop not found", 404)
            shop.default_address_id = address.id
        record_audit_log(
            session, shop_id=shop_id, entity_type="ADDRESS",
            entity_id=address.id, action="CREATED", before=None,
            after=model_dict(address),
            parent_entity_type="VENDOR" if address.owner_type == AddressOwner.VENDOR else None,
            parent_entity_id=address.owner_id if address.owner_type == AddressOwner.VENDOR else None,
        )
    return address


@router.get("/shops/{shop_id}/addresses")
def list_addresses(
    shop_id: int,
    owner_type: AddressOwner | None = None,
    owner_id: int | None = None,
    q: str | None = None,
    session: Session = Depends(get_db),
):
    require_shop(session, shop_id)
    statement = select(Address).where(
        Address.shop_id == shop_id, Address.deleted_at.is_(None)
    )
    if owner_type is not None:
        statement = statement.where(Address.owner_type == owner_type)
    if owner_id is not None:
        statement = statement.where(Address.owner_id == owner_id)
    if q:
        statement = statement.where(Address.label.ilike(f"%{q.strip()}%"))
    return session.scalars(statement.order_by(Address.id)).all()


@router.put("/shops/{shop_id}/addresses/{address_id}")
def update_address(
    shop_id: int,
    address_id: int,
    payload: AddressInput,
    session: Session = Depends(get_db),
):
    values = payload.model_dump()
    with session.begin():
        require_shop(session, shop_id)
        address = session.scalar(
            select(Address).where(
                Address.shop_id == shop_id,
                Address.id == address_id,
                Address.deleted_at.is_(None),
            ).with_for_update()
        )
        if address is None:
            raise DomainError("Address not found", 404)
        before = model_dict(address)
        if payload.owner_type == AddressOwner.SHOP:
            if payload.owner_id != shop_id:
                raise DomainError("Shop address owner_id must match the URL shop", 422)
        elif payload.owner_type == AddressOwner.VENDOR:
            if session.scalar(
                select(Vendor.id).where(
                    Vendor.shop_id == shop_id,
                    Vendor.id == payload.owner_id,
                    Vendor.deleted_at.is_(None),
                )
            ) is None:
                raise DomainError("Address vendor not found in this shop", 422)
        else:
            raise DomainError("Customer addresses are outside v1 scope", 422)
        if values["is_default"]:
            session.query(Address).filter(
                Address.shop_id == shop_id,
                Address.owner_type == payload.owner_type,
                Address.owner_id == payload.owner_id,
                Address.id != address_id,
                Address.deleted_at.is_(None),
            ).update({"is_default": False}, synchronize_session=False)
        for key, value in values.items():
            setattr(address, key, value)
        if address.owner_type == AddressOwner.SHOP:
            shop = session.get(ShopDetails, shop_id)
            if shop is None:
                raise DomainError("Shop not found", 404)
            shop.default_address_id = address.id if address.is_default else (
                None if shop.default_address_id == address.id else shop.default_address_id
            )
        session.flush()
        record_audit_log(
            session, shop_id=shop_id, entity_type="ADDRESS",
            entity_id=address.id, action="UPDATED",
            before=before,
            after=model_dict(address),
            parent_entity_type="VENDOR" if address.owner_type == AddressOwner.VENDOR else None,
            parent_entity_id=address.owner_id if address.owner_type == AddressOwner.VENDOR else None,
        )
    return address


@router.delete("/shops/{shop_id}/addresses/{address_id}", status_code=204)
def delete_address(shop_id: int, address_id: int, session: Session = Depends(get_db)):
    with session.begin():
        address = session.scalar(
            select(Address).where(
                Address.shop_id == shop_id,
                Address.id == address_id,
                Address.deleted_at.is_(None),
            ).with_for_update()
        )
        if address is None:
            raise DomainError("Address not found", 404)
        if session.scalar(
            select(ShopDetails.id).where(
                ShopDetails.id == shop_id,
                ShopDetails.default_address_id == address_id,
            )
        ) is not None:
            raise DomainError("Default shop address cannot be deleted", 409)
        before = model_dict(address)
        address.deleted_at = datetime.now(timezone.utc)
        record_audit_log(
            session, shop_id=shop_id, entity_type="ADDRESS",
            entity_id=address.id, action="ARCHIVED",
            before=before, after=model_dict(address),
            parent_entity_type="VENDOR" if address.owner_type == AddressOwner.VENDOR else None,
            parent_entity_id=address.owner_id if address.owner_type == AddressOwner.VENDOR else None,
        )


@router.post("/shops/{shop_id}/masters/{kind}", status_code=201)
def create_master_record(
    shop_id: int,
    kind: str,
    payload: dict,
    session: Session = Depends(get_db),
):
    if kind not in MASTER_CONFIG:
        raise DomainError("Unknown master-data type", 404)
    if kind == "units":
        raise DomainError("Units are predefined and cannot be created", 409)
    model, _ = MASTER_CONFIG[kind]
    parsed_payload = _parse_master_payload(kind, payload)
    values = parsed_payload.model_dump()
    with session.begin():
        require_shop(session, shop_id)
        record = create_master(session, model, shop_id, values)
        record_audit_log(
            session, shop_id=shop_id, entity_type=_master_audit_type(kind),
            entity_id=record.id, action="CREATED", before=None, after=model_dict(record),
        )
    return record


@router.get("/shops/{shop_id}/masters/{kind}")
def list_master_records(
    shop_id: int,
    kind: str,
    q: str | None = None,
    archived: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
):
    if kind not in MASTER_CONFIG:
        raise DomainError("Unknown master-data type", 404)
    require_shop(session, shop_id)
    return list_masters(
        session, MASTER_CONFIG[kind][0], shop_id, query=q, limit=limit, offset=offset,
        archived=archived,
    )


@router.get("/shops/{shop_id}/masters/{kind}/{record_id}")
def get_master_record(
    shop_id: int, kind: str, record_id: int, session: Session = Depends(get_db)
):
    if kind not in MASTER_CONFIG:
        raise DomainError("Unknown master-data type", 404)
    model = MASTER_CONFIG[kind][0]
    record = session.scalar(
        select(model).where(
            model.shop_id == shop_id, model.id == record_id, model.deleted_at.is_(None)
        )
    )
    if record is None:
        raise DomainError("Record not found", 404)
    return record


@router.put("/shops/{shop_id}/masters/{kind}/{record_id}")
def update_master_record(
    shop_id: int,
    kind: str,
    record_id: int,
    payload: dict,
    session: Session = Depends(get_db),
):
    if kind not in MASTER_CONFIG:
        raise DomainError("Unknown master-data type", 404)
    if kind == "units":
        raise DomainError("Units are predefined and cannot be changed", 409)
    model, _ = MASTER_CONFIG[kind]
    parsed_payload = _parse_master_payload(kind, payload)
    values = parsed_payload.model_dump()
    with session.begin():
        existing = session.scalar(
            select(model).where(
                model.shop_id == shop_id,
                model.id == record_id,
                model.deleted_at.is_(None),
            )
        )
        before = model_dict(existing) if existing else None
        record = update_master(session, model, shop_id, record_id, values)
        record_audit_log(
            session, shop_id=shop_id, entity_type=_master_audit_type(kind),
            entity_id=record.id, action="UPDATED",
            before=before, after=model_dict(record),
        )
    return record


@router.delete("/shops/{shop_id}/masters/{kind}/{record_id}", status_code=204)
def delete_master_record(
    shop_id: int, kind: str, record_id: int, session: Session = Depends(get_db)
):
    if kind not in MASTER_CONFIG:
        raise DomainError("Unknown master-data type", 404)
    if kind == "units":
        raise DomainError("Predefined units cannot be archived", 409)
    with session.begin():
        model = MASTER_CONFIG[kind][0]
        existing = session.scalar(
            select(model).where(
                model.shop_id == shop_id,
                model.id == record_id,
                model.deleted_at.is_(None),
            )
        )
        before = model_dict(existing) if existing else None
        record = soft_delete_master(session, model, shop_id, record_id)
        record_audit_log(
            session, shop_id=shop_id, entity_type=_master_audit_type(kind),
            entity_id=record.id, action="ARCHIVED",
            before=before, after=model_dict(record),
        )


@router.post("/shops/{shop_id}/masters/{kind}/{record_id}/restore")
def restore_master_record(
    shop_id: int, kind: str, record_id: int, session: Session = Depends(get_db)
):
    if kind not in MASTER_CONFIG:
        raise DomainError("Unknown master-data type", 404)
    if kind == "units":
        raise DomainError("Units are predefined and cannot be changed", 409)
    with session.begin():
        require_shop(session, shop_id)
        model = MASTER_CONFIG[kind][0]
        existing = session.scalar(
            select(model).where(
                model.shop_id == shop_id,
                model.id == record_id,
                model.deleted_at.is_not(None),
            )
        )
        before = model_dict(existing) if existing else None
        record = restore_master(session, model, shop_id, record_id)
        record_audit_log(
            session, shop_id=shop_id, entity_type=_master_audit_type(kind),
            entity_id=record.id, action="RESTORED",
            before=before, after=model_dict(record),
        )
    return record
