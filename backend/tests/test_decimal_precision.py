from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas import (
    InventoryActionLineInput,
    ItemInput,
    POSSaleLineInput,
    PurchaseReceiveLineInput,
)
from app.services.common import decimal_value


@pytest.mark.parametrize(
    ("schema", "payload"),
    [
        (InventoryActionLineInput, {"item_id": 1, "quantity": "1.001"}),
        (POSSaleLineInput, {"item_id": 1, "quantity": "1.001"}),
        (PurchaseReceiveLineInput, {"purchase_order_item_id": 1, "quantity_to_receive": "1.001"}),
        (ItemInput, {"name": "Item", "unit_id": 1, "purchase_conversion_factor": "1.001"}),
    ],
)
def test_decimal_inputs_reject_more_than_two_places(schema, payload):
    with pytest.raises(ValidationError):
        schema.model_validate(payload)


def test_decimal_calculations_reject_float_inputs():
    with pytest.raises(TypeError, match="Float values"):
        decimal_value(0.1)

    assert decimal_value("0.10") == Decimal("0.10")
