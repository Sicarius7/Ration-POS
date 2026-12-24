from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.utils import model_dict
from app.core.config import settings
from app.core.database import get_db
from app.models import Item, ItemIdentifier, ItemMedia
from app.schemas import ItemInput
from app.services.audit import record_audit_log
from app.services.common import DomainError, require_shop
from app.services.items import (
    add_item_media,
    create_item,
    restore_item,
    soft_delete_item,
    update_item,
)
from app.services.uploads import (
    delete_stored_file,
    read_image_upload,
    safe_original_name,
    store_bytes,
)

router = APIRouter()


def _item_response(session: Session, item: Item) -> dict:
    result = model_dict(item)
    identifiers = session.scalars(
        select(ItemIdentifier).where(
            ItemIdentifier.shop_id == item.shop_id,
            ItemIdentifier.item_id == item.id,
        ).order_by(ItemIdentifier.id)
    ).all()
    media = session.scalars(
        select(ItemMedia).where(
            ItemMedia.shop_id == item.shop_id, ItemMedia.item_id == item.id
        ).order_by(ItemMedia.id)
    ).all()
    result["identifiers"] = [record.identifier for record in identifiers]
    result["media"] = [model_dict(record) for record in media]
    return result


@router.post("/shops/{shop_id}/items", status_code=201)
def create_item_endpoint(
    shop_id: int, payload: ItemInput, session: Session = Depends(get_db)
):
    with session.begin():
        require_shop(session, shop_id)
        item = create_item(session, shop_id, payload)
        session.flush()
        response = _item_response(session, item)
        record_audit_log(
            session, shop_id=shop_id, entity_type="ITEM",
            entity_id=item.id, action="CREATED", before=None, after=response,
        )
    return response


@router.get("/shops/{shop_id}/items")
def list_items(
    shop_id: int,
    q: str | None = None,
    archived: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
):
    require_shop(session, shop_id)
    deletion_filter = Item.deleted_at.is_not(None) if archived else Item.deleted_at.is_(None)
    statement = select(Item).where(Item.shop_id == shop_id, deletion_filter)
    if q:
        token = q.strip()
        identifier_match = select(ItemIdentifier.id).where(
            ItemIdentifier.shop_id == shop_id,
            ItemIdentifier.item_id == Item.id,
            ItemIdentifier.identifier.ilike(f"%{token}%"),
        ).exists()
        statement = statement.where(
            or_(Item.name.ilike(f"%{token}%"), Item.sku.ilike(f"%{token}%"), identifier_match)
        )
    items = session.scalars(statement.order_by(Item.name, Item.id).limit(limit).offset(offset)).all()
    return [_item_response(session, item) for item in items]


@router.get("/shops/{shop_id}/items/{item_id}")
def get_item(shop_id: int, item_id: int, session: Session = Depends(get_db)):
    item = session.scalar(
        select(Item).where(
            Item.shop_id == shop_id,
            Item.id == item_id,
            Item.deleted_at.is_(None),
        )
    )
    if item is None:
        raise DomainError("Item not found", 404)
    return _item_response(session, item)


@router.put("/shops/{shop_id}/items/{item_id}")
def update_item_endpoint(
    shop_id: int,
    item_id: int,
    payload: ItemInput,
    session: Session = Depends(get_db),
):
    with session.begin():
        existing = session.scalar(
            select(Item).where(
                Item.shop_id == shop_id, Item.id == item_id,
                Item.deleted_at.is_(None),
            )
        )
        before = _item_response(session, existing) if existing else None
        item = update_item(session, shop_id, item_id, payload)
        response = _item_response(session, item)
        record_audit_log(
            session, shop_id=shop_id, entity_type="ITEM",
            entity_id=item.id, action="UPDATED", before=before, after=response,
        )
    return response


