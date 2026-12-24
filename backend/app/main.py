from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.api import attachments, audit, inventory, items, masters, payables, pos, purchasing
from app.core.config import settings
from app.services.common import DomainError

app = FastAPI(
    title="Multi-shop Inventory and Accounts Payable API",
    version="1.0.0",
    description="Shop-scoped purchasing, inventory receiving, vendor bills, payments, and credits.",
)

for router in (
    masters.router,
    items.router,
    purchasing.router,
    payables.router,
    pos.router,
    inventory.router,
    attachments.router,
    audit.router,
):
    app.include_router(router, prefix=settings.api_prefix)


@app.exception_handler(DomainError)
async def domain_error_handler(_request: Request, error: DomainError) -> JSONResponse:
    return JSONResponse(status_code=error.status_code, content={"detail": str(error)})


@app.exception_handler(IntegrityError)
async def integrity_error_handler(_request: Request, _error: IntegrityError) -> JSONResponse:
    return JSONResponse(
        status_code=409,
        content={"detail": "The operation conflicts with an existing or referenced record"},
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
