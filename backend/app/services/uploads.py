from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import UploadFile

from app.core.config import settings
from app.services.common import DomainError

IMAGE_LIMIT = 5 * 1024 * 1024
ATTACHMENT_LIMITS = {
    "purchase_order": (10, 10 * 1024 * 1024),
    "purchase_receive": (5, 10 * 1024 * 1024),
    "bill": (5, 25 * 1024 * 1024),
    "payment_made": (5, 10 * 1024 * 1024),
    "vendor_credit": (5, 10 * 1024 * 1024),
}

def _is_png(data: bytes) -> bool:
    return (
        len(data) >= 24
        and data.startswith(b"\x89PNG\r\n\x1a\n")
        and data[12:16] == b"IHDR"
        and int.from_bytes(data[16:20], "big") > 0
        and int.from_bytes(data[20:24], "big") > 0
    )


def _is_jpeg(data: bytes) -> bool:
    return len(data) >= 4 and data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9")


def _is_webp(data: bytes) -> bool:
    return (
        len(data) >= 12
        and data.startswith(b"RIFF")
        and data[8:12] == b"WEBP"
        and int.from_bytes(data[4:8], "little") + 8 == len(data)
    )


IMAGE_FORMATS = {
    "image/png": (".png", _is_png),
    "image/jpeg": (".jpg", _is_jpeg),
    "image/webp": (".webp", _is_webp),
}


async def read_image_upload(upload: UploadFile) -> tuple[bytes, str]:
    content_type = (upload.content_type or "").lower()
    image_format = IMAGE_FORMATS.get(content_type)
    if image_format is None:
        raise DomainError("Only PNG, JPEG, and WebP images are supported", 415)
    data = await upload.read(IMAGE_LIMIT + 1)
    if not data:
        raise DomainError("Image file cannot be empty", 422)
    if len(data) > IMAGE_LIMIT:
        raise DomainError("Each image must be no larger than 5 MB", 413)
    if not image_format[1](data):
        raise DomainError("Image content does not match its declared format", 415)
    return data, image_format[0]


async def read_attachment_upload(upload: UploadFile, max_bytes: int) -> bytes:
    data = await upload.read(max_bytes + 1)
    if not data:
        raise DomainError("Attachment cannot be empty", 422)
    if len(data) > max_bytes:
        raise DomainError(f"Attachment exceeds the {max_bytes // (1024 * 1024)} MB limit", 413)
    return data


def store_bytes(shop_id: int, folder: str, data: bytes, suffix: str) -> str:
    storage_root = settings.storage_root.resolve()
    relative = Path(str(shop_id)) / folder / f"{uuid.uuid4().hex}{suffix}"
    target = (storage_root / relative).resolve()
    if storage_root not in target.parents:
        raise DomainError("Invalid upload destination", 500)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return relative.as_posix()


def delete_stored_file(storage_key: str) -> None:
    storage_root = settings.storage_root.resolve()
    target = (storage_root / Path(storage_key)).resolve()
    if storage_root not in target.parents:
        raise DomainError("Invalid stored file path", 500)
    if target.exists():
        target.unlink()


def safe_original_name(name: str | None) -> str:
    basename = Path(name or "upload").name
    return basename[:255] or "upload"
