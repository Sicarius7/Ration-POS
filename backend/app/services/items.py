from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import (
    Account,
    Brand,
    Bill,
    BillItem,
    BillStatus,
    Category,
    Item,
    ItemIdentifier,
    ItemMedia,
    InventoryBalance,
    InventoryMovement,
    Manufacturer,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseOrderStatus,
    PurchaseReceive,
    POSSaleItem,
    POSReturnItem,
    ShipmentPreference,
    Unit,
    TaxCode,
    Vendor,
    VendorCredit,
    VendorCreditItem,
    VendorCreditStatus,
)
from app.schemas import ItemInput
from app.services.common import DomainError
from app.services.units import validate_purchase_conversion


def _active_master(session: Session, model: type, shop_id: int, master_id: int | None):
    if master_id is None:
        return None
    record = session.scalar(
        select(model).where(
            model.id == master_id,
            model.shop_id == shop_id,
            model.deleted_at.is_(None),
        )
    )
    if record is None:
        raise DomainError(f"{model.__tablename__} record not found in this shop", 422)
    return record


def _create_inline(session: Session, model: type, shop_id: int, values: dict):
    normalized_name = values["name"].strip()
    existing = session.scalar(
        select(model).where(
            model.shop_id == shop_id,
            func.lower(model.name) == normalized_name.lower(),
            model.deleted_at.is_(None),
        )
    )
    if existing is not None:
        raise DomainError(f"{model.__tablename__} name already exists", 409)
    record = model(shop_id=shop_id, **{**values, "name": normalized_name})
    session.add(record)
    session.flush()
    return record


def _resolve_optional(
    session: Session,
    *,
    shop_id: int,
    model: type,
    selected_id: int | None,
    inline_values: dict | None,
) -> int | None:
    if selected_id is not None:
        return _active_master(session, model, shop_id, selected_id).id
    if inline_values is None:
        return None
    return _create_inline(session, model, shop_id, inline_values).id


def _check_identifiers(
    session: Session, shop_id: int, identifiers: list[str], exclude_item_id: int | None = None
) -> list[str]:
    cleaned = [identifier.strip() for identifier in identifiers]
    if any(not identifier for identifier in cleaned):
        raise DomainError("Identifiers cannot be blank", 422)
    normalized = [value.casefold() for value in cleaned]
    if len(set(normalized)) != len(normalized):
        raise DomainError("Identifiers must be unique within the item", 422)
    for identifier in cleaned:
        query = select(ItemIdentifier.id).where(
            ItemIdentifier.shop_id == shop_id,
            func.lower(ItemIdentifier.identifier) == identifier.lower(),
        )
        if exclude_item_id is not None:
            query = query.where(ItemIdentifier.item_id != exclude_item_id)
        if session.scalar(query.limit(1)) is not None:
            raise DomainError(f"Identifier already assigned: {identifier}", 409)
    return cleaned


def _item_values(
    session: Session, shop_id: int, payload: ItemInput, exclude_item_id: int | None = None
) -> dict:
    existing_item = session.get(Item, exclude_item_id) if exclude_item_id is not None else None
    sku = payload.sku.strip() if payload.sku else None
    if not payload.name.strip():
        raise DomainError("Item name cannot be blank", 422)
    if sku:
        duplicate_query = select(Item.id).where(
            Item.shop_id == shop_id,
            func.lower(Item.sku) == sku.lower(),
            Item.deleted_at.is_(None),
        )
        if exclude_item_id is not None:
            duplicate_query = duplicate_query.where(Item.id != exclude_item_id)
        duplicate = session.scalar(duplicate_query)
        if duplicate is not None:
            raise DomainError("SKU already exists in this shop", 409)

    brand_id = _resolve_optional(
        session,
        shop_id=shop_id,
        model=Brand,
        selected_id=payload.brand_id,
        inline_values=payload.brand_new.model_dump() if payload.brand_new else None,
    )
    manufacturer_id = _resolve_optional(
        session,
        shop_id=shop_id,
        model=Manufacturer,
        selected_id=payload.manufacturer_id,
        inline_values=payload.manufacturer_new.model_dump() if payload.manufacturer_new else None,
    )
    stock_unit = _active_master(session, Unit, shop_id, payload.unit_id)
    purchase_unit_id = payload.purchase_unit_id
    if purchase_unit_id is None:
        purchase_unit_id = (
            existing_item.purchase_unit_id if existing_item is not None else stock_unit.id
        )
    purchase_unit = _active_master(session, Unit, shop_id, purchase_unit_id)
    if not stock_unit.is_predefined and (
        existing_item is None or existing_item.unit_id != stock_unit.id
    ):
        raise DomainError("Choose a predefined stock unit", 422)
    if not purchase_unit.is_predefined and (
        existing_item is None or existing_item.purchase_unit_id != purchase_unit.id
    ):
        raise DomainError("Choose a predefined purchase unit", 422)
    conversion_factor = payload.purchase_conversion_factor
    if payload.purchase_unit_id is None and existing_item is not None:
        conversion_factor = existing_item.purchase_conversion_factor
    validate_purchase_conversion(stock_unit, purchase_unit, conversion_factor)

    for model, master_id in (
        (Category, payload.category_id),
        (Vendor, payload.preferred_vendor_id),
        (Account, payload.sales_account_id),
        (Account, payload.purchase_account_id),
    ):
        _active_master(session, model, shop_id, master_id)

    return {
        "name": payload.name.strip(),
        "type": "GOODS",
        "category_id": payload.category_id,
        "brand_id": brand_id,
        "manufacturer_id": manufacturer_id,
        "length_cm": payload.length_cm,
        "width_cm": payload.width_cm,
        "height_cm": payload.height_cm,
        "weight_kg": payload.weight_kg,
        "item_type": payload.item_type,
        "unit_id": stock_unit.id,
        "purchase_unit_id": purchase_unit.id,
        "purchase_conversion_factor": conversion_factor,
        "sku": sku,
        "gst_rate_percent": payload.gst_rate_percent,
        "description": payload.description,
        "sales_info_enabled": payload.sales_info_enabled,
        "selling_price": payload.selling_price if payload.sales_info_enabled else None,
        "sales_account_id": payload.sales_account_id if payload.sales_info_enabled else None,
        "sales_description": payload.sales_description,
        "purchase_info_enabled": payload.purchase_info_enabled,
        "cost_price": payload.cost_price if payload.purchase_info_enabled else None,
        "purchase_account_id": payload.purchase_account_id if payload.purchase_info_enabled else None,
        "purchase_description": payload.purchase_description,
        "preferred_vendor_id": payload.preferred_vendor_id,
        "is_returnable": payload.is_returnable,
    }


