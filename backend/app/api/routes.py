import io
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import barcode as barcode_library
from barcode.writer import SVGWriter
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.database import get_db
from app.models import (
    Customer,
    InventoryAdjustment,
    Invoice,
    InvoiceStatus,
    Product,
    ProductUnit,
    StockBatch,
    Supplier,
)
from app.schemas import (
    CheckoutRequest,
    CustomerCreate,
    CustomerRead,
    InvoiceRead,
    ProductCreate,
    ProductRead,
    ProductUpdate,
    StockAdjustment,
    StockBatchCreate,
    StockBatchRead,
    SupplierCreate,
    SupplierRead,
)
from app.services.checkout import checkout as checkout_service

router = APIRouter(prefix="/api/v1")


def _product_read(db: Session, product: Product) -> ProductRead:
    quantity_available = db.scalar(
        select(func.coalesce(func.sum(StockBatch.quantity_available), 0)).where(
            StockBatch.product_id == product.id
        )
    )
    return ProductRead(
        id=product.id,
        name=product.name,
        barcode=product.barcode,
        unit_type=product.unit_type,
        units=product.units,
        is_loose_item=product.is_loose_item,
        is_perishable=product.is_perishable,
        needs_review=product.needs_review,
        is_active=product.is_active,
        gst_percent=product.gst_percent,
        low_stock_threshold=product.low_stock_threshold,
        quantity_available=Decimal(quantity_available or 0),
    )


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/products", response_model=list[ProductRead])
def list_products(
    q: str | None = Query(default=None, max_length=100),
    include_inactive: bool = False,
    db: Session = Depends(get_db),
) -> list[ProductRead]:
    query = select(Product).options(selectinload(Product.units)).order_by(Product.name)
    if not include_inactive:
        query = query.where(Product.is_active.is_(True))
    if q:
        term = f"%{q.strip()}%"
        query = query.where(or_(Product.name.ilike(term), Product.barcode.ilike(term)))
    return [_product_read(db, product) for product in db.scalars(query)]


@router.post("/products", response_model=ProductRead, status_code=status.HTTP_201_CREATED)
def create_product(payload: ProductCreate, db: Session = Depends(get_db)) -> ProductRead:
    try:
        with db.begin():
            if db.scalar(
                select(Product.id).where(
                    Product.is_active.is_(True),
                    func.lower(Product.name) == payload.name.lower(),
                )
            ):
                raise HTTPException(status_code=409, detail="An active product with this name already exists")
            if payload.barcode and db.scalar(
                select(Product.id).where(Product.barcode == payload.barcode)
            ):
                raise HTTPException(status_code=409, detail="Barcode is already assigned")
            product = Product(
                name=payload.name,
                barcode=payload.barcode,
                unit_type=payload.base_unit,
                is_loose_item=payload.is_loose_item,
                is_perishable=payload.is_perishable,
                needs_review=payload.needs_review,
                gst_percent=payload.gst_percent,
                low_stock_threshold=payload.low_stock_threshold,
            )
            db.add(product)
            db.flush()
            db.add(
                ProductUnit(
                    product_id=product.id,
                    name=payload.base_unit,
                    conversion_factor_to_base=Decimal("1"),
                    selling_price=payload.base_selling_price,
                    default_discount_percent=Decimal("0"),
                    is_base=True,
                )
            )
            db.add_all(
                ProductUnit(
                    product_id=product.id,
                    name=unit.name,
                    conversion_factor_to_base=unit.conversion_factor_to_base,
                    selling_price=unit.selling_price,
                    default_discount_percent=Decimal("0"),
                )
                for unit in payload.units
            )
    except IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="A product with this name or barcode already exists",
        ) from exc
    db.refresh(product)
    return _product_read(db, product)


@router.patch("/products/{product_id}", response_model=ProductRead)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    db: Session = Depends(get_db),
) -> ProductRead:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    changes = payload.model_dump(exclude_unset=True)
    for key, value in changes.items():
        if value is None and key != "barcode":
            raise HTTPException(status_code=422, detail=f"{key} cannot be null")
    if "name" in changes and db.scalar(
        select(Product.id).where(
            Product.is_active.is_(True),
            func.lower(Product.name) == changes["name"].lower(),
            Product.id != product_id,
        )
    ):
        raise HTTPException(status_code=409, detail="An active product with this name already exists")
    if changes.get("barcode") and db.scalar(
        select(Product.id).where(Product.barcode == changes["barcode"], Product.id != product_id)
    ):
        raise HTTPException(status_code=409, detail="Barcode is already assigned")
    for key, value in changes.items():
        setattr(product, key, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="An active product with this name or barcode already exists",
        ) from exc
    return _product_read(db, product)


