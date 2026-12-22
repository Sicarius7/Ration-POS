from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.core.config import settings


@pytest.fixture
def legacy_database(tmp_path, monkeypatch):
    backend = Path(__file__).resolve().parents[1]
    url = f"sqlite+pysqlite:///{(tmp_path / 'legacy.db').as_posix()}"
    monkeypatch.setattr(settings, "database_url", url)
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    command.upgrade(config, "f4820a6bc915")
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO shop_details (id, shop_name) VALUES (1, 'Shop')"))
        connection.execute(text(
            "INSERT INTO accounts (id, shop_id, code, name, account_type, is_system, system_key) "
            "VALUES (1, 1, '2100', 'Legacy tax', 'LIABILITY', 1, 'TDS_PAYABLE'), "
            "(2, 1, '1310', 'Legacy tax asset', 'ASSET', 1, 'TCS_RECEIVABLE'), "
            "(3, 1, '1300', 'Input GST', 'ASSET', 1, 'GST_INPUT')"
        ))
        connection.execute(text(
            "INSERT INTO tax_codes (id, shop_id, code, name, tax_type, rate_percent) "
            "VALUES (1, 1, 'GST18', 'GST', 'GST', 18), "
            "(2, 1, 'OLD', 'Legacy tax', 'TDS', 2)"
        ))
    yield config, engine
    engine.dispose()


def test_tax_migration_removes_obsolete_schema_and_preserves_gst(legacy_database):
    config, engine = legacy_database
    command.upgrade(config, "head")
    inspector = inspect(engine)
    for table in ("purchase_orders", "purchase_order_items", "bills", "bill_items", "vendor_credits", "vendor_credit_items"):
        names = {column["name"] for column in inspector.get_columns(table)}
        assert not any(name.startswith(("tds_", "tcs_")) for name in names)
    with engine.connect() as connection:
        assert set(connection.execute(text("SELECT system_key FROM accounts")).scalars()) == {"GST_INPUT", "VENDOR_ADVANCES"}
        assert connection.execute(text("SELECT tax_type FROM tax_codes")).scalars().all() == ["GST"]
        with pytest.raises(IntegrityError):
            connection.execute(text(
                "INSERT INTO tax_codes (shop_id, code, name, tax_type, rate_percent) "
                "VALUES (1, 'gst18', 'Duplicate', 'GST', 18)"
            ))


def test_tax_migration_rejects_referenced_legacy_accounts(legacy_database):
    config, engine = legacy_database
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO journal_entries (id, shop_id, source_type, source_id, kind, entry_date) "
            "VALUES (1, 1, 'BILL', 1, 'ORIGINAL', '2026-12-01')"
        ))
        connection.execute(text(
            "INSERT INTO journal_lines (id, shop_id, journal_entry_id, account_id, debit, credit) "
            "VALUES (1, 1, 1, 1, 1, 0)"
        ))
    with pytest.raises(RuntimeError, match="other records reference"):
        command.upgrade(config, "head")
    assert "tds_amount" in {column["name"] for column in inspect(engine).get_columns("bills")}


def test_vendor_credit_migration_preserves_fixed_discounts(legacy_database):
    config, engine = legacy_database
    command.upgrade(config, "c51a827df430")
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO vendor_credits "
            "(id, shop_id, vendor_id, delivery_address_id, credit_note_number, credit_date, "
            "tax_level, custom_fields, sub_total, discount_amount, adjustment, tax_amount, total, credits_remaining) "
            "VALUES (1, 1, 1, 1, 'VC-1', '2026-12-03', 'TRANSACTION', '{}', 100, 5.13, 0, 0, 94.87, 0)"
        ))
    command.upgrade(config, "head")
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT discount_scope, discount_amount, order_discount_percent, transaction_gst_percent "
            "FROM vendor_credits WHERE id = 1"
        )).one()
        assert row[0] == "ORDER"
        assert float(row[1]) == 5.13
        assert row[2:] == (None, None)
    columns = {column["name"] for column in inspect(engine).get_columns("vendor_credit_items")}
    assert {"discount_percent", "gst_rate_percent"} <= columns


def test_advance_migration_avoids_existing_account_code(legacy_database):
    config, engine = legacy_database
    command.upgrade(config, "e83a7c591db2")
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO accounts (shop_id, code, name, account_type, is_system) "
            "VALUES (1, '1400', 'Existing asset', 'ASSET', 0)"
        ))
    command.upgrade(config, "head")
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT code, account_type FROM accounts WHERE shop_id = 1 AND system_key = 'VENDOR_ADVANCES'"
        )).one()
        assert row == ("VA-1", "ASSET")


def test_existing_advance_becomes_credit_without_losing_history(legacy_database):
    config, engine = legacy_database
    command.upgrade(config, "f2d8a13c7910")
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO vendor_credits "
            "(id, shop_id, vendor_id, delivery_address_id, credit_note_number, credit_date, tax_level, "
            "custom_fields, sub_total, discount_amount, adjustment, tax_amount, total, credits_remaining) "
            "VALUES (1, 1, 1, 1, 'ADV-1', '2026-12-01', 'ITEM', '{}', 0, 0, 0, 0, 0, 0)"
        ))
        connection.execute(text(
            "INSERT INTO vendor_advances (id, shop_id, vendor_id, advance_number, amount, remaining, "
            "payment_date, payment_mode, paid_through_account_id) "
            "VALUES (7, 1, 1, 'ADV-1', 100, 40, '2026-12-01', 'CASH', 3)"
        ))
        connection.execute(text(
            "INSERT INTO bill_advance_allocations (id, shop_id, bill_id, advance_id, vendor_id, amount) "
            "VALUES (9, 1, 1, 7, 1, 50)"
        ))
        connection.execute(text(
            "INSERT INTO vendor_advance_refunds (id, shop_id, advance_id, received_account_id, amount, refund_date) "
            "VALUES (11, 1, 7, 3, 10, '2026-12-02')"
        ))
        connection.execute(text(
            "INSERT INTO journal_entries (id, shop_id, source_type, source_id, kind, entry_date) "
            "VALUES (13, 1, 'VENDOR_ADVANCE', 7, 'ORIGINAL', '2026-12-01')"
        ))
    command.upgrade(config, "head")
    with engine.connect() as connection:
        credit = connection.execute(text(
            "SELECT c.credit_note_number, c.credit_type, c.total, c.credits_remaining, c.status "
            "FROM vendor_credits c JOIN vendor_advances a ON c.id = a.credit_id WHERE a.id = 7"
        )).one()
        assert credit == ("ADV-M7-1", "ADVANCE", 100, 40, "PARTIALLY_APPLIED")
        assert connection.scalar(text("SELECT advance_id FROM bill_advance_allocations WHERE id = 9")) == 7
        assert connection.scalar(text("SELECT advance_id FROM vendor_advance_refunds WHERE id = 11")) == 7
        assert connection.scalar(text("SELECT source_id FROM journal_entries WHERE id = 13")) == 7
    assert "remaining" not in {column["name"] for column in inspect(engine).get_columns("vendor_advances")}