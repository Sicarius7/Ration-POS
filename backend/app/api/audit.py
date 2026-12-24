from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.api.utils import model_dict
from app.core.database import get_db
from app.models import AuditLogEntry
from app.services.common import require_shop

router = APIRouter()


@router.get("/shops/{shop_id}/audit-logs")
def list_audit_logs(
    shop_id: int,
    entity_type: str = Query(min_length=1, max_length=40),
    entity_id: int = Query(gt=0),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
):
    require_shop(session, shop_id)
    statement = select(AuditLogEntry).where(
        AuditLogEntry.shop_id == shop_id,
        or_(
            and_(
                AuditLogEntry.entity_type == entity_type,
                AuditLogEntry.entity_id == entity_id,
            ),
            and_(
                AuditLogEntry.parent_entity_type == entity_type,
                AuditLogEntry.parent_entity_id == entity_id,
            ),
        ),
    )
    rows = session.scalars(
        statement.order_by(AuditLogEntry.created_at.desc(), AuditLogEntry.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return [model_dict(row) for row in rows]
