from decimal import Decimal

from sqlalchemy import func, select

from app.models import (
    Account,
    InventoryBalance,
    Item,
    JournalEntry,
    JournalLine,
    POSReturn,
    POSReturnItem,
    POSSale,
)


def _pos_context(client):
    shop = client.post("/api/v1/shops", json={"shop_name": "POS Shop"})
    assert shop.status_code == 201, shop.text
    shop_id = shop.json()["id"]
    accounts = client.get(f"/api/v1/shops/{shop_id}/masters/accounts").json()
    sales_account_id = next(row["id"] for row in accounts if row["system_key"] == "SALES")
    units = client.get(f"/api/v1/shops/{shop_id}/masters/units").json()
    piece = next(unit for unit in units if unit["abbreviation"] == "pc")
    item = client.post(
        f"/api/v1/shops/{shop_id}/items",
        json={
            "name": "Tea",
            "unit_id": piece["id"],
            "sku": "TEA-001",
            "identifiers": ["8901002003004"],
            "gst_rate_percent": "5",
            "sales_info_enabled": True,
            "selling_price": "10.00",
            "sales_account_id": sales_account_id,
        },
    )
    assert item.status_code == 201, item.text
    item_id = item.json()["id"]
    opening = client.post(
        f"/api/v1/shops/{shop_id}/inventory/opening-balances",
        json={"lines": [{"item_id": item_id, "quantity": "10", "unit_cost": "4"}]},
    )
    assert opening.status_code == 201, opening.text
    return {"shop_id": shop_id, "item_id": item_id}


