from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLogEntry


def _json_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return value


def record_audit_log(
    session: Session,
    *,
    shop_id: int,
    entity_type: str,
    entity_id: int,
    action: str,
    before: dict | None,
    after: dict | None,
    parent_entity_type: str | None = None,
    parent_entity_id: int | None = None,
) -> AuditLogEntry | None:
    old_values = _json_value(before or {})
    new_values = _json_value(after or {})
    ignored = {"id", "shop_id", "created_at", "updated_at"}
    changes = {
        key: {"old": old_values.get(key), "new": new_values.get(key)}
        for key in sorted((old_values.keys() | new_values.keys()) - ignored)
        if old_values.get(key) != new_values.get(key)
    }
    if not changes:
        return None
    entry = AuditLogEntry(
        shop_id=shop_id,
        entity_type=entity_type,
        entity_id=entity_id,
        parent_entity_type=parent_entity_type,
        parent_entity_id=parent_entity_id,
        action=action,
        actor="SYSTEM",
        changes=changes,
    )
    session.add(entry)
    return entry
