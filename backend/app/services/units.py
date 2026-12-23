from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Unit
from app.services.common import DomainError

PREDEFINED_UNITS = (
    ("Piece", "pc", "COUNT"),
    ("Gram", "g", "MASS"),
    ("Kilogram", "kg", "MASS"),
    ("Milliliter", "ml", "VOLUME"),
    ("Liter", "L", "VOLUME"),
    ("Centimeter", "cm", "LENGTH"),
    ("Meter", "m", "LENGTH"),
    ("Bag", "bag", "PACKAGE"),
    ("Box", "box", "PACKAGE"),
    ("Pack", "pack", "PACKAGE"),
    ("Roll", "roll", "PACKAGE"),
)


def seed_predefined_units(session: Session, shop_id: int) -> None:
    existing = {
        unit.abbreviation.lower(): unit
        for unit in session.scalars(
            select(Unit).where(Unit.shop_id == shop_id, Unit.deleted_at.is_(None))
        ).all()
        if unit.is_predefined
    }
    all_existing = {
        abbreviation.lower()
        for abbreviation in session.scalars(
            select(Unit.abbreviation).where(
                Unit.shop_id == shop_id, Unit.deleted_at.is_(None)
            )
        ).all()
    }
    for name, abbreviation, unit_type in PREDEFINED_UNITS:
        unit = existing.get(abbreviation.lower())
        if unit is not None:
            continue
        if abbreviation.lower() in all_existing:
            session.execute(
                Unit.__table__.update()
                .where(
                    Unit.shop_id == shop_id,
                    func.lower(Unit.abbreviation) == abbreviation.lower(),
                    Unit.deleted_at.is_(None),
                )
                .values(is_predefined=True, unit_type=unit_type)
            )
            continue
        session.add(
            Unit(
                shop_id=shop_id,
                name=name,
                abbreviation=abbreviation,
                unit_type=unit_type,
                is_predefined=True,
            )
        )
        all_existing.add(abbreviation.lower())
    session.flush()


def validate_purchase_conversion(
    stock_unit: Unit,
    purchase_unit: Unit,
    conversion_factor,
) -> None:
    if conversion_factor <= 0:
        raise DomainError("Purchase conversion must be greater than zero", 422)
    if stock_unit.id == purchase_unit.id and conversion_factor != 1:
        raise DomainError("Matching stock and purchase units must have a conversion of 1", 422)
    if (
        stock_unit.unit_type != purchase_unit.unit_type
        and purchase_unit.unit_type != "PACKAGE"
    ):
        raise DomainError(
            "Purchase and stock units must measure the same quantity type, "
            "or the purchase unit must be a package unit",
            422,
        )
    if "LEGACY" in {stock_unit.unit_type, purchase_unit.unit_type} and (
        stock_unit.id != purchase_unit.id or conversion_factor != 1
    ):
        raise DomainError("Legacy units can only be used with a 1:1 conversion", 422)
