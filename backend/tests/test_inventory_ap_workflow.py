from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select

from app.models import (
    Account,
    Bill,
    BillStatus,
    InventoryBalance,
    InventoryMovement,
    Item,
    JournalEntry,
    JournalLine,
    JournalKind,
    MovementKind,
    PaymentMade,
    PaymentStatus,
    PurchaseOrder,
    PurchaseOrderStatus,
    PurchaseReceive,
    PurchaseReceiveStatus,
    VendorCredit,
    VendorCreditStatus,
)


def _create_shop_vendor_item(client):
    response = client.post("/api/v1/shops", json={"shop_name": "North Shop"})
    assert response.status_code == 201, response.text
    shop_id = response.json()["id"]
    response = client.post(
        f"/api/v1/shops/{shop_id}/masters/vendors",
        json={"name": "Wholesale Vendor"},
    )
    assert response.status_code == 201, response.text
    vendor_id = response.json()["id"]
    accounts = client.get(f"/api/v1/shops/{shop_id}/masters/accounts").json()
    purchase_account_id = next(
        account["id"] for account in accounts if account["system_key"] == "PURCHASES"
    )
    cash_account_id = next(
        account["id"] for account in accounts if account["system_key"] == "CASH"
    )
    units = client.get(f"/api/v1/shops/{shop_id}/masters/units").json()
    unit_id = next(unit["id"] for unit in units if unit["abbreviation"] == "pc")
    response = client.post(
        f"/api/v1/shops/{shop_id}/addresses",
        json={
            "label": "Receiving",
            "owner_type": "SHOP",
            "owner_id": shop_id,
            "line1": "1 Market Road",
            "city": "Pune",
            "state": "Maharashtra",
            "postal_code": "411001",
            "country": "IN",
            "is_default": True,
        },
    )
    assert response.status_code == 201, response.text
    address_id = response.json()["id"]
    response = client.post(
        f"/api/v1/shops/{shop_id}/items",
        json={
            "name": "Rice",
            "unit_id": unit_id,
            "sku": "RICE-001",
            "purchase_info_enabled": True,
            "cost_price": "10.00",
            "purchase_account_id": purchase_account_id,
        },
    )
    assert response.status_code == 201, response.text
    return {
        "shop_id": shop_id,
        "vendor_id": vendor_id,
        "purchase_account_id": purchase_account_id,
        "cash_account_id": cash_account_id,
        "item_id": response.json()["id"],
        "address_id": address_id,
    }


def _create_po(client, context):
    response = client.post(
        f"/api/v1/shops/{context['shop_id']}/purchase-orders",
        json={
            "vendor_id": context["vendor_id"],
            "delivery_address_id": context["address_id"],
            "order_date": "2026-12-01",
            "tax_level": "TRANSACTION",
            "discount_scope": "NONE",
            "lines": [
                {
                    "item_id": context["item_id"],
                    "account_id": context["purchase_account_id"],
                    "quantity": "10",
                    "rate": "10",
                }
            ],
        },
    )
    assert response.status_code == 201, response.text
    po = response.json()
    sent = client.post(
        f"/api/v1/shops/{context['shop_id']}/purchase-orders/{po['id']}/send"
    )
    assert sent.status_code == 200, sent.text
    return sent.json()


def test_item_vendor_and_address_changes_are_audited(client):
    context = _create_shop_vendor_item(client)
    base = f"/api/v1/shops/{context['shop_id']}/audit-logs"

    for entity_type, entity_id, changed_field, expected_value in (
        ("ITEM", context["item_id"], "name", "Rice"),
        ("VENDOR", context["vendor_id"], "name", "Wholesale Vendor"),
        ("ADDRESS", context["address_id"], "label", "Receiving"),
    ):
        response = client.get(
            base, params={"entity_type": entity_type, "entity_id": entity_id}
        )
        assert response.status_code == 200, response.text
        entries = response.json()
        created = next(entry for entry in entries if entry["action"] == "CREATED")
        assert created["entity_type"] == entity_type
        assert created["actor"] == "SYSTEM"
        assert created["created_at"]
        assert created["changes"][changed_field]["new"] == expected_value


