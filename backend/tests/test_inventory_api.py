from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from fastapi import HTTPException

from app.api.routes import add_stock_batch, create_customer, create_product, customer_history
from app.core.database import Base
from app.models import InvoiceStatus, ProductUnit, StockBatch
from app.schemas import (
    CheckoutLine,
    CheckoutPayment,
    CheckoutRequest,
    CustomerCreate,
    ProductCreate,
    ProductUnitCreate,
    StockBatchCreate,
)
from app.services.checkout import checkout


def test_product_names_are_unique_and_sale_units_convert_stock():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with test_session() as session:
        customer = create_customer(
            CustomerCreate(name="  Samira Patel  ", phone="  1234567890  "),
            session,
        )
        customer_id = customer.id
        assert customer.name == "Samira Patel"
        assert customer.phone == "1234567890"
        session.commit()
        product = create_product(
            ProductCreate(
                name="Rice",
                base_unit="kg",
                base_selling_price="80.00",
                units=[
                    ProductUnitCreate(
                        name="g",
                        conversion_factor_to_base="0.001",
                        selling_price="0.10",
                    )
                ],
            ),
            session,
        )
        product_id = product.id
        assert not hasattr(product, "default_discount_percent")
        gram_unit = next(unit for unit in product.units if unit.name == "g")
        gram_unit_id = gram_unit.id
        session.commit()

        try:
            create_product(
                ProductCreate(name=" RICE ", base_unit="kg", base_selling_price="90"),
                session,
            )
        except HTTPException as error:
            assert error.status_code == 409
        else:
            raise AssertionError("case-insensitive duplicate product name was accepted")

        session.commit()
        batch = add_stock_batch(
            product_id,
            StockBatchCreate(
                quantity="1",
                purchase_price="50",
                mrp="80",
                per_unit_discount_percent="25",
            ),
            session,
        )
        assert not hasattr(batch, "selling_price")
        assert batch.per_unit_discount_percent == 25
        base_unit = session.scalar(
            select(ProductUnit).where(
                ProductUnit.product_id == product_id,
                ProductUnit.is_base.is_(True),
            )
        )
        assert base_unit.selling_price == 60
        session.commit()

        held = checkout(
            session,
            CheckoutRequest(
                customer_id=customer_id,
                status=InvoiceStatus.ON_HOLD,
                items=[
                    CheckoutLine(
                        product_id=product_id,
                        unit_id=gram_unit_id,
                        quantity="1000",
                    )
                ],
            ),
        )
        assert held.total == 100
        assert held.items[0].unit_name == "g"
        assert held.customer_id == customer_id
        held_id = held.id
        session.commit()

        completed = checkout(
            session,
            CheckoutRequest(
                invoice_id=held_id,
                customer_id=customer_id,
                status=InvoiceStatus.COMPLETED,
                items=[
                    CheckoutLine(
                        product_id=product_id,
                        unit_id=gram_unit_id,
                        quantity="1000",
                        discount_percent="10",
                    )
                ],
                payments=[CheckoutPayment(method="CASH", amount="90.00")],
            ),
        )
        assert completed.total == 90
        history = customer_history(customer_id, session)
        assert [invoice.id for invoice in history] == [completed.id]
        assert history[0].customer_id == customer_id
        session.commit()

        remaining = session.scalar(select(StockBatch.quantity_available))
        assert remaining == 0
    Base.metadata.drop_all(engine)
    engine.dispose()
