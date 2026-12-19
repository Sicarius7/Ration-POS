from __future__ import annotations

from decimal import Decimal

from sqlalchemy import inspect


def model_dict(record) -> dict:
    values = {}
    for attribute in inspect(record).mapper.column_attrs:
        value = getattr(record, attribute.key)
        values[attribute.key] = format(value, "f") if isinstance(value, Decimal) else value
    return values