def create_item(session: Session, shop_id: int, payload: ItemInput) -> Item:
    values = _item_values(session, shop_id, payload)
    identifiers = _check_identifiers(session, shop_id, payload.identifiers)
    item = Item(shop_id=shop_id, **values)
    session.add(item)
    session.flush()
    session.add_all(
        [
            ItemIdentifier(shop_id=shop_id, item_id=item.id, identifier=value)
            for value in identifiers
        ]
    )
    session.flush()
    return item


def update_item(session: Session, shop_id: int, item_id: int, payload: ItemInput) -> Item:
    item = session.scalar(
        select(Item).where(
            Item.shop_id == shop_id,
            Item.id == item_id,
            Item.deleted_at.is_(None),
        ).with_for_update()
    )
    if item is None:
        raise DomainError("Item not found", 404)
    values = _item_values(session, shop_id, payload, exclude_item_id=item_id)
    if item.unit_id != values["unit_id"]:
        references = (
            InventoryMovement,
            PurchaseOrderItem,
            BillItem,
            VendorCreditItem,
            POSSaleItem,
            POSReturnItem,
        )
        if any(
            session.scalar(
                select(model.id).where(
                    model.shop_id == shop_id, model.item_id == item_id
                ).limit(1)
            ) is not None
            for model in references
        ):
            raise DomainError("Stock unit cannot change after the item is used", 409)
    identifiers = _check_identifiers(session, shop_id, payload.identifiers, item_id)
    for key, value in values.items():
        setattr(item, key, value)
    session.execute(
        delete(ItemIdentifier).where(
            ItemIdentifier.shop_id == shop_id, ItemIdentifier.item_id == item_id
        )
    )
    session.add_all(
        [
            ItemIdentifier(shop_id=shop_id, item_id=item.id, identifier=value)
            for value in identifiers
        ]
    )
    session.flush()
    return item


def add_item_media(
    session: Session,
    shop_id: int,
    item_id: int,
    role: str,
    *,
    storage_key: str,
    original_name: str,
    content_type: str,
    size_bytes: int,
) -> ItemMedia:
    item = session.scalar(
        select(Item).where(
            Item.shop_id == shop_id, Item.id == item_id, Item.deleted_at.is_(None)
        ).with_for_update()
    )
    if item is None:
        raise DomainError("Item not found", 404)
    count = session.scalar(
        select(func.count(ItemMedia.id)).where(
            ItemMedia.shop_id == shop_id, ItemMedia.item_id == item_id
        )
    ) or 0
    if count >= 15:
        raise DomainError("An item may have at most 15 images", 422)
    if role in {"front", "rear"}:
        already_exists = session.scalar(
            select(ItemMedia.id).where(
                ItemMedia.shop_id == shop_id,
                ItemMedia.item_id == item_id,
                ItemMedia.role == role,
            )
        )
        if already_exists is not None:
            raise DomainError(f"Only one {role} image is allowed", 409)
    elif role != "other":
        raise DomainError("Image role must be front, rear, or other", 422)
    media = ItemMedia(
        shop_id=shop_id,
        item_id=item_id,
        role=role,
        storage_key=storage_key,
        original_name=original_name,
        content_type=content_type,
        size_bytes=size_bytes,
    )
    session.add(media)
    session.flush()
    return media


