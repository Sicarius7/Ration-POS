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
        assert connection.execute(text("SELECT system_key FROM accounts")).scalars().all() == ["GST_INPUT"]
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