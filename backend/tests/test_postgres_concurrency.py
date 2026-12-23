from __future__ import annotations

import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.models import (
    Account,
    Address,
    AddressOwner,
    InventoryBalance,
    Item,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseOrderStatus,
    PurchaseReceive,
    Unit,
    Vendor,
)
from app.schemas import PurchaseOrderInput, PurchaseReceiveInput, PurchaseReceiveLineInput
from app.services.inventory import create_purchase_receive, post_purchase_receive
from app.services.masters import create_shop_with_accounts
from app.services.purchasing import create_purchase_order, send_purchase_order
from app.services.common import DomainError
from app.models import DiscountScope, TaxLevel

DATABASE_URL = os.getenv("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL.startswith(("postgresql://", "postgresql+psycopg://")),
    reason="Set TEST_DATABASE_URL to a disposable PostgreSQL database for lock-contention tests",
)


def test_concurrent_receives_cannot_over_receive_one_po():
    schema = f"test_inventory_{uuid.uuid4().hex}"
    admin_engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    with admin_engine.begin() as connection:
        connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        connect_args={"options": f"-csearch_path={schema},public"},
    )
    try:
        Base.metadata.create_all(engine)
        sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        with sessions.begin() as session:
            shop = create_shop_with_accounts(session, {"shop_name": "Concurrency Shop"})
            vendor = Vendor(shop_id=shop.id, name="Concurrent Vendor")
            unit = session.scalar(
                select(Unit).where(
                    Unit.shop_id == shop.id,
                    Unit.abbreviation == "pc",
                    Unit.is_predefined.is_(True),
                )
            )
            session.add(vendor)
            session.flush()
            address = Address(
                shop_id=shop.id,
                label="Receiving",
                owner_type=AddressOwner.SHOP,
                owner_id=shop.id,
                line1="1 Test Road",
                city="Test City",
                state="Test State",
                postal_code="000001",
                is_default=True,
            )
            session.add(address)
            session.flush()
            purchase_account = session.scalar(
                select(Account).where(
                    Account.shop_id == shop.id,
                    Account.system_key == "PURCHASES",
                )
            )
            item = Item(
                shop_id=shop.id,
                name="Concurrent Item",
                type="GOODS",
                unit_id=unit.id,
                purchase_unit_id=unit.id,
                purchase_conversion_factor=Decimal("1"),
                purchase_info_enabled=True,
                cost_price=Decimal("1.00"),
                purchase_account_id=purchase_account.id,
            )
            session.add(item)
            session.flush()
            po = create_purchase_order(
                session,
                shop.id,
                PurchaseOrderInput(
                    vendor_id=vendor.id,
                    delivery_address_id=address.id,
                    order_date="2026-12-01",
                    tax_level=TaxLevel.TRANSACTION,
                    discount_scope=DiscountScope.NONE,
                    lines=[
                        {
                            "item_id": item.id,
                            "account_id": purchase_account.id,
                            "quantity": "10",
                            "rate": "1",
                        }
                    ],
                ),
            )
            send_purchase_order(session, shop.id, po.id)
            po_line = session.scalar(
                select(PurchaseOrderItem).where(
                    PurchaseOrderItem.shop_id == shop.id,
                    PurchaseOrderItem.purchase_order_id == po.id,
                )
            )
            receive_ids = []
            for received_date in ("2026-12-02", "2026-12-03"):
                receive = create_purchase_receive(
                    session,
                    shop.id,
                    PurchaseReceiveInput(
                        purchase_order_id=po.id,
                        received_date=received_date,
                        lines=[
                            PurchaseReceiveLineInput(
                                purchase_order_item_id=po_line.id,
                                quantity_to_receive=Decimal("6"),
                            )
                        ],
                    ),
                )
                receive_ids.append(receive.id)
            shop_id, item_id, po_id = shop.id, item.id, po.id

        barrier = threading.Barrier(2)

        def post_receive(receive_id: int) -> bool:
            with sessions() as session:
                barrier.wait(timeout=10)
                try:
                    with session.begin():
                        post_purchase_receive(session, shop_id, receive_id)
                    return True
                except DomainError:
                    session.rollback()
                    return False

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(post_receive, receive_ids))
        assert sum(results) == 1

        with sessions() as session:
            po = session.scalar(
                select(PurchaseOrder).where(
                    PurchaseOrder.shop_id == shop_id, PurchaseOrder.id == po_id
                )
            )
            line = session.scalar(
                select(PurchaseOrderItem).where(
                    PurchaseOrderItem.shop_id == shop_id,
                    PurchaseOrderItem.purchase_order_id == po_id,
                )
            )
            balance = session.scalar(
                select(InventoryBalance).where(
                    InventoryBalance.shop_id == shop_id,
                    InventoryBalance.item_id == item_id,
                )
            )
            assert po.status == PurchaseOrderStatus.PARTIALLY_RECEIVED
            assert line.received_qty == Decimal("6.0000")
            assert balance is None
    finally:
        engine.dispose()
        with admin_engine.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        admin_engine.dispose()
