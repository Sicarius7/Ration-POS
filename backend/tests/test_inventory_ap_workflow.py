from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select

from app.models import (
    Bill,
    BillStatus,
    InventoryBalance,
    InventoryMovement,
    JournalEntry,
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