def soft_delete_item(session: Session, shop_id: int, item_id: int) -> Item:
    item = session.scalar(
        select(Item).where(
            Item.shop_id == shop_id, Item.id == item_id, Item.deleted_at.is_(None)
        ).with_for_update()
    )
    if item is None:
        raise DomainError("Item not found", 404)
    balance = session.scalar(
        select(InventoryBalance).where(
            InventoryBalance.shop_id == shop_id, InventoryBalance.item_id == item_id
        ).with_for_update()
    )
    if balance is not None and balance.on_hand != 0:
        raise DomainError("Item with non-zero stock cannot be deleted", 409)
    if session.scalar(
        select(InventoryMovement.id).where(
            InventoryMovement.shop_id == shop_id, InventoryMovement.item_id == item_id
        ).limit(1)
    ) is not None:
        raise DomainError("Item is referenced by the immutable inventory ledger", 409)
    posted_references = [
        select(PurchaseOrderItem.id)
        .join(
            PurchaseOrder,
            (PurchaseOrder.shop_id == PurchaseOrderItem.shop_id)
            & (PurchaseOrder.id == PurchaseOrderItem.purchase_order_id),
        )
        .where(
            PurchaseOrderItem.shop_id == shop_id,
            PurchaseOrderItem.item_id == item_id,
            PurchaseOrder.status.not_in(
                (PurchaseOrderStatus.DRAFT, PurchaseOrderStatus.CANCELLED)
            ),
        ),
        select(BillItem.id)
        .join(Bill, (Bill.shop_id == BillItem.shop_id) & (Bill.id == BillItem.bill_id))
        .where(
            BillItem.shop_id == shop_id,
            BillItem.item_id == item_id,
            Bill.status.not_in((BillStatus.DRAFT, BillStatus.VOID)),
        ),
        select(VendorCreditItem.id)
        .join(
            VendorCredit,
            (VendorCredit.shop_id == VendorCreditItem.shop_id)
            & (VendorCredit.id == VendorCreditItem.vendor_credit_id),
        )
        .where(
            VendorCreditItem.shop_id == shop_id,
            VendorCreditItem.item_id == item_id,
            VendorCredit.status.not_in(
                (VendorCreditStatus.DRAFT, VendorCreditStatus.VOID)
            ),
        ),
    ]
    for query in posted_references:
        if session.scalar(query.limit(1)) is not None:
            raise DomainError("Item is referenced by a posted transaction", 409)
    item.deleted_at = datetime.now(timezone.utc)
    session.flush()
    return item


def restore_item(session: Session, shop_id: int, item_id: int) -> Item:
    item = session.scalar(
        select(Item).where(
            Item.shop_id == shop_id,
            Item.id == item_id,
            Item.deleted_at.is_not(None),
        ).with_for_update()
    )
    if item is None:
        raise DomainError("Archived item not found", 404)
    if item.sku and session.scalar(
        select(Item.id).where(
            Item.shop_id == shop_id,
            Item.id != item_id,
            Item.deleted_at.is_(None),
            func.lower(Item.sku) == item.sku.lower(),
        ).limit(1)
    ) is not None:
        raise DomainError("SKU is already in use by an active item", 409)

    for model, master_id in (
        (Category, item.category_id),
        (Brand, item.brand_id),
        (Manufacturer, item.manufacturer_id),
        (Unit, item.unit_id),
        (Vendor, item.preferred_vendor_id),
        (Account, item.sales_account_id),
        (Account, item.purchase_account_id),
    ):
        _active_master(session, model, shop_id, master_id)

    item.deleted_at = None
    session.flush()
    return item