@router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_product(product_id: int, db: Session = Depends(get_db)) -> Response:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    product.is_active = False
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/products/{product_id}/barcode")
def generate_barcode(product_id: int, db: Session = Depends(get_db)) -> dict[str, str]:
    product = db.get(Product, product_id)
    if product is None or not product.is_active:
        raise HTTPException(status_code=404, detail="Active product not found")
    if product.barcode:
        raise HTTPException(status_code=409, detail="Product already has a barcode")
    code = f"R{uuid4().hex[:12].upper()}"
    product.barcode = code
    db.commit()
    output = io.BytesIO()
    barcode_library.get("code128", code, writer=SVGWriter()).write(output)
    return {"barcode": code, "svg": output.getvalue().decode("utf-8")}


@router.post(
    "/products/{product_id}/batches",
    response_model=StockBatchRead,
    status_code=status.HTTP_201_CREATED,
)
def add_stock_batch(
    product_id: int,
    payload: StockBatchCreate,
    db: Session = Depends(get_db),
) -> StockBatchRead:
    product = db.get(Product, product_id)
    if product is None or not product.is_active:
        raise HTTPException(status_code=404, detail="Active product not found")
    if product.is_perishable and payload.expiry_date is None:
        raise HTTPException(status_code=422, detail="Expiry date is required for perishable products")
    if payload.supplier_id is not None and db.get(Supplier, payload.supplier_id) is None:
        raise HTTPException(status_code=404, detail="Supplier not found")
    base_unit = db.scalar(
        select(ProductUnit)
        .where(ProductUnit.product_id == product_id, ProductUnit.is_base.is_(True))
        .with_for_update()
    )
    if base_unit is None:
        raise HTTPException(status_code=409, detail="Product has no base sale unit")
    base_unit.selling_price = payload.mrp * (
        Decimal("1") - payload.per_unit_discount_percent / Decimal("100")
    )
    batch = StockBatch(
        product_id=product_id,
        supplier_id=payload.supplier_id,
        batch_number=payload.batch_number,
        expiry_date=payload.expiry_date,
        purchase_price=payload.purchase_price,
        mrp=payload.mrp,
        per_unit_discount_percent=payload.per_unit_discount_percent,
        quantity_available=payload.quantity,
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)
    supplier = db.get(Supplier, batch.supplier_id) if batch.supplier_id else None
    return StockBatchRead(
        id=batch.id,
        product_id=batch.product_id,
        supplier_id=batch.supplier_id,
        batch_number=batch.batch_number,
        expiry_date=batch.expiry_date,
        purchase_price=batch.purchase_price,
        mrp=batch.mrp,
        per_unit_discount_percent=batch.per_unit_discount_percent,
        quantity_available=batch.quantity_available,
        supplier_name=supplier.name if supplier else None,
    )


@router.get("/products/{product_id}/batches", response_model=list[StockBatchRead])
def list_product_batches(product_id: int, db: Session = Depends(get_db)) -> list[StockBatchRead]:
    if db.get(Product, product_id) is None:
        raise HTTPException(status_code=404, detail="Product not found")
    rows = db.execute(
        select(StockBatch, Supplier.name)
        .outerjoin(Supplier, StockBatch.supplier_id == Supplier.id)
        .where(StockBatch.product_id == product_id)
        .order_by(StockBatch.id.desc())
    )
    return [
        StockBatchRead(
            id=batch.id,
            product_id=batch.product_id,
            supplier_id=batch.supplier_id,
            batch_number=batch.batch_number,
            expiry_date=batch.expiry_date,
            purchase_price=batch.purchase_price,
            mrp=batch.mrp,
            per_unit_discount_percent=batch.per_unit_discount_percent,
            quantity_available=batch.quantity_available,
            supplier_name=supplier_name,
        )
        for batch, supplier_name in rows
    ]


@router.post("/stock/adjustments", status_code=status.HTTP_201_CREATED)
def adjust_stock(payload: StockAdjustment, db: Session = Depends(get_db)) -> dict[str, object]:
    with db.begin():
        batch = db.scalar(
            select(StockBatch).where(StockBatch.id == payload.batch_id).with_for_update()
        )
        if batch is None:
            raise HTTPException(status_code=404, detail="Stock batch not found")
        next_quantity = batch.quantity_available + payload.quantity_delta
        product = db.get(Product, batch.product_id)
        if next_quantity < 0 and not (product and product.needs_review):
            raise HTTPException(status_code=409, detail="Adjustment would make stock negative")
        batch.quantity_available = next_quantity
        db.add(
            InventoryAdjustment(
                batch_id=batch.id,
                quantity_delta=payload.quantity_delta,
                reason=payload.reason,
            )
        )
    return {"batch_id": batch.id, "quantity_available": batch.quantity_available}


