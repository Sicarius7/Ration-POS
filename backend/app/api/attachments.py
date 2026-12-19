from __future__ import annotations

from pathlib import Path
import re

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.utils import model_dict
from app.core.config import settings
from app.core.database import get_db
from app.models import (
    Bill,
    BillStatus,
    DocumentAttachment,
    PaymentMade,
    PaymentStatus,
    PurchaseOrder,
    PurchaseOrderStatus,
    PurchaseReceive,
    PurchaseReceiveStatus,
    VendorCredit,
    VendorCreditStatus,
)
from app.services.common import DomainError, require_shop
from app.services.uploads import (
    ATTACHMENT_LIMITS,
    delete_stored_file,
    read_attachment_upload,
    safe_original_name,
    store_bytes,
)

router = APIRouter()

DOCUMENTS = {
    "purchase_order": (PurchaseOrder, "purchase_order_id", PurchaseOrderStatus.CANCELLED),
    "purchase_receive": (PurchaseReceive, "purchase_receive_id", PurchaseReceiveStatus.CANCELLED),
    "bill": (Bill, "bill_id", BillStatus.VOID),
    "payment_made": (PaymentMade, "payment_made_id", PaymentStatus.VOID),
    "vendor_credit": (VendorCredit, "vendor_credit_id", VendorCreditStatus.VOID),
}


def _document(session: Session, shop_id: int, document_type: str, document_id: int):
    if document_type not in DOCUMENTS:
        raise DomainError("Unsupported attachment document type", 404)
    model, _, terminal_status = DOCUMENTS[document_type]
    record = session.scalar(
        select(model)
        .where(model.shop_id == shop_id, model.id == document_id)
        .with_for_update()
    )
    if record is None:
        raise DomainError("Document not found", 404)
    if record.status == terminal_status:
        raise DomainError("Attachments cannot be changed on a cancelled or void document", 409)
    return record


@router.get("/shops/{shop_id}/documents/{document_type}/{document_id}/attachments")
def list_attachments(
    shop_id: int,
    document_type: str,
    document_id: int,
    session: Session = Depends(get_db),
):
    require_shop(session, shop_id)
    _, owner_column, _ = DOCUMENTS.get(
        document_type, (None, None, None)
    )
    if owner_column is None:
        raise DomainError("Unsupported attachment document type", 404)
    _document(session, shop_id, document_type, document_id)
    return [
        model_dict(row)
        for row in session.scalars(
            select(DocumentAttachment).where(
                DocumentAttachment.shop_id == shop_id,
                getattr(DocumentAttachment, owner_column) == document_id,
            ).order_by(DocumentAttachment.id)
        ).all()
    ]


@router.post(
    "/shops/{shop_id}/documents/{document_type}/{document_id}/attachments",
    status_code=201,
)
async def upload_attachment(
    shop_id: int,
    document_type: str,
    document_id: int,
    file: UploadFile = File(...),
    session: Session = Depends(get_db),
):
    if document_type not in ATTACHMENT_LIMITS:
        raise DomainError("Unsupported attachment document type", 404)
    max_count, max_bytes = ATTACHMENT_LIMITS[document_type]
    data = await read_attachment_upload(file, max_bytes)
    suffix = Path(safe_original_name(file.filename)).suffix.lower()
    if not re.fullmatch(r"\.[a-z0-9]{1,10}", suffix):
        suffix = ".bin"
    storage_key = store_bytes(
        shop_id, f"documents/{document_type}/{document_id}", data, suffix
    )
    try:
        with session.begin():
            _document(session, shop_id, document_type, document_id)
            owner_column = DOCUMENTS[document_type][1]
            count = session.scalar(
                select(func.count(DocumentAttachment.id)).where(
                    DocumentAttachment.shop_id == shop_id,
                    getattr(DocumentAttachment, owner_column) == document_id,
                )
            ) or 0
            if count >= max_count:
                raise DomainError(f"Document may have at most {max_count} attachments", 422)
            attachment = DocumentAttachment(
                shop_id=shop_id,
                **{owner_column: document_id},
                storage_key=storage_key,
                original_name=safe_original_name(file.filename),
                content_type=file.content_type or "application/octet-stream",
                size_bytes=len(data),
            )
            session.add(attachment)
            session.flush()
            result = model_dict(attachment)
    except (DomainError, SQLAlchemyError, OSError):
        delete_stored_file(storage_key)
        raise
    return result


@router.get(
    "/shops/{shop_id}/documents/{document_type}/{document_id}/attachments/{attachment_id}"
)
def download_attachment(
    shop_id: int,
    document_type: str,
    document_id: int,
    attachment_id: int,
    session: Session = Depends(get_db),
):
    if document_type not in DOCUMENTS:
        raise DomainError("Unsupported attachment document type", 404)
    owner_column = DOCUMENTS[document_type][1]
    _document(session, shop_id, document_type, document_id)
    attachment = session.scalar(
        select(DocumentAttachment).where(
            DocumentAttachment.shop_id == shop_id,
            DocumentAttachment.id == attachment_id,
            getattr(DocumentAttachment, owner_column) == document_id,
        )
    )
    if attachment is None:
        raise DomainError("Attachment not found", 404)
    root = settings.storage_root.resolve()
    path = (root / Path(attachment.storage_key)).resolve()
    if root not in path.parents or not path.is_file():
        raise DomainError("Stored attachment file is missing", 404)
    return FileResponse(
        path,
        media_type=attachment.content_type,
        filename=attachment.original_name,
    )


@router.delete(
    "/shops/{shop_id}/documents/{document_type}/{document_id}/attachments/{attachment_id}",
    status_code=204,
)
def delete_attachment(
    shop_id: int,
    document_type: str,
    document_id: int,
    attachment_id: int,
    session: Session = Depends(get_db),
):
    with session.begin():
        _document(session, shop_id, document_type, document_id)
        owner_column = DOCUMENTS[document_type][1]
        attachment = session.scalar(
            select(DocumentAttachment)
            .where(
                DocumentAttachment.shop_id == shop_id,
                DocumentAttachment.id == attachment_id,
                getattr(DocumentAttachment, owner_column) == document_id,
            )
            .with_for_update()
        )
        if attachment is None:
            raise DomainError("Attachment not found", 404)
        storage_key = attachment.storage_key
        session.delete(attachment)
    delete_stored_file(storage_key)