def soft_delete_master(session: Session, model: type, shop_id: int, record_id: int):
    record = session.scalar(
        select(model).where(
            model.shop_id == shop_id, model.id == record_id, model.deleted_at.is_(None)
        ).with_for_update()
    )
    if record is None:
        raise DomainError("Record not found", 404)
    if model is Account and record.is_system:
        raise DomainError("System accounts cannot be deleted", 409)
    reference_query = None
    if model in {Category, Brand, Manufacturer, Unit}:
        column_name = {
            Category: "category_id",
            Brand: "brand_id",
            Manufacturer: "manufacturer_id",
            Unit: "unit_id",
        }[model]
        reference_query = select(Item.id).where(
            Item.shop_id == shop_id,
            getattr(Item, column_name) == record_id,
            Item.deleted_at.is_(None),
        )
    elif model is Vendor:
        from app.models import Bill, PaymentMade, PurchaseOrder, VendorAdvance, VendorCredit

        for document_model in (
            PurchaseOrder,
            PurchaseReceive,
            Bill,
            VendorCredit,
            PaymentMade,
        ):
            exists = session.scalar(
                select(document_model.id).where(
                    document_model.shop_id == shop_id,
                    document_model.vendor_id == record_id,
                    document_model.status.not_in(("DRAFT", "CANCELLED", "VOID")),
                ).limit(1)
            )
            if exists is not None:
                raise DomainError("Vendor is referenced by a posted transaction", 409)
        if session.scalar(select(VendorAdvance.id).where(
            VendorAdvance.shop_id == shop_id, VendorAdvance.vendor_id == record_id,
            VendorAdvance.voided_at.is_(None),
        ).limit(1)) is not None:
            raise DomainError("Vendor is referenced by a posted transaction", 409)
    elif model is Account:
        from app.models import JournalLine

        if session.scalar(
            select(JournalLine.id).where(
                JournalLine.shop_id == shop_id, JournalLine.account_id == record_id
            ).limit(1)
        ) is not None:
            raise DomainError("Account is referenced by a posted ledger entry", 409)
        reference_query = select(Item.id).where(
            Item.shop_id == shop_id,
            (Item.sales_account_id == record_id) | (Item.purchase_account_id == record_id),
            Item.deleted_at.is_(None),
        )
    elif model is ShipmentPreference:
        if session.scalar(
            select(PurchaseOrder.id).where(
                PurchaseOrder.shop_id == shop_id,
                PurchaseOrder.shipment_preference_id == record_id,
                PurchaseOrder.status.not_in(
                    (PurchaseOrderStatus.DRAFT, PurchaseOrderStatus.CANCELLED)
                ),
            ).limit(1)
        ) is not None:
            raise DomainError("Shipment preference is used by a sent purchase order", 409)
    elif model is TaxCode:
        references = (
            select(PurchaseOrderItem.id).where(
                PurchaseOrderItem.shop_id == shop_id,
                PurchaseOrderItem.tax_code_id == record_id,
            ),
            select(BillItem.id).where(
                BillItem.shop_id == shop_id,
                BillItem.tax_code_id == record_id,
            ),
            select(VendorCreditItem.id).where(
                VendorCreditItem.shop_id == shop_id,
                VendorCreditItem.tax_code_id == record_id,
            ),
            select(PurchaseOrder.id).where(
                PurchaseOrder.shop_id == shop_id,
                PurchaseOrder.transaction_tax_id == record_id,
            ),
            select(Bill.id).where(
                Bill.shop_id == shop_id,
                Bill.transaction_tax_id == record_id,
            ),
            select(VendorCredit.id).where(
                VendorCredit.shop_id == shop_id,
                VendorCredit.transaction_tax_id == record_id,
            ),
        )
        if any(session.scalar(query.limit(1)) is not None for query in references):
            raise DomainError("Tax code is referenced by a transaction", 409)
    if reference_query is not None and session.scalar(reference_query.limit(1)) is not None:
        raise DomainError("Record is referenced by an active item", 409)
    record.deleted_at = datetime.now(timezone.utc)
    session.flush()
    return record


def restore_master(session: Session, model: type, shop_id: int, record_id: int):
    record = session.scalar(
        select(model).where(
            model.shop_id == shop_id, model.id == record_id, model.deleted_at.is_not(None)
        ).with_for_update()
    )
    if record is None:
        raise DomainError("Archived record not found", 404)

    duplicate_query = None
    if model is Account:
        duplicate_query = select(Account.id).where(
            Account.shop_id == shop_id,
            Account.id != record_id,
            Account.deleted_at.is_(None),
            func.lower(Account.code) == record.code.lower(),
        )
    elif model is TaxCode:
        duplicate_query = select(TaxCode.id).where(
            TaxCode.shop_id == shop_id,
            TaxCode.id != record_id,
            TaxCode.deleted_at.is_(None),
            func.lower(TaxCode.code) == record.code.lower(),
        )
    elif model is Category or model is ShipmentPreference:
        duplicate_query = select(model.id).where(
            model.shop_id == shop_id,
            model.id != record_id,
            model.deleted_at.is_(None),
            func.lower(model.name) == record.name.lower(),
        )
    elif model is Unit:
        duplicate_query = select(Unit.id).where(
            Unit.shop_id == shop_id,
            Unit.id != record_id,
            Unit.deleted_at.is_(None),
            (func.lower(Unit.name) == record.name.lower())
            | (func.lower(Unit.abbreviation) == record.abbreviation.lower()),
        )
    if duplicate_query is not None and session.scalar(duplicate_query.limit(1)) is not None:
        raise DomainError("An active record already uses this code or name", 409)

    record.deleted_at = None
    session.flush()
    return record