@router.get("/suppliers", response_model=list[SupplierRead])
def list_suppliers(db: Session = Depends(get_db)) -> list[SupplierRead]:
    return list(db.scalars(select(Supplier).order_by(Supplier.name)))


@router.get("/customers", response_model=list[CustomerRead])
def list_customers(
    q: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
) -> list[CustomerRead]:
    query = select(Customer).order_by(Customer.name)
    if q:
        term = f"%{q.strip()}%"
        query = query.where(or_(Customer.name.ilike(term), Customer.phone.ilike(term)))
    return list(db.scalars(query))


@router.post("/customers", response_model=CustomerRead, status_code=status.HTTP_201_CREATED)
def create_customer(payload: CustomerCreate, db: Session = Depends(get_db)) -> CustomerRead:
    customer = Customer(name=payload.name, phone=payload.phone)
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return customer


@router.get("/customers/{customer_id}/history", response_model=list[InvoiceRead])
def customer_history(customer_id: int, db: Session = Depends(get_db)) -> list[InvoiceRead]:
    if db.get(Customer, customer_id) is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    return list(
        db.scalars(
            select(Invoice)
            .where(
                Invoice.customer_id == customer_id,
                Invoice.status == InvoiceStatus.COMPLETED,
            )
            .options(selectinload(Invoice.items), selectinload(Invoice.payments))
            .order_by(Invoice.completed_at.desc(), Invoice.id.desc())
        )
    )


@router.post("/suppliers", response_model=SupplierRead, status_code=status.HTTP_201_CREATED)
def create_supplier(payload: SupplierCreate, db: Session = Depends(get_db)) -> SupplierRead:
    supplier = Supplier(name=payload.name.strip(), phone=payload.phone)
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return supplier


@router.get("/alerts/low-stock")
def low_stock_alerts(db: Session = Depends(get_db)) -> list[dict[str, object]]:
    products = db.scalars(select(Product).where(Product.is_active.is_(True)))
    alerts = []
    for product in products:
        total = db.scalar(
            select(func.coalesce(func.sum(StockBatch.quantity_available), 0)).where(
                StockBatch.product_id == product.id
            )
        )
        if Decimal(total or 0) <= product.low_stock_threshold:
            alerts.append(
                {
                    "product_id": product.id,
                    "product_name": product.name,
                    "quantity_available": total,
                    "unit_type": product.unit_type,
                    "threshold": product.low_stock_threshold,
                }
            )
    return alerts


@router.get("/alerts/expiring")
def expiry_alerts(
    days: int = Query(default=settings.expiry_alert_days, ge=1, le=365),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    today = date.today()
    rows = db.execute(
        select(StockBatch, Product.name, Product.unit_type, Supplier.name, Supplier.phone)
        .join(Product, Product.id == StockBatch.product_id)
        .outerjoin(Supplier, Supplier.id == StockBatch.supplier_id)
        .where(
            Product.is_active.is_(True),
            StockBatch.expiry_date.is_not(None),
            StockBatch.expiry_date >= today,
            StockBatch.expiry_date <= today + timedelta(days=days),
            StockBatch.quantity_available > 0,
        )
        .order_by(StockBatch.expiry_date)
    )
    return [
        {
            "batch_id": batch.id,
            "product_id": batch.product_id,
            "product_name": product_name,
            "unit_type": unit_type,
            "batch_number": batch.batch_number,
            "expiry_date": batch.expiry_date,
            "quantity_available": batch.quantity_available,
            "supplier_id": batch.supplier_id,
            "supplier_name": supplier_name,
            "supplier_phone": supplier_phone,
        }
        for batch, product_name, unit_type, supplier_name, supplier_phone in rows
    ]


@router.post("/pos/checkout", response_model=InvoiceRead)
def checkout(payload: CheckoutRequest, db: Session = Depends(get_db)) -> InvoiceRead:
    return checkout_service(db, payload)


@router.get("/pos/held", response_model=list[InvoiceRead])
def held_bills(db: Session = Depends(get_db)) -> list[InvoiceRead]:
    return list(
        db.scalars(
            select(Invoice)
            .where(Invoice.status == InvoiceStatus.ON_HOLD)
            .options(selectinload(Invoice.items), selectinload(Invoice.payments))
            .order_by(Invoice.created_at)
        )
    )