@router.delete("/shops/{shop_id}/items/{item_id}", status_code=204)
def delete_item(shop_id: int, item_id: int, session: Session = Depends(get_db)):
    with session.begin():
        existing = session.scalar(
            select(Item).where(
                Item.shop_id == shop_id, Item.id == item_id,
                Item.deleted_at.is_(None),
            )
        )
        before = _item_response(session, existing) if existing else None
        item = soft_delete_item(session, shop_id, item_id)
        record_audit_log(
            session, shop_id=shop_id, entity_type="ITEM",
            entity_id=item.id, action="ARCHIVED",
            before=before, after=_item_response(session, item),
        )


@router.post("/shops/{shop_id}/items/{item_id}/restore")
def restore_item_endpoint(shop_id: int, item_id: int, session: Session = Depends(get_db)):
    with session.begin():
        require_shop(session, shop_id)
        existing = session.scalar(
            select(Item).where(
                Item.shop_id == shop_id, Item.id == item_id,
                Item.deleted_at.is_not(None),
            )
        )
        before = _item_response(session, existing) if existing else None
        item = restore_item(session, shop_id, item_id)
        response = _item_response(session, item)
        record_audit_log(
            session, shop_id=shop_id, entity_type="ITEM",
            entity_id=item.id, action="RESTORED", before=before, after=response,
        )
    return response


@router.post("/shops/{shop_id}/items/{item_id}/images", status_code=201)
async def upload_item_image(
    shop_id: int,
    item_id: int,
    role: str = Query(pattern="^(front|rear|other)$"),
    file: UploadFile = File(...),
    session: Session = Depends(get_db),
):
    data, suffix = await read_image_upload(file)
    storage_key = store_bytes(shop_id, f"items/{item_id}", data, suffix)
    try:
        with session.begin():
            media = add_item_media(
                session,
                shop_id,
                item_id,
                role,
                storage_key=storage_key,
                original_name=safe_original_name(file.filename),
                content_type=file.content_type or "application/octet-stream",
                size_bytes=len(data),
            )
            result = model_dict(media)
            record_audit_log(
                session, shop_id=shop_id, entity_type="ITEM_MEDIA",
                entity_id=media.id, action="CREATED", before=None, after=result,
                parent_entity_type="ITEM", parent_entity_id=item_id,
            )
    except (DomainError, SQLAlchemyError, OSError):
        delete_stored_file(storage_key)
        raise
    return result


@router.get("/shops/{shop_id}/items/{item_id}/images/{media_id}")
def get_item_image(
    shop_id: int, item_id: int, media_id: int, session: Session = Depends(get_db)
):
    media = session.scalar(
        select(ItemMedia).where(
            ItemMedia.shop_id == shop_id,
            ItemMedia.item_id == item_id,
            ItemMedia.id == media_id,
        )
    )
    if media is None:
        raise DomainError("Item image not found", 404)
    root = settings.storage_root.resolve()
    path = (root / Path(media.storage_key)).resolve()
    if root not in path.parents or not path.is_file():
        raise DomainError("Stored image file is missing", 404)
    return FileResponse(path, media_type=media.content_type, filename=media.original_name)


@router.delete("/shops/{shop_id}/items/{item_id}/images/{media_id}", status_code=204)
def delete_item_image(
    shop_id: int, item_id: int, media_id: int, session: Session = Depends(get_db)
):
    storage_key = None
    with session.begin():
        media = session.scalar(
            select(ItemMedia)
            .where(
                ItemMedia.shop_id == shop_id,
                ItemMedia.item_id == item_id,
                ItemMedia.id == media_id,
            )
            .with_for_update()
        )
        if media is None:
            raise DomainError("Item image not found", 404)
        storage_key = media.storage_key
        record_audit_log(
            session, shop_id=shop_id, entity_type="ITEM_MEDIA",
            entity_id=media.id, action="DELETED", before=model_dict(media),
            after=None, parent_entity_type="ITEM", parent_entity_id=item_id,
        )
        session.delete(media)
    if storage_key is not None:
        delete_stored_file(storage_key)
