from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select

from app.models import (
    Account,
    Bill,
    BillStatus,
    InventoryBalance,
    InventoryMovement,
    JournalEntry,
    JournalLine,
    JournalKind,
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
    response = client.post(
        f"/api/v1/shops/{shop_id}/masters/units",
        json={"name": "Piece", "abbreviation": "pc"},
    )
    assert response.status_code == 201, response.text
    unit_id = response.json()["id"]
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


def test_partial_receives_update_stock_and_po_then_reverse_immutably(client):
    context = _create_shop_vendor_item(client)
    po = _create_po(client, context)
    po_line_id = po["lines"][0]["id"]
    shop_id = context["shop_id"]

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
        assert balance.on_hand == Decimal("7.0000")
        assert po_row.status == PurchaseOrderStatus.PARTIALLY_RECEIVED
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

    db = client.app.state.test_sessions()
    try:
        balance = db.scalar(
            select(InventoryBalance).where(
                InventoryBalance.shop_id == shop_id,
                InventoryBalance.item_id == context["item_id"],
            )
        )
        balance.on_hand = Decimal("6")
        db.commit()
    finally:
        db.close()
    blocked_cancel = client.post(
        f"/api/v1/shops/{shop_id}/purchase-receives/{receive_id}/cancel"
    )
    assert blocked_cancel.status_code == 409

    db = client.app.state.test_sessions()
    try:
        balance = db.scalar(
            select(InventoryBalance).where(
                InventoryBalance.shop_id == shop_id,
                InventoryBalance.item_id == context["item_id"],
            )
        )
        balance.on_hand = Decimal("7")
        db.commit()
    finally:
        db.close()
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
                InventoryMovement.source_id == receive_id,
            )
        ).all()
        assert balance.on_hand == Decimal("0.0000")
        assert [movement.quantity_delta for movement in movements] == [
            Decimal("7.0000"),
            Decimal("-7.0000"),
        ]
    finally:
        db.close()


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
    unit_response = client.post(
        f"/api/v1/shops/{shop_id}/masters/units",
        json={"name": "Box", "abbreviation": "bx"},
    )
    assert unit_response.status_code == 201
    item = {
        "name": "Rice duplicate",
        "unit_id": unit_response.json()["id"],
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