def _create_sale(client, context, quantity=3):
    response = client.post(
        f"/api/v1/shops/{context['shop_id']}/pos/sales",
        json={
            "sale_date": "2026-12-23",
            "lines": [{"item_id": context["item_id"], "quantity": str(quantity)}],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_pos_search_and_saved_orders_keep_customer_details_optional(client):
    context = _pos_context(client)
    base = f"/api/v1/shops/{context['shop_id']}/pos"

    by_barcode = client.get(f"{base}/items?q=8901002003004")
    assert by_barcode.status_code == 200
    assert by_barcode.json()[0]["item_id"] == context["item_id"]
    assert by_barcode.json()[0]["available"] == "10.00"
    assert client.get(f"{base}/items?q=Tea").json()[0]["name"] == "Tea"

    saved = client.post(
        f"{base}/sales",
        json={
            "sale_date": "2026-12-23",
            "customer_name": "  ",
            "customer_phone": None,
            "lines": [{"item_id": context["item_id"], "quantity": "2"}],
        },
    )
    assert saved.status_code == 201, saved.text
    assert saved.json()["status"] == "DRAFT"
    assert saved.json()["customer_name"] is None
    assert saved.json()["customer_phone"] is None
    db = client.app.state.test_sessions()
    try:
        db.get(Item, context["item_id"]).selling_price = Decimal("12.00")
        db.commit()
    finally:
        db.close()

    resumed = client.put(
        f"{base}/sales/{saved.json()['id']}",
        json={
            "sale_date": "2026-12-23",
            "customer_name": "A Customer",
            "customer_phone": " 98765 ",
            "lines": [{"item_id": context["item_id"], "quantity": "1"}],
        },
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["customer_phone"] == "98765"
    assert resumed.json()["lines"][0]["quantity"] == "1.00"
    assert resumed.json()["total"] == "10.50"


def test_pos_mixed_payment_and_repeat_partial_returns_update_stock_and_ledger(client):
    context = _pos_context(client)
    shop_id = context["shop_id"]
    sale = _create_sale(client, context)
    sale_url = f"/api/v1/shops/{shop_id}/pos/sales/{sale['id']}"

    completed = client.post(
        f"{sale_url}/complete",
        json={
            "payments": [
                {"method": "CASH", "amount": "10.00"},
                {"method": "ONLINE", "amount": "5.00"},
            ]
        },
    )
    assert completed.status_code == 200, completed.text
    result = completed.json()
    assert result["status"] == "COMPLETED"
    assert result["total"] == "31.50"
    assert result["balance_due"] == "16.50"
    assert [payment["method"] for payment in result["payments"]] == ["CASH", "ONLINE"]

    line_id = result["lines"][0]["id"]
    first_return = client.post(
        f"{sale_url}/returns",
        json={
            "return_date": "2026-12-23",
            "lines": [{
                "sale_item_id": line_id,
                "quantity": "1",
                "reason": "Damaged",
                "restock": False,
            }],
        },
    )
    assert first_return.status_code == 201, first_return.text
    assert first_return.json()["balance_adjusted"] == "10.50"
    assert first_return.json()["refund_amount"] == "0.00"

    second_return = client.post(
        f"{sale_url}/returns",
        json={
            "return_date": "2026-12-23",
            "lines": [{
                "sale_item_id": line_id,
                "quantity": "2",
                "reason": "Customer changed mind",
                "restock": True,
            }],
        },
    )
    assert second_return.status_code == 201, second_return.text
    assert second_return.json()["balance_adjusted"] == "6.00"
    assert second_return.json()["refund_amount"] == "15.00"

    db = client.app.state.test_sessions()
    try:
        balance = db.scalar(
            select(InventoryBalance).where(
                InventoryBalance.shop_id == shop_id,
                InventoryBalance.item_id == context["item_id"],
            )
        )
        assert balance.on_hand == Decimal("9.0000")
        assert balance.stock_value == Decimal("36.00")
        saved_sale = db.get(POSSale, sale["id"])
        assert saved_sale.balance_due == Decimal("0.00")
        assert db.scalar(
            select(func.count(POSReturn.id)).where(POSReturn.shop_id == shop_id)
        ) == 2
        entries = db.scalars(select(JournalEntry).where(JournalEntry.shop_id == shop_id)).all()
        for entry in entries:
            lines = db.scalars(
                select(JournalLine).where(
                    JournalLine.shop_id == shop_id,
                    JournalLine.journal_entry_id == entry.id,
                )
            ).all()
            assert sum((line.debit for line in lines), Decimal(0)) == sum(
                (line.credit for line in lines), Decimal(0)
            )
        cash = db.scalar(
            select(Account).where(Account.shop_id == shop_id, Account.system_key == "CASH")
        )
        cash_refund = db.scalar(
            select(func.sum(JournalLine.credit))
            .join(
                JournalEntry,
                (JournalEntry.shop_id == JournalLine.shop_id)
                & (JournalEntry.id == JournalLine.journal_entry_id),
            )
            .where(
                JournalLine.shop_id == shop_id,
                JournalLine.account_id == cash.id,
                JournalEntry.source_type == "POS_RETURN",
            )
        )
        assert cash_refund == Decimal("15.00")
    finally:
        db.close()


def test_pos_rejects_overpayment_and_over_return(client):
    context = _pos_context(client)
    shop_id = context["shop_id"]
    sale = _create_sale(client, context, quantity=1)
    sale_url = f"/api/v1/shops/{shop_id}/pos/sales/{sale['id']}"
    overpayment = client.post(
        f"{sale_url}/complete",
        json={"payments": [{"method": "CASH", "amount": "11"}]},
    )
    assert overpayment.status_code == 422

    completed = client.post(
        f"{sale_url}/complete",
        json={"payments": [{"method": "CASH", "amount": "10.50"}]},
    )
    assert completed.status_code == 200, completed.text
    line_id = completed.json()["lines"][0]["id"]
    too_many = client.post(
        f"{sale_url}/returns",
        json={
            "return_date": "2026-12-23",
            "lines": [{
                "sale_item_id": line_id,
                "quantity": "2",
                "reason": "Wrong item",
                "restock": True,
            }],
        },
    )
    assert too_many.status_code == 409


def test_repeating_pos_checkout_returns_completed_sale_without_posting_twice(client):
    context = _pos_context(client)
    shop_id = context["shop_id"]
    sale = _create_sale(client, context, quantity=1)
    sale_url = f"/api/v1/shops/{shop_id}/pos/sales/{sale['id']}"
    payload = {"payments": [{"method": "CASH", "amount": "5.00"}]}

    completed = client.post(f"{sale_url}/complete", json=payload)
    assert completed.status_code == 200, completed.text

    replay = client.post(f"{sale_url}/complete", json=payload)
    assert replay.status_code == 200, replay.text
    assert replay.json()["id"] == completed.json()["id"]
    assert replay.json()["status"] == "COMPLETED"

    fetched = client.get(sale_url)
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["status"] == "COMPLETED"

    db = client.app.state.test_sessions()
    try:
        sale_journals = db.scalars(
            select(JournalEntry).where(
                JournalEntry.shop_id == shop_id,
                JournalEntry.source_type == "POS_SALE",
                JournalEntry.source_id == sale["id"],
            )
        ).all()
        assert len(sale_journals) == 1
        assert len(fetched.json()["payments"]) == 1
    finally:
        db.close()


def test_pos_accepts_return_without_receipt_at_current_price(client):
    context = _pos_context(client)
    shop_id = context["shop_id"]
    returned = client.post(
        f"/api/v1/shops/{shop_id}/pos/returns",
        json={
            "return_date": "2026-12-23",
            "lines": [{
                "item_id": context["item_id"],
                "quantity": "2",
                "reason": "Expired",
                "restock": False,
            }],
        },
    )
    assert returned.status_code == 201, returned.text
    result = returned.json()
    assert result["sale_id"] is None
    assert result["total"] == "21.00"
    assert result["refund_amount"] == "21.00"
    assert result["balance_adjusted"] == "0.00"
    assert result["lines"][0]["sale_item_id"] is None
    assert result["lines"][0]["rate"] == "10.00"

    history = client.get(f"/api/v1/shops/{shop_id}/pos/returns")
    assert history.status_code == 200
    assert len(history.json()) == 1
    assert history.json()[0]["return_number"] == result["return_number"]

    db = client.app.state.test_sessions()
    try:
        balance = db.scalar(
            select(InventoryBalance).where(
                InventoryBalance.shop_id == shop_id,
                InventoryBalance.item_id == context["item_id"],
            )
        )
        line = db.scalar(
            select(POSReturnItem).where(
                POSReturnItem.shop_id == shop_id,
                POSReturnItem.return_id == result["id"],
            )
        )
        assert balance.on_hand == Decimal("10.0000")
        assert balance.stock_value == Decimal("40.00")
        assert line.sale_item_id is None
        assert line.reason == "Expired"
    finally:
        db.close()
