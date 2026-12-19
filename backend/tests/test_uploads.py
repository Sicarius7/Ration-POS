from __future__ import annotations

import asyncio
import io

import pytest
from fastapi import UploadFile
from starlette.datastructures import Headers

from app.services.common import DomainError
from app.services.uploads import (
    ATTACHMENT_LIMITS,
    IMAGE_LIMIT,
    read_attachment_upload,
    read_image_upload,
)


def _upload(content: bytes, content_type: str = "application/octet-stream") -> UploadFile:
    return UploadFile(
        io.BytesIO(content),
        filename="upload",
        headers=Headers({"content-type": content_type}),
    )


def test_image_upload_checks_signature_and_five_megabyte_limit():
    with pytest.raises(DomainError, match="does not match"):
        asyncio.run(read_image_upload(_upload(b"not png", "image/png")))

    oversized = b"\x89PNG\r\n\x1a\n" + b"x" * IMAGE_LIMIT
    with pytest.raises(DomainError, match="5 MB"):
        asyncio.run(read_image_upload(_upload(oversized, "image/png")))


@pytest.mark.parametrize("document_type", ["purchase_order", "bill"])
def test_attachment_upload_enforces_per_document_size_limit(document_type):
    _, max_bytes = ATTACHMENT_LIMITS[document_type]
    with pytest.raises(DomainError, match="exceeds"):
        asyncio.run(read_attachment_upload(_upload(b"x" * (max_bytes + 1)), max_bytes))