def test_partial_receives_update_inventory_and_reverse_stock_on_cancel(client):
    context = _create_shop_vendor_item(client)
    po = _create_po(client, context)
    po_line_id = po["lines"][0]["id"]
    shop_id = context["shop_id"]
    opening = client.post(
        f"/api/v1/shops/{shop_id}/inventory/opening-balances",
        json={"lines": [{
            "item_id": context["item_id"],
            "quantity": "3",
            "unit_cost": "5",
        }]},
    )
    assert opening.status_code == 201, opening.text

    attachment = client.post(
        f"/api/v1/shops/{shop_id}/documents/purchase_order/{po['id']}/attachments",
        files={"file": ("packing-slip.pdf", b"test attachment", "application/pdf")},
    )
    assert attachment.status_code == 201, attachment.text
    attachment_id = attachment.json()["id"]
    downloaded = client.get(
        f"/api/v1/shops/{shop_id}/documents/purchase_order/{po['id']}/attachments/{attachment_id}"
    )
    assert downloaded.status_code == 200
    assert downloaded.content == b"test attachment"

    receive = client.post(
        f"/api/v1/shops/{shop_id}/purchase-receives",
        json={
            "purchase_order_id": po["id"],
            "received_date": "2026-12-02",
            "lines": [{"purchase_order_item_id": po_line_id, "quantity_to_receive": "7"}],
        },
    )
    assert receive.status_code == 201, receive.text
    receive_id = receive.json()["id"]
    posted = client.post(
        f"/api/v1/shops/{shop_id}/purchase-receives/{receive_id}/receive"
    )
    assert posted.status_code == 200, posted.text
    assert posted.json()["status"] == "RECEIVED"

    db = client.app.state.test_sessions()
    try:
        balance = db.scalar(
            select(InventoryBalance).where(
                InventoryBalance.shop_id == shop_id,
                InventoryBalance.item_id == context["item_id"],
            )
        )
        po_row = db.scalar(select(PurchaseOrder).where(PurchaseOrder.id == po["id"]))
        movements = db.scalars(
            select(InventoryMovement).where(
                InventoryMovement.shop_id == shop_id,
                InventoryMovement.source_type == "PURCHASE_RECEIVE",
                InventoryMovement.source_id == receive_id,
                InventoryMovement.kind == MovementKind.RECEIPT,
            )
        ).all()
        assert balance.on_hand == Decimal("10.0000")
        assert balance.stock_value == Decimal("85.00")
        assert po_row.status == PurchaseOrderStatus.PARTIALLY_RECEIVED
        assert len(movements) == 1
        assert movements[0].quantity_delta == Decimal("7.0000")
        assert movements[0].value_delta == Decimal("70.00")
    finally:
        db.close()

    over_receive = client.post(
        f"/api/v1/shops/{shop_id}/purchase-receives",
        json={
            "purchase_order_id": po["id"],
            "received_date": "2026-12-03",
            "lines": [{"purchase_order_item_id": po_line_id, "quantity_to_receive": "4"}],
        },
    )
    assert over_receive.status_code == 409

    cancelled = client.post(
        f"/api/v1/shops/{shop_id}/purchase-receives/{receive_id}/cancel"
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "CANCELLED"
    db = client.app.state.test_sessions()
    try:
        balance = db.scalar(
            select(InventoryBalance).where(
                InventoryBalance.shop_id == shop_id,
                InventoryBalance.item_id == context["item_id"],
            )
        )
        movements = db.scalars(
            select(InventoryMovement).where(
                InventoryMovement.shop_id == shop_id,
                InventoryMovement.source_type == "PURCHASE_RECEIVE",
                InventoryMovement.source_id == receive_id,
            )
        ).all()
        journals = db.scalars(
            select(JournalEntry).where(
                JournalEntry.shop_id == shop_id,
                JournalEntry.source_type == "PURCHASE_RECEIVE",
                JournalEntry.source_id == receive_id,
            )
        ).all()
        po_row = db.scalar(select(PurchaseOrder).where(PurchaseOrder.id == po["id"]))
        assert balance.on_hand == Decimal("3.0000")
        assert balance.stock_value == Decimal("15.00")
        assert len(movements) == 2
        assert sum((movement.quantity_delta for movement in movements), Decimal(0)) == Decimal("0")
        assert {entry.kind for entry in journals} == {
            JournalKind.ORIGINAL,
            JournalKind.REVERSAL,
        }
        assert po_row.status == PurchaseOrderStatus.SENT
        assert client.get(f"/api/v1/shops/{shop_id}/purchase-orders/{po['id']}").json()["lines"][0]["received_qty"] == "0.00"
    finally:
        db.close()

    po_logs = client.get(
        f"/api/v1/shops/{shop_id}/audit-logs",
        params={"entity_type": "PURCHASE_ORDER", "entity_id": po["id"]},
    )
    assert po_logs.status_code == 200, po_logs.text
    po_history = po_logs.json()
    assert {entry["action"] for entry in po_history} >= {
        "CREATED", "SENT", "RECEIVED", "CANCELLED",
    }
    receive_cancel = next(
        entry for entry in po_history
        if entry["entity_type"] == "PURCHASE_RECEIVE"
        and entry["entity_id"] == receive_id
        and entry["action"] == "CANCELLED"
    )
    assert receive_cancel["actor"] == "SYSTEM"
    assert receive_cancel["created_at"]
    assert receive_cancel["changes"]["status"] == {
        "old": "RECEIVED",
        "new": "CANCELLED",
    }
    receive_logs = client.get(
        f"/api/v1/shops/{shop_id}/audit-logs",
        params={"entity_type": "PURCHASE_RECEIVE", "entity_id": receive_id},
    )
    assert receive_logs.status_code == 200, receive_logs.text
    assert all(entry["entity_type"] == "PURCHASE_RECEIVE" for entry in receive_logs.json())


def test_purchase_receipts_convert_units_and_value_discounts(client):
    context = _create_shop_vendor_item(client)
    shop_id = context["shop_id"]
    base = f"/api/v1/shops/{shop_id}"
    units = client.get(f"{base}/masters/units").json()
    stock_unit_id = next(unit["id"] for unit in units if unit["abbreviation"] == "kg")
    purchase_unit_id = next(unit["id"] for unit in units if unit["abbreviation"] == "bag")
    item = client.post(
        f"{base}/items",
        json={
            "name": "Bagged rice",
            "unit_id": stock_unit_id,
            "purchase_unit_id": purchase_unit_id,
            "purchase_conversion_factor": "25",
            "purchase_info_enabled": True,
            "cost_price": "250",
            "purchase_account_id": context["purchase_account_id"],
        },
    )
    assert item.status_code == 201, item.text
    po = client.post(
        f"{base}/purchase-orders",
        json={
            "vendor_id": context["vendor_id"],
            "delivery_address_id": context["address_id"],
            "order_date": "2026-12-01",
            "tax_level": "ITEM",
            "discount_scope": "ITEM",
            "lines": [{
                "item_id": item.json()["id"],
                "account_id": context["purchase_account_id"],
                "quantity": "3",
                "rate": "250",
                "discount_percent": "10",
            }],
        },
    )
    assert po.status_code == 201, po.text
    po = client.post(f"{base}/purchase-orders/{po.json()['id']}/send").json()
    po_line_id = po["lines"][0]["id"]

    first = client.post(
        f"{base}/purchase-receives",
        json={
            "purchase_order_id": po["id"],
            "received_date": "2026-12-02",
            "lines": [{"purchase_order_item_id": po_line_id, "quantity_to_receive": "1"}],
        },
    )
    assert first.status_code == 201, first.text
    posted_first = client.post(f"{base}/purchase-receives/{first.json()['id']}/receive")
    assert posted_first.status_code == 200, posted_first.text
    stock = next(row for row in client.get(f"{base}/inventory").json() if row["item_id"] == item.json()["id"])
    assert Decimal(stock["on_hand"]) == Decimal("25.0000")
    assert Decimal(stock["stock_value"]) == Decimal("225.00")

    second = client.post(
        f"{base}/purchase-receives",
        json={
            "purchase_order_id": po["id"],
            "received_date": "2026-12-03",
            "lines": [{"purchase_order_item_id": po_line_id, "quantity_to_receive": "2"}],
        },
    )
    assert second.status_code == 201, second.text
    posted_second = client.post(f"{base}/purchase-receives/{second.json()['id']}/receive")
    assert posted_second.status_code == 200, posted_second.text
    stock = next(row for row in client.get(f"{base}/inventory").json() if row["item_id"] == item.json()["id"])
    assert Decimal(stock["on_hand"]) == Decimal("75.0000")
    assert Decimal(stock["stock_value"]) == Decimal("675.00")
    assert posted_second.json()["status"] == "RECEIVED"


def test_po_linked_bill_stock_is_received_through_purchase_receives(client):
    context = _create_shop_vendor_item(client)
    po = _create_po(client, context)
    shop_id = context["shop_id"]
    bill = client.post(
        f"/api/v1/shops/{shop_id}/bills",
        json={
            "vendor_id": context["vendor_id"],
            "purchase_order_id": po["id"],
            "delivery_address_id": context["address_id"],
            "bill_date": "2026-12-02",
            "tax_level": "TRANSACTION",
            "lines": [{
                "item_id": context["item_id"],
                "account_id": context["purchase_account_id"],
                "quantity": "10",
                "rate": "10",
            }],
        },
    )
    assert bill.status_code == 201, bill.text
    opened = client.post(f"/api/v1/shops/{shop_id}/bills/{bill.json()['id']}/open")
    assert opened.status_code == 200, opened.text
    bill_line_id = opened.json()["lines"][0]["id"]
    receipt = client.post(
        f"/api/v1/shops/{shop_id}/bills/{bill.json()['id']}/inventory-receipts",
        json={
            "receipt_date": "2026-12-03",
            "lines": [{"bill_item_id": bill_line_id, "quantity_received": "2"}],
        },
    )
    assert receipt.status_code == 409
    assert Decimal(
        client.get(f"/api/v1/shops/{shop_id}/inventory").json()[0]["on_hand"]
    ) == Decimal("0.0000")


def test_standalone_bill_can_be_edited_opened_and_voided_without_stock_changes(client):
    context = _create_shop_vendor_item(client)
    shop_id = context["shop_id"]
    base = f"/api/v1/shops/{shop_id}/bills"
    payload = {
        "vendor_id": context["vendor_id"], "delivery_address_id": context["address_id"],
        "bill_date": "2026-12-04", "tax_level": "ITEM",
        "lines": [{"item_id": context["item_id"], "account_id": context["purchase_account_id"],
                   "quantity": "15", "rate": "10"}],
    }
    created = client.post(base, json=payload)
    assert created.status_code == 201, created.text
    bill = created.json()
    assert bill["purchase_order_id"] is None
    assert Decimal(bill["total"]) == Decimal("177.00")
    payload["purchase_order_id"] = None
    payload["lines"][0]["quantity"] = "20"
    updated = client.put(f"{base}/{bill['id']}", json=payload)
    assert updated.status_code == 200, updated.text
    assert Decimal(updated.json()["total"]) == Decimal("236.00")
    opened = client.post(f"{base}/{bill['id']}/open")
    assert opened.status_code == 200, opened.text
    assert Decimal(opened.json()["balance_due"]) == Decimal("236.00")
    voided = client.post(f"{base}/{bill['id']}/void")
    assert voided.status_code == 200, voided.text
    db = client.app.state.test_sessions()
    try:
        assert db.scalars(select(InventoryMovement)).all() == []
        assert db.scalars(select(InventoryBalance)).all() == []
    finally:
        db.close()


def test_inventory_opening_stock_can_only_be_recorded_once_per_item(client):
    context = _create_shop_vendor_item(client)
    base = f"/api/v1/shops/{context['shop_id']}"
    payload = {
        "lines": [{
            "item_id": context["item_id"],
            "quantity": "12",
            "unit_cost": "4.25",
        }]
    }

    recorded = client.post(f"{base}/inventory/opening-balances", json=payload)
    assert recorded.status_code == 201, recorded.text
    assert recorded.json()["items_updated"] == 1

    row = client.get(f"{base}/inventory").json()[0]
    assert Decimal(row["on_hand"]) == Decimal("12.0000")
    assert Decimal(row["available"]) == Decimal("12.0000")
    assert Decimal(row["stock_value"]) == Decimal("51.00")
    assert Decimal(row["average_unit_cost"]) == Decimal("4.2500")
    assert row["opening_balance_allowed"] is False

    repeated = client.post(f"{base}/inventory/opening-balances", json=payload)
    assert repeated.status_code == 409


def test_bill_inventory_receipt_tracks_partial_receipts_and_reverses_on_bill_void(client):
    context = _create_shop_vendor_item(client)
    base = f"/api/v1/shops/{context['shop_id']}"
    opening = client.post(f"{base}/inventory/opening-balances", json={
        "lines": [{
            "item_id": context["item_id"],
            "quantity": "12",
            "unit_cost": "5",
        }]
    })
    assert opening.status_code == 201, opening.text
    created = client.post(f"{base}/bills", json={
        "vendor_id": context["vendor_id"],
        "delivery_address_id": context["address_id"],
        "bill_date": "2026-12-04",
        "tax_level": "ITEM",
        "lines": [{
            "item_id": context["item_id"],
            "account_id": context["purchase_account_id"],
            "quantity": "5",
            "rate": "10",
        }],
    })
    assert created.status_code == 201, created.text
    bill_id = created.json()["id"]
    opened = client.post(f"{base}/bills/{bill_id}/open")
    assert opened.status_code == 200, opened.text
    bill_item_id = opened.json()["lines"][0]["id"]

    receipt = client.post(f"{base}/bills/{bill_id}/inventory-receipts", json={
        "receipt_date": "2026-12-05",
        "lines": [{
            "bill_item_id": bill_item_id,
            "quantity_received": "2",
        }],
    })
    assert receipt.status_code == 201, receipt.text
    received_bill = client.get(f"{base}/bills/{bill_id}").json()
    assert Decimal(received_bill["lines"][0]["received_quantity"]) == Decimal("2.0000")
    assert Decimal(received_bill["lines"][0]["remaining_quantity"]) == Decimal("3.0000")
    stock = client.get(f"{base}/inventory").json()[0]
    assert Decimal(stock["on_hand"]) == Decimal("14.0000")
    assert Decimal(stock["available"]) == Decimal("14.0000")
    assert Decimal(stock["stock_value"]) == Decimal("80.00")

    over_receipt = client.post(f"{base}/bills/{bill_id}/inventory-receipts", json={
        "receipt_date": "2026-12-06",
        "lines": [{
            "bill_item_id": bill_item_id,
            "quantity_received": "4",
        }],
    })
    assert over_receipt.status_code == 409

    voided = client.post(f"{base}/bills/{bill_id}/void")
    assert voided.status_code == 200, voided.text
    voided_bill = client.get(f"{base}/bills/{bill_id}").json()
    assert Decimal(voided_bill["lines"][0]["received_quantity"]) == Decimal("0.0000")
    stock_after_void = client.get(f"{base}/inventory").json()[0]
    assert Decimal(stock_after_void["on_hand"]) == Decimal("12.0000")
    assert Decimal(stock_after_void["stock_value"]) == Decimal("60.00")


def test_bill_purchase_packs_convert_to_stock_unit_and_pos_sells_fractional_quantity(client):
    context = _create_shop_vendor_item(client)
    base = f"/api/v1/shops/{context['shop_id']}"
    units = client.get(f"{base}/masters/units").json()
    stock_unit_id = next(unit["id"] for unit in units if unit["abbreviation"] == "kg")
    purchase_unit_id = next(unit["id"] for unit in units if unit["abbreviation"] == "bag")
    accounts = client.get(f"{base}/masters/accounts").json()
    sales_account_id = next(account["id"] for account in accounts if account["system_key"] == "SALES")
    item = client.post(
        f"{base}/items",
        json={
            "name": "Loose rice",
            "unit_id": stock_unit_id,
            "purchase_unit_id": purchase_unit_id,
            "purchase_conversion_factor": "25",
            "purchase_info_enabled": True,
            "cost_price": "250",
            "purchase_account_id": context["purchase_account_id"],
            "sales_info_enabled": True,
            "selling_price": "15",
            "sales_account_id": sales_account_id,
        },
    )
    assert item.status_code == 201, item.text
    item_id = item.json()["id"]
    bill = client.post(
        f"{base}/bills",
        json={
            "vendor_id": context["vendor_id"],
            "delivery_address_id": context["address_id"],
            "bill_date": "2026-12-05",
            "tax_level": "ITEM",
            "lines": [{
                "item_id": item_id,
                "account_id": context["purchase_account_id"],
                "quantity": "10",
                "rate": "250",
            }],
        },
    )
    assert bill.status_code == 201, bill.text
    bill_id = bill.json()["id"]
    opened = client.post(f"{base}/bills/{bill_id}/open")
    assert opened.status_code == 200, opened.text
    bill_line = opened.json()["lines"][0]
    assert bill_line["purchase_unit_id"] == purchase_unit_id
    assert Decimal(bill_line["purchase_conversion_factor"]) == Decimal("25.0000")
    receipt = client.post(
        f"{base}/bills/{bill_id}/inventory-receipts",
        json={
            "receipt_date": "2026-12-05",
            "lines": [{
                "bill_item_id": bill_line["id"],
                "quantity_received": "10",
            }],
        },
    )
    assert receipt.status_code == 201, receipt.text
    stock = next(row for row in client.get(f"{base}/inventory").json() if row["item_id"] == item_id)
    assert Decimal(stock["on_hand"]) == Decimal("250.0000")
    assert Decimal(stock["stock_value"]) == Decimal("2500.00")

    sale = client.post(
        f"{base}/pos/sales",
        json={
            "sale_date": "2026-12-05",
            "lines": [{"item_id": item_id, "quantity": "1.25"}],
        },
    )
    assert sale.status_code == 201, sale.text
    completed = client.post(
        f"{base}/pos/sales/{sale.json()['id']}/complete", json={"payments": []}
    )
    assert completed.status_code == 200, completed.text
    assert Decimal(completed.json()["lines"][0]["quantity"]) == Decimal("1.2500")
    stock_after_sale = next(
        row for row in client.get(f"{base}/inventory").json() if row["item_id"] == item_id
    )
    assert Decimal(stock_after_sale["on_hand"]) == Decimal("248.7500")


def test_units_are_predefined_and_cannot_be_customized(client):
    shop = client.post("/api/v1/shops", json={"shop_name": "Fixed Units Shop"})
    assert shop.status_code == 201, shop.text
    shop_id = shop.json()["id"]
    units = client.get(f"/api/v1/shops/{shop_id}/masters/units").json()
    assert {unit["abbreviation"] for unit in units if unit["is_predefined"]} >= {
        "pc", "kg", "m", "bag", "roll"
    }
    response = client.post(
        f"/api/v1/shops/{shop_id}/masters/units",
        json={"name": "Sack", "abbreviation": "sack"},
    )
    assert response.status_code == 409


def test_stock_actions_cover_manual_add_stock_decrease_and_reversal(client):
    context = _create_shop_vendor_item(client)
    base = f"/api/v1/shops/{context['shop_id']}"

    manual = client.post(f"{base}/inventory/actions", json={
        "action_type": "MANUAL_RECEIPT",
        "action_date": "2026-12-07",
        "lines": [{
            "item_id": context["item_id"],
            "quantity": "10",
            "unit_cost": "10",
        }],
    })
    assert manual.status_code == 201, manual.text
    assert manual.json()["reason"] is None
    adjustment = client.post(f"{base}/inventory/actions", json={
        "action_type": "STOCK_ADJUSTMENT",
        "action_date": "2026-12-07",
        "adjustment_direction": "DECREASE",
        "reason_code": "OTHER",
        "reason": "Expired stock",
        "lines": [{"item_id": context["item_id"], "quantity": "2"}],
    })
    assert adjustment.status_code == 201, adjustment.text
    assert adjustment.json()["adjustment_direction"] == "DECREASE"
    assert adjustment.json()["reason_code"] == "OTHER"
    for removed_type in ("QUARANTINE", "RELEASE", "SUPPLIER_RETURN"):
        removed_action = client.post(f"{base}/inventory/actions", json={
            "action_type": removed_type,
            "action_date": "2026-12-07",
            "lines": [{"item_id": context["item_id"], "quantity": "1"}],
        })
        assert removed_action.status_code == 422

    stock = client.get(f"{base}/inventory").json()[0]
    assert Decimal(stock["on_hand"]) == Decimal("8.0000")
    assert Decimal(stock["available"]) == Decimal("8.0000")
    assert Decimal(stock["stock_value"]) == Decimal("80.00")

    db = client.app.state.test_sessions()
    try:
        loss_account = db.scalar(
            select(Account).where(
                Account.shop_id == context["shop_id"],
                Account.system_key == "INVENTORY_LOSS",
            )
        )
        loss_journal = db.scalar(
            select(JournalLine).where(
                JournalLine.shop_id == context["shop_id"],
                JournalLine.account_id == loss_account.id,
            )
        )
        assert loss_journal.debit == Decimal("20.00")
        purchases_account = db.scalar(
            select(Account).where(
                Account.shop_id == context["shop_id"],
                Account.system_key == "PURCHASES",
            )
        )
        manual_journal = db.scalar(
            select(JournalLine).where(
                JournalLine.shop_id == context["shop_id"],
                JournalLine.account_id == purchases_account.id,
            )
        )
        assert manual_journal.credit == Decimal("100.00")
    finally:
        db.close()

    reversed_adjustment = client.post(
        f"{base}/inventory/actions/{adjustment.json()['id']}/void"
    )
    assert reversed_adjustment.status_code == 200, reversed_adjustment.text
    restored = client.get(f"{base}/inventory").json()[0]
    assert Decimal(restored["on_hand"]) == Decimal("10.0000")
    assert Decimal(restored["stock_value"]) == Decimal("100.00")


def test_stock_increase_uses_item_cost_and_posts_adjustment_gain(client):
    context = _create_shop_vendor_item(client)
    base = f"/api/v1/shops/{context['shop_id']}"
    response = client.post(f"{base}/inventory/actions", json={
        "action_type": "STOCK_ADJUSTMENT",
        "action_date": "2026-12-08",
        "adjustment_direction": "INCREASE",
        "reason_code": "PHYSICAL_COUNT",
        "lines": [{"item_id": context["item_id"], "quantity": "3"}],
    })
    assert response.status_code == 201, response.text
    stock = client.get(f"{base}/inventory").json()[0]
    assert Decimal(stock["on_hand"]) == Decimal("3.0000")
    assert Decimal(stock["stock_value"]) == Decimal("30.00")

    db = client.app.state.test_sessions()
    try:
        gain_account = db.scalar(
            select(Account).where(
                Account.shop_id == context["shop_id"],
                Account.system_key == "INVENTORY_ADJUSTMENT_GAIN",
            )
        )
        gain_journal = db.scalar(
            select(JournalLine).where(
                JournalLine.shop_id == context["shop_id"],
                JournalLine.account_id == gain_account.id,
            )
        )
        assert gain_journal.credit == Decimal("30.00")
    finally:
        db.close()


def test_stock_adjustments_require_reason_and_other_details(client):
    context = _create_shop_vendor_item(client)
    base = f"/api/v1/shops/{context['shop_id']}"
    missing_reason = client.post(f"{base}/inventory/actions", json={
        "action_type": "STOCK_ADJUSTMENT",
        "action_date": "2026-12-08",
        "adjustment_direction": "DECREASE",
        "lines": [{"item_id": context["item_id"], "quantity": "1"}],
    })
    assert missing_reason.status_code == 422

    missing_details = client.post(f"{base}/inventory/actions", json={
        "action_type": "STOCK_ADJUSTMENT",
        "action_date": "2026-12-08",
        "adjustment_direction": "INCREASE",
        "reason_code": "OTHER",
        "lines": [{"item_id": context["item_id"], "quantity": "1"}],
    })
    assert missing_details.status_code == 422


def test_manual_stock_add_credits_the_items_purchase_account(client):
    context = _create_shop_vendor_item(client)
    base = f"/api/v1/shops/{context['shop_id']}"
    account_response = client.post(
        f"{base}/masters/accounts",
        json={
            "code": "CUSTOM-PURCHASES",
            "name": "Custom Purchases",
            "account_type": "EXPENSE",
        },
    )
    assert account_response.status_code == 201, account_response.text
    custom_account_id = account_response.json()["id"]

    db = client.app.state.test_sessions()
    try:
        item = db.scalar(select(Item).where(Item.id == context["item_id"]))
        item.purchase_account_id = custom_account_id
        db.commit()
    finally:
        db.close()

    manual = client.post(
        f"{base}/inventory/actions",
        json={
            "action_type": "MANUAL_RECEIPT",
            "action_date": "2026-12-07",
            "lines": [{
                "item_id": context["item_id"],
                "quantity": "2",
                "unit_cost": "7.50",
            }],
        },
    )
    assert manual.status_code == 201, manual.text

    db = client.app.state.test_sessions()
    try:
        purchase_credit = db.scalar(
            select(JournalLine).where(
                JournalLine.shop_id == context["shop_id"],
                JournalLine.account_id == custom_account_id,
            )
        )
        assert purchase_credit.credit == Decimal("15.00")
    finally:
        db.close()


def test_bill_can_link_and_unlink_po_but_linked_validation_remains(client):
    context = _create_shop_vendor_item(client)
    po = _create_po(client, context)
    base = f"/api/v1/shops/{context['shop_id']}/bills"
    payload = {
        "vendor_id": context["vendor_id"], "delivery_address_id": context["address_id"],
        "bill_date": "2026-12-04", "tax_level": "TRANSACTION",
        "lines": [{"item_id": context["item_id"], "account_id": context["purchase_account_id"],
                   "quantity": "11", "rate": "10"}],
    }
    bill = client.post(base, json=payload)
    assert bill.status_code == 201, bill.text
    payload["purchase_order_id"] = po["id"]
    assert client.put(f"{base}/{bill.json()['id']}", json=payload).status_code == 409
    payload["lines"][0]["quantity"] = "10"
    linked = client.put(f"{base}/{bill.json()['id']}", json=payload)
    assert linked.status_code == 200, linked.text
    payload["purchase_order_id"] = None
    unlinked = client.put(f"{base}/{bill.json()['id']}", json=payload)
    assert unlinked.status_code == 200, unlinked.text
    assert unlinked.json()["purchase_order_id"] is None
    payload["purchase_order_id"] = 99999
    assert client.put(f"{base}/{bill.json()['id']}", json=payload).status_code == 422
    other_vendor = client.post(
        f"/api/v1/shops/{context['shop_id']}/masters/vendors", json={"name": "Other Vendor"}
    )
    assert other_vendor.status_code == 201
    payload["purchase_order_id"] = po["id"]
    payload["vendor_id"] = other_vendor.json()["id"]
    assert client.put(f"{base}/{bill.json()['id']}", json=payload).status_code == 422


def test_bill_mixed_settlement_payment_void_and_credit_restore(client):
    context = _create_shop_vendor_item(client)
    po = _create_po(client, context)
    shop_id = context["shop_id"]

    credit = client.post(
        f"/api/v1/shops/{shop_id}/vendor-credits",
        json={
            "vendor_id": context["vendor_id"],
            "delivery_address_id": context["address_id"],
            "credit_date": "2026-12-03",
            "tax_level": "TRANSACTION",
            "lines": [
                {"account_id": context["purchase_account_id"], "quantity": "2", "rate": "10"}
            ],
        },
    )
    assert credit.status_code == 201, credit.text
    credit_id = credit.json()["id"]
    opened_credit = client.post(
        f"/api/v1/shops/{shop_id}/vendor-credits/{credit_id}/open"
    )
    assert opened_credit.status_code == 200, opened_credit.text

    bill = client.post(
        f"/api/v1/shops/{shop_id}/bills",
        json={
            "vendor_id": context["vendor_id"],
            "purchase_order_id": po["id"],
            "delivery_address_id": context["address_id"],
            "bill_date": "2026-12-04",
            "due_date": "2026-12-30",
            "tax_level": "TRANSACTION",
            "lines": [
                {
                    "item_id": context["item_id"],
                    "account_id": context["purchase_account_id"],
                    "quantity": "6",
                    "rate": "10",
                }
            ],
        },
    )
    assert bill.status_code == 201, bill.text
    bill_id = bill.json()["id"]
    overbilled = client.post(
        f"/api/v1/shops/{shop_id}/bills",
        json={
            "vendor_id": context["vendor_id"],
            "purchase_order_id": po["id"],
            "delivery_address_id": context["address_id"],
            "bill_date": "2026-12-04",
            "tax_level": "TRANSACTION",
            "lines": [
                {
                    "item_id": context["item_id"],
                    "account_id": context["purchase_account_id"],
                    "quantity": "5",
                    "rate": "10",
                }
            ],
        },
    )
    assert overbilled.status_code == 409
    opened = client.post(
        f"/api/v1/shops/{shop_id}/bills/{bill_id}/open",
        json={
            "credit_allocations": [{"vendor_credit_id": credit_id, "amount": "10"}],
            "payments": [
                {
                    "vendor_id": context["vendor_id"],
                    "bill_id": bill_id,
                    "payment_amount": "20",
                    "payment_date": "2026-12-04",
                    "payment_mode": "CASH",
                    "paid_through_account_id": context["cash_account_id"],
                }
            ],
        },
    )
    assert opened.status_code == 200, opened.text
    assert opened.json()["balance_due"] == "30.00"
    assert opened.json()["status"] == "PARTIALLY_PAID"
    initial_payment_id = opened.json()["payments"][0]["id"]
    excessive_credit = client.post(
        f"/api/v1/shops/{shop_id}/bills/{bill_id}/settlements",
        json={
            "credit_allocation": {"vendor_credit_id": credit_id, "amount": "11"}
        },
    )
    assert excessive_credit.status_code == 409

    payment = client.post(
        f"/api/v1/shops/{shop_id}/payments-made",
        json={
            "vendor_id": context["vendor_id"],
            "bill_id": bill_id,
            "payment_amount": "30",
            "payment_date": "2026-12-05",
            "payment_mode": "BANK",
            "paid_through_account_id": context["cash_account_id"],
        },
    )
    assert payment.status_code == 201, payment.text
    payment_id = payment.json()["id"]
    paid = client.post(
        f"/api/v1/shops/{shop_id}/payments-made/{payment_id}/paid"
    )
    assert paid.status_code == 200, paid.text
    assert paid.json()["status"] == "PAID"

    overpay = client.post(
        f"/api/v1/shops/{shop_id}/payments-made",
        json={
            "vendor_id": context["vendor_id"],
            "bill_id": bill_id,
            "payment_amount": "1",
            "payment_date": "2026-12-05",
            "payment_mode": "CASH",
            "paid_through_account_id": context["cash_account_id"],
        },
    )
    assert overpay.status_code == 201
    rejected = client.post(
        f"/api/v1/shops/{shop_id}/payments-made/{overpay.json()['id']}/paid"
    )
    assert rejected.status_code == 409

    void_payment = client.post(
        f"/api/v1/shops/{shop_id}/payments-made/{payment_id}/void"
    )
    assert void_payment.status_code == 200, void_payment.text
    void_initial_payment = client.post(
        f"/api/v1/shops/{shop_id}/payments-made/{initial_payment_id}/void"
    )
    assert void_initial_payment.status_code == 200, void_initial_payment.text
    void_bill = client.post(f"/api/v1/shops/{shop_id}/bills/{bill_id}/void")
    assert void_bill.status_code == 200, void_bill.text

    db = client.app.state.test_sessions()
    try:
        bill_row = db.scalar(select(Bill).where(Bill.id == bill_id))
        credit_row = db.scalar(select(VendorCredit).where(VendorCredit.id == credit_id))
        payment_row = db.scalar(select(PaymentMade).where(PaymentMade.id == payment_id))
        journal_entries = db.scalars(
            select(JournalEntry).where(
                JournalEntry.shop_id == shop_id,
                JournalEntry.source_type == "BILL",
                JournalEntry.source_id == bill_id,
            )
        ).all()
        assert bill_row.status == BillStatus.VOID
        assert credit_row.status == VendorCreditStatus.OPEN
        assert credit_row.credits_remaining == Decimal("20.00")
        assert payment_row.status == PaymentStatus.VOID
        assert {entry.kind for entry in journal_entries} == {
            JournalKind.ORIGINAL,
            JournalKind.REVERSAL,
        }
    finally:
        db.close()


def test_items_reject_negative_dimensions_and_duplicate_sku(client):
    context = _create_shop_vendor_item(client)
    shop_id = context["shop_id"]
    accounts = client.get(f"/api/v1/shops/{shop_id}/masters/accounts").json()
    purchase_account_id = next(
        account["id"] for account in accounts if account["system_key"] == "PURCHASES"
    )
    units = client.get(f"/api/v1/shops/{shop_id}/masters/units").json()
    unit_response = next(unit for unit in units if unit["abbreviation"] == "box")
    item = {
        "name": "Rice duplicate",
        "unit_id": unit_response["id"],
        "sku": "rice-001",
        "length_cm": "-1",
        "purchase_info_enabled": True,
        "cost_price": "5.00",
        "purchase_account_id": purchase_account_id,
    }
    invalid = client.post(f"/api/v1/shops/{shop_id}/items", json=item)
    assert invalid.status_code == 422
    item["length_cm"] = "1"
    duplicate = client.post(f"/api/v1/shops/{shop_id}/items", json=item)
    assert duplicate.status_code == 409


def test_item_gst_defaults_to_18_and_can_be_zero(client):
    context = _create_shop_vendor_item(client)
    base = f"/api/v1/shops/{context['shop_id']}/items"
    item = client.get(f"{base}/{context['item_id']}").json()
    assert Decimal(str(item["gst_rate_percent"])) == Decimal("18")
    created = client.post(base, json={"name": "Exempt item", "unit_id": item["unit_id"], "gst_rate_percent": 0})
    assert created.status_code == 201, created.text
    assert Decimal(str(created.json()["gst_rate_percent"])) == Decimal("0")


def test_purchase_order_uses_item_gst_after_order_discount(client):
    context = _create_shop_vendor_item(client)
    base = f"/api/v1/shops/{context['shop_id']}"
    payload = {
        "vendor_id": context["vendor_id"],
        "delivery_address_id": context["address_id"],
        "order_date": "2026-12-01",
        "tax_level": "ITEM",
        "discount_scope": "ORDER",
        "order_discount": "10",
        "lines": [{"item_id": context["item_id"], "account_id": context["purchase_account_id"], "quantity": "10", "rate": "10"}],
    }
    response = client.post(f"{base}/purchase-orders", json=payload)
    assert response.status_code == 201, response.text
    assert Decimal(str(response.json()["tax_amount"])) == Decimal("16.20")
    assert Decimal(str(response.json()["total"])) == Decimal("106.20")

    payload["tcs_tax_id"] = 1
    assert client.post(f"{base}/purchase-orders", json=payload).status_code == 422
    payload.pop("tcs_tax_id")
    payload["lines"][0]["tds_tax_id"] = 1
    assert client.post(f"{base}/purchase-orders", json=payload).status_code == 422
    assert client.post(f"{base}/masters/tax-codes", json={"code": "TDS", "name": "TDS", "tax_type": "TDS", "rate_percent": 1}).status_code == 422


def test_discounted_item_gst_bill_posts_to_input_gst(client):
    context = _create_shop_vendor_item(client)
    po = _create_po(client, context)
    base = f"/api/v1/shops/{context['shop_id']}"
    response = client.post(
        f"{base}/bills",
        json={
            "vendor_id": context["vendor_id"],
            "purchase_order_id": po["id"],
            "delivery_address_id": context["address_id"],
            "bill_date": "2026-12-02",
            "tax_level": "ITEM",
            "discount_scope": "ORDER",
            "order_discount_percent": "10",
            "lines": [{"item_id": context["item_id"], "account_id": context["purchase_account_id"], "quantity": "10", "rate": "10"}],
        },
    )
    assert response.status_code == 201, response.text
    assert Decimal(str(response.json()["discount_amount"])) == Decimal("10.00")
    assert Decimal(str(response.json()["tax_amount"])) == Decimal("16.20")
    opened = client.post(f"{base}/bills/{response.json()['id']}/open")
    assert opened.status_code == 200, opened.text
    assert Decimal(str(opened.json()["balance_due"])) == Decimal("106.20")
    with client.app.state.test_sessions() as session:
        gst_line = session.scalar(
            select(JournalLine)
            .join(Account, JournalLine.account_id == Account.id)
            .where(JournalLine.shop_id == context["shop_id"], Account.system_key == "GST_INPUT")
        )
        assert gst_line is not None
        assert gst_line.debit == Decimal("16.20")


def test_bill_percentage_snapshots_and_tax_calculation(client):
    context = _create_shop_vendor_item(client)
    base = f"/api/v1/shops/{context['shop_id']}/bills"
    payload = {
        "vendor_id": context["vendor_id"], "delivery_address_id": context["address_id"],
        "bill_date": "2026-12-02", "tax_level": "ITEM", "discount_scope": "ITEM",
        "lines": [{"item_id": context["item_id"], "account_id": context["purchase_account_id"],
                   "quantity": "1", "rate": "100", "discount_percent": "10",
                   "gst_rate_percent": "5"}],
        "client_total": "94.50",
    }
    created = client.post(base, json=payload)
    assert created.status_code == 201, created.text
    bill = created.json()
    assert Decimal(bill["tax_amount"]) == Decimal("4.50")
    assert Decimal(bill["lines"][0]["gst_rate_percent"]) == Decimal("5")
    payload.update({
        "tax_level": "TRANSACTION", "transaction_gst_percent": "18",
        "discount_scope": "ORDER", "order_discount_percent": "10",
        "client_total": "106.20",
    })
    payload["lines"][0]["discount_percent"] = "0"
    updated = client.put(f"{base}/{bill['id']}", json=payload)
    assert updated.status_code == 200, updated.text
    saved = client.get(f"{base}/{bill['id']}").json()
    assert Decimal(saved["transaction_gst_percent"]) == Decimal("18")
    assert Decimal(saved["order_discount_percent"]) == Decimal("10")
    assert Decimal(saved["tax_amount"]) == Decimal("16.20")
    assert Decimal(saved["total"]) == Decimal("106.20")
    opened = client.post(f"{base}/{bill['id']}/open")
    assert opened.status_code == 200, opened.text
    assert Decimal(opened.json()["balance_due"]) == Decimal("106.20")
    payload["transaction_gst_percent"] = "101"
    assert client.post(base, json=payload).status_code == 422
    payload["tax_level"] = "ITEM"
    payload["transaction_gst_percent"] = "18"
    assert client.post(base, json=payload).status_code == 422


def test_vendor_credit_percentages_are_saved_and_posted(client):
    context = _create_shop_vendor_item(client)
    base = f"/api/v1/shops/{context['shop_id']}/vendor-credits"
    payload = {
        "vendor_id": context["vendor_id"], "delivery_address_id": context["address_id"],
        "credit_date": "2026-12-03", "tax_level": "ITEM", "discount_scope": "ITEM",
        "lines": [{"item_id": context["item_id"], "account_id": context["purchase_account_id"],
                   "quantity": "2", "rate": "100", "discount_percent": "10",
                   "gst_rate_percent": "5"}],
        "client_total": "189.00",
    }
    created = client.post(base, json=payload)
    assert created.status_code == 201, created.text
    credit = created.json()
    assert Decimal(credit["total"]) == Decimal("189.00")
    assert Decimal(credit["tax_amount"]) == Decimal("9.00")
    assert Decimal(credit["lines"][0]["discount_percent"]) == Decimal("10")
    assert Decimal(credit["lines"][0]["gst_rate_percent"]) == Decimal("5")
    opened = client.post(f"{base}/{credit['id']}/open")
    assert opened.status_code == 200, opened.text
    assert Decimal(opened.json()["credits_remaining"]) == Decimal("189.00")
    with client.app.state.test_sessions() as session:
        journal_lines = session.scalars(
            select(JournalLine).join(JournalEntry, JournalLine.journal_entry_id == JournalEntry.id)
            .where(JournalEntry.source_type == "VENDOR_CREDIT", JournalEntry.source_id == credit["id"])
        ).all()
        assert sum(line.debit for line in journal_lines) == Decimal("189.00")
        assert sum(line.credit for line in journal_lines) == Decimal("189.00")
        assert session.scalars(select(InventoryMovement)).all() == []

    payload["discount_scope"] = "ORDER"
    payload["lines"][0]["discount_percent"] = "0"
    payload["order_discount_percent"] = "10"
    payload["client_total"] = "189.00"
    draft = client.post(base, json=payload)
    assert draft.status_code == 201, draft.text
    assert Decimal(draft.json()["discount_amount"]) == Decimal("20.00")
    payload["tax_level"] = "TRANSACTION"
    payload["transaction_gst_percent"] = "18"
    payload["client_total"] = "212.40"
    updated = client.put(f"{base}/{draft.json()['id']}", json=payload)
    assert updated.status_code == 200, updated.text
    saved = client.get(f"{base}/{draft.json()['id']}").json()
    assert Decimal(saved["transaction_gst_percent"]) == Decimal("18")
    assert Decimal(saved["order_discount_percent"]) == Decimal("10")
    assert Decimal(saved["tax_amount"]) == Decimal("32.40")
    assert Decimal(saved["total"]) == Decimal("212.40")
    assert client.post(f"{base}/{draft.json()['id']}/open").status_code == 200
    payload["transaction_gst_percent"] = "101"
    assert client.post(base, json=payload).status_code == 422
    payload["transaction_gst_percent"] = "18"
    payload["lines"][0]["discount_percent"] = "10"
    assert client.post(base, json=payload).status_code == 422


def test_vendor_credit_legacy_fixed_discount_still_works(client):
    context = _create_shop_vendor_item(client)
    base = f"/api/v1/shops/{context['shop_id']}/vendor-credits"
    payload = {
        "vendor_id": context["vendor_id"], "delivery_address_id": context["address_id"],
        "credit_date": "2026-12-03", "tax_level": "TRANSACTION", "discount_amount": "5.13",
        "lines": [{"item_id": context["item_id"], "account_id": context["purchase_account_id"],
                   "quantity": "1", "rate": "100"}],
    }
    created = client.post(base, json=payload)
    assert created.status_code == 201, created.text
    assert created.json()["discount_scope"] == "ORDER"
    updated = client.put(f"{base}/{created.json()['id']}", json=payload)
    assert updated.status_code == 200, updated.text
    assert Decimal(updated.json()["total"]) == Decimal("94.87")
    opened = client.post(f"{base}/{created.json()['id']}/open")
    assert opened.status_code == 200, opened.text


def test_vendor_advance_can_be_applied_refunded_and_restored_on_bill_void(client):
    context = _create_shop_vendor_item(client)
    shop_id = context["shop_id"]
    base = f"/api/v1/shops/{shop_id}"
    advance = client.post(f"{base}/vendor-credits", json={
        "credit_type": "ADVANCE",
        "vendor_id": context["vendor_id"], "amount": "100", "payment_date": "2026-12-01",
        "payment_mode": "CASH", "paid_through_account_id": context["cash_account_id"],
    })
    assert advance.status_code == 201, advance.text
    credit = advance.json()
    credit_id = credit["id"]
    advance_id = credit["advance"]["id"]
    assert credit["credit_type"] == "ADVANCE"
    assert credit["status"] == "OPEN"
    assert Decimal(credit["credits_remaining"]) == 100
    assert any(row["id"] == credit_id for row in client.get(f"{base}/vendor-credits").json())
    assert client.post(f"{base}/vendor-credits/{credit_id}/open").status_code == 409
    bill = client.post(f"{base}/bills", json={
        "vendor_id": context["vendor_id"], "delivery_address_id": context["address_id"],
        "bill_date": "2026-12-02", "tax_level": "TRANSACTION",
        "lines": [{"item_id": context["item_id"], "account_id": context["purchase_account_id"],
                   "quantity": "1", "rate": "60"}],
    })
    assert bill.status_code == 201, bill.text
    bill_id = bill.json()["id"]
    assert client.post(f"{base}/bills/{bill_id}/open").status_code == 200
    applied = client.post(f"{base}/bills/{bill_id}/settlements", json={
        "credit_allocation": {"vendor_credit_id": credit_id, "amount": "60"},
    })
    assert applied.status_code == 200, applied.text
    assert Decimal(client.get(f"{base}/bills/{bill_id}").json()["balance_due"]) == 0
    assert Decimal(client.get(f"{base}/vendor-advances/{advance_id}").json()["remaining"]) == 40
    assert Decimal(client.get(f"{base}/vendor-credits/{credit_id}").json()["credits_remaining"]) == 40
    assert client.post(f"{base}/vendor-advances/{advance_id}/void").status_code == 409
    assert client.post(f"{base}/vendor-advances/{advance_id}/refunds", json={
        "amount": "41", "refund_date": "2026-12-03", "received_account_id": context["cash_account_id"],
    }).status_code == 409
    refund = client.post(f"{base}/vendor-advances/{advance_id}/refunds", json={
        "amount": "10", "refund_date": "2026-12-03", "received_account_id": context["cash_account_id"],
    })
    assert refund.status_code == 201, refund.text
    assert client.post(f"{base}/bills/{bill_id}/void").status_code == 200
    detail = client.get(f"{base}/vendor-advances/{advance_id}").json()
    assert Decimal(detail["remaining"]) == 90
    restored_credit = client.get(f"{base}/vendor-credits/{credit_id}").json()
    assert Decimal(restored_credit["credits_remaining"]) == 90
    assert restored_credit["status"] == "PARTIALLY_APPLIED"
    assert detail["allocations"][0]["reversed_at"] is not None
    assert len(detail["refunds"]) == 1
    with client.app.state.test_sessions() as session:
        entries = session.scalars(select(JournalEntry).where(JournalEntry.shop_id == shop_id)).all()
        for entry in entries:
            lines = session.scalars(select(JournalLine).where(JournalLine.journal_entry_id == entry.id)).all()
            assert sum(line.debit for line in lines) == sum(line.credit for line in lines)
        original = next(entry for entry in entries if entry.source_type == "VENDOR_ADVANCE")
        original_lines = session.execute(
            select(Account.system_key, JournalLine.debit, JournalLine.credit)
            .join(Account, Account.id == JournalLine.account_id)
            .where(JournalLine.journal_entry_id == original.id)
        ).all()
        assert ("VENDOR_ADVANCES", Decimal("100.00"), Decimal("0.00")) in original_lines
        assert ("CASH", Decimal("0.00"), Decimal("100.00")) in original_lines
        assert session.scalars(select(InventoryMovement)).all() == []


def test_vendor_advance_rejects_cross_vendor_and_voids_unused(client):
    context = _create_shop_vendor_item(client)
    base = f"/api/v1/shops/{context['shop_id']}"
    other = client.post(f"{base}/masters/vendors", json={"name": "Other Vendor"}).json()
    advance = client.post(f"{base}/vendor-advances", json={
        "vendor_id": other["id"], "amount": "20", "payment_date": "2026-12-01",
        "payment_mode": "CASH", "paid_through_account_id": context["cash_account_id"],
    })
    assert advance.status_code == 201, advance.text
    advance_id = advance.json()["id"]
    bill = client.post(f"{base}/bills", json={
        "vendor_id": context["vendor_id"], "delivery_address_id": context["address_id"],
        "bill_date": "2026-12-02", "tax_level": "TRANSACTION",
        "lines": [{"account_id": context["purchase_account_id"], "quantity": 1, "rate": 20}],
    })
    assert bill.status_code == 201, bill.text
    bill_id = bill.json()["id"]
    assert client.post(f"{base}/bills/{bill_id}/open").status_code == 200
    assert client.post(f"{base}/bills/{bill_id}/settlements", json={
        "advance_allocation": {"advance_id": advance_id, "amount": 10},
    }).status_code == 422
    credit_id = advance.json()["credit_id"]
    assert client.post(f"{base}/vendor-credits/{credit_id}/void").status_code == 200
    assert client.get(f"{base}/vendor-credits/{credit_id}").json()["status"] == "VOID"
    assert client.post(f"{base}/vendor-advances/{advance_id}/void").status_code == 409


def test_items_can_be_archived_listed_and_restored(client):
    context = _create_shop_vendor_item(client)
    base = f"/api/v1/shops/{context['shop_id']}/items"

    archived = client.delete(f"{base}/{context['item_id']}")
    assert archived.status_code == 204
    assert client.get(base).json() == []

    archived_items = client.get(base, params={"archived": "true"}).json()
    assert len(archived_items) == 1
    assert archived_items[0]["id"] == context["item_id"]
    assert archived_items[0]["deleted_at"] is not None

    restored = client.post(f"{base}/{context['item_id']}/restore")
    assert restored.status_code == 200, restored.text
    assert restored.json()["deleted_at"] is None
    assert len(client.get(base).json()) == 1
    assert client.get(base, params={"archived": "true"}).json() == []


def test_archived_item_restore_rejects_an_active_duplicate_sku(client):
    context = _create_shop_vendor_item(client)
    base = f"/api/v1/shops/{context['shop_id']}/items"
    item = client.get(f"{base}/{context['item_id']}").json()

    archived = client.delete(f"{base}/{context['item_id']}")
    assert archived.status_code == 204
    replacement = client.post(
        base,
        json={"name": "Replacement rice", "unit_id": item["unit_id"], "sku": item["sku"]},
    )
    assert replacement.status_code == 201, replacement.text

    restored = client.post(f"{base}/{context['item_id']}/restore")
    assert restored.status_code == 409


def test_archived_master_can_be_restored(client):
    shop = client.post("/api/v1/shops", json={"shop_name": "Master Restore Shop"}).json()
    base = f"/api/v1/shops/{shop['id']}/masters/categories"
    category = client.post(base, json={"name": "Produce"})
    assert category.status_code == 201
    category_id = category.json()["id"]

    archived = client.delete(f"{base}/{category_id}")
    assert archived.status_code == 204
    assert client.get(base).json() == []
    assert len(client.get(base, params={"archived": "true"}).json()) == 1

    restored = client.post(f"{base}/{category_id}/restore")
    assert restored.status_code == 200, restored.text
    assert client.get(base).json()[0]["id"] == category_id


def test_draft_purchase_receive_can_be_edited_until_posted(client):
    context = _create_shop_vendor_item(client)
    po = _create_po(client, context)
    base = f"/api/v1/shops/{context['shop_id']}/purchase-receives"
    created = client.post(
        base,
        json={
            "purchase_order_id": po["id"],
            "received_date": "2026-12-02",
            "tracking_number": "OLD-REF",
            "lines": [{"purchase_order_item_id": po["lines"][0]["id"], "quantity_to_receive": "2"}],
        },
    )
    assert created.status_code == 201, created.text
    receive_id = created.json()["id"]

    update_payload = {
        "purchase_order_id": po["id"],
        "received_date": "2026-12-03",
        "tracking_number": "NEW-REF",
        "lines": [{"purchase_order_item_id": po["lines"][0]["id"], "quantity_to_receive": "4"}],
    }
    updated = client.put(f"{base}/{receive_id}", json=update_payload)
    assert updated.status_code == 200, updated.text
    assert updated.json()["tracking_number"] == "NEW-REF"
    assert float(updated.json()["lines"][0]["quantity_to_receive"]) == 4

    posted = client.post(f"{base}/{receive_id}/receive")
    assert posted.status_code == 200, posted.text
    rejected = client.put(f"{base}/{receive_id}", json=update_payload)
    assert rejected.status_code == 409


def test_draft_payment_can_be_edited_until_paid(client):
    context = _create_shop_vendor_item(client)
    po = _create_po(client, context)
    bills = f"/api/v1/shops/{context['shop_id']}/bills"
    bill = client.post(
        bills,
        json={
            "vendor_id": context["vendor_id"],
            "purchase_order_id": po["id"],
            "delivery_address_id": context["address_id"],
            "bill_date": "2026-12-02",
            "due_date": "2026-12-30",
            "tax_level": "TRANSACTION",
            "discount_scope": "NONE",
            "lines": [{
                "item_id": context["item_id"],
                "account_id": context["purchase_account_id"],
                "quantity": "1",
                "rate": "10",
            }],
        },
    )
    assert bill.status_code == 201, bill.text
    bill_id = bill.json()["id"]
    opened = client.post(f"{bills}/{bill_id}/open")
    assert opened.status_code == 200, opened.text

    payments = f"/api/v1/shops/{context['shop_id']}/payments-made"
    payment = client.post(
        payments,
        json={
            "vendor_id": context["vendor_id"],
            "bill_id": bill_id,
            "payment_amount": "2.00",
            "payment_date": "2026-12-03",
            "payment_mode": "BANK_TRANSFER",
            "paid_through_account_id": context["cash_account_id"],
        },
    )
    assert payment.status_code == 201, payment.text
    payment_id = payment.json()["id"]
    update_payload = {
        "vendor_id": context["vendor_id"],
        "bill_id": bill_id,
        "payment_amount": "3.00",
        "payment_date": "2026-12-04",
        "payment_mode": "UPI",
        "paid_through_account_id": context["cash_account_id"],
        "reference_number": "UPDATED-REF",
    }
    updated = client.put(f"{payments}/{payment_id}", json=update_payload)
    assert updated.status_code == 200, updated.text
    assert float(updated.json()["payment_amount"]) == 3
    assert updated.json()["reference_number"] == "UPDATED-REF"

    paid = client.post(f"{payments}/{payment_id}/paid")
    assert paid.status_code == 200, paid.text
    rejected = client.put(f"{payments}/{payment_id}", json=update_payload)
    assert rejected.status_code == 409


def test_shop_default_addresses_cannot_cross_shop_boundaries(client):
    first = client.post("/api/v1/shops", json={"shop_name": "First"}).json()
    second = client.post("/api/v1/shops", json={"shop_name": "Second"}).json()
    first_address = client.post(
        f"/api/v1/shops/{first['id']}/addresses",
        json={
            "label": "Address 1",
            "owner_type": "SHOP",
            "owner_id": first["id"],
            "line1": "First Road",
            "city": "Pune",
            "state": "Maharashtra",
            "postal_code": "411001",
        },
    ).json()
    second_address = client.post(
        f"/api/v1/shops/{second['id']}/addresses",
        json={
            "label": "Address 2",
            "owner_type": "SHOP",
            "owner_id": second["id"],
            "line1": "Second Road",
            "city": "Mumbai",
            "state": "Maharashtra",
            "postal_code": "400001",
        },
    ).json()
    assert client.patch(
        f"/api/v1/shops/{first['id']}",
        json={"default_address_id": first_address["id"]},
    ).status_code == 200
    cross_shop = client.patch(
        f"/api/v1/shops/{first['id']}",
        json={"default_address_id": second_address["id"]},
    )
    assert cross_shop.status_code == 422
