# Multi-shop Inventory, POS, and Accounts Payable

A local-first, multi-shop inventory, point-of-sale, and accounts-payable application with a React operations dashboard and a FastAPI backend. It uses React, TypeScript, FastAPI, SQLAlchemy 2, Alembic, and PostgreSQL. All monetary values default to INR and are represented as fixed-precision decimals.

The v1 scope does not include authentication, customer master records, exchanges/store credit, or legacy-data migration. Customer name and phone are optional sale snapshots. A database is treated as one trusted local operator with multiple isolated shops; do not expose this unauthenticated API to an untrusted network.

## Requirements and setup

- Python 3.11 or newer
- PostgreSQL 15 or newer

Create a database, configure `backend/.env`, install the backend dependencies, apply migrations, and run the API:

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Set DATABASE_URL in .env to your PostgreSQL connection string.
alembic upgrade head
uvicorn app.main:app --reload
```

The API is available at `http://localhost:8000`; OpenAPI docs are at `/docs`. `GET /health` is a liveness endpoint.

Configuration:

- `DATABASE_URL`: SQLAlchemy URL; default is the local PostgreSQL development URL.
- `STORAGE_ROOT`: local upload root; default is `backend/var/uploads`.
- `API_PREFIX`: API prefix; default is `/api/v1`.

The database was intentionally cleared before this v1 rewrite. Apply the fresh initial migration to an empty database. This release does not migrate or restore the old POS tables.

Run focused and full backend tests from `backend`:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Tests use SQLite with foreign-key enforcement for fast behavior checks. PostgreSQL-specific row-lock contention should also be exercised against PostgreSQL before production deployment.

## Frontend

The React/TypeScript workspace lives in `frontend`. It includes a responsive dashboard with stock value, quantity, and inventory snapshot overviews, a POS checkout for barcode/name search, saved orders, optional customer details, mixed cash/online payments, and sale returns, shop setup, GOODS catalog, Stock Management pages for balances, manual and bill-based stock additions, and stock adjustments, vendor/address directory, purchase orders, partial stock receipts, vendor bills, bill payments, and vendor credits. Documents and summary data are loaded from the API; the Vite development server proxies `/api` requests to `http://localhost:8000`.

Run the API first, then start the frontend in another terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open the Vite URL shown in the terminal (normally `http://localhost:5173`). To point the built frontend at a different API origin, set `VITE_API_BASE_URL`; by default it uses the same-origin `/api/v1` path.

## Data model

All business masters and documents are shop-scoped. The shop id is carried on shop-owned rows, with composite foreign keys on transactional relationships so a row cannot reference another shop's item, account, vendor, tax code, address, or document. Addresses are polymorphically owned by a shop or vendor; customer ownership is reserved but customer workflows are out of scope.

The ORM schema in `backend/app/models.py` includes:

- Foundation and masters: `shop_details`, `addresses`, `accounts`, `vendors`, `manufacturers`, `brands`, `categories`, `units`, `shipment_preferences`, `tax_codes`.
- Catalog and uploads: `items`, `item_identifiers`, `item_media`, `document_attachments`.
- Purchase and inventory: `document_sequences`, `purchase_orders`, `purchase_order_items`, `purchase_receives`, `purchase_receive_items`, `inventory_balances`, `inventory_movements`, `bill_inventory_receipts`, `bill_inventory_receipt_items`, `inventory_actions`, `inventory_action_items`.
- POS: `pos_sales`, `pos_sale_items`, `pos_payments`, `pos_returns`, and `pos_return_items`.
- Accounts payable: `bills`, `bill_items`, `payments_made`, `vendor_credits`, `vendor_credit_items`, `bill_credit_allocations`, `vendor_advances`, `bill_advance_allocations`, `vendor_advance_refunds`.
- Accounting: `journal_entries`, `journal_lines`.

Rows carry creation/update timestamps; soft-deletable masters also carry `deleted_at`. Major document rows retain the shop and delivery address snapshots when the PO is sent, bill is opened, or a credit note is opened. Advanced payments do not require a delivery address. Snapshot JSON is immutable through the API.

New shops receive system accounts for Accounts Payable, Cash, Bank, Accounts Receivable, Inventory, Input GST, Output GST, Vendor Advances, Sales, Cost of Goods Sold, Purchases, Opening Balance Equity, and Inventory Loss / Damaged Goods. Existing shops receive system accounts through migrations. System accounts cannot be changed or deleted. Additional accounts, vendors, categories, brands, manufacturers, shipment preferences, and tax codes are managed per shop. Units are a predefined catalog seeded for each shop; users cannot create or edit units.

## API reference

All routes below are prefixed with `/api/v1`. Requests use JSON except image and attachment uploads, which use multipart form data. Monetary inputs accept decimal strings or JSON numbers; totals are always computed by the server. An optional `client_total` is checked against the computed amount and rejected on drift.

### Shop details, addresses, and masters

- `GET /shops?q=...`, `POST /shops`, `GET /shops/{shop_id}`, `PATCH /shops/{shop_id}`, `DELETE /shops/{shop_id}`.
- `GET|POST /shops/{shop_id}/addresses`; `PUT|DELETE /shops/{shop_id}/addresses/{address_id}`.
- `GET|POST /shops/{shop_id}/masters/{kind}`; `GET|PUT|DELETE /shops/{shop_id}/masters/{kind}/{record_id}`.
- `kind`: `accounts`, `vendors`, `manufacturers`, `brands`, `categories`, `units`, `shipment-preferences`, or `tax-codes`. Units are read-only; other master lists accept `q`, `limit`, and `offset`.
- Shop addresses use `owner_type=SHOP` and `owner_id=shop_id`; vendor addresses use `owner_type=VENDOR` and that shop's `vendor_id`. Customer addresses are rejected in v1.
- Master deletion is soft deletion and is rejected if the record is used by active items or posted transactions/ledger rows.

### GOODS catalog and images

- `POST /shops/{shop_id}/items`, `GET /shops/{shop_id}/items?q=...`, `GET|PUT|DELETE /shops/{shop_id}/items/{item_id}`.
- `POST /shops/{shop_id}/items/{item_id}/images?role=front|rear|other`, `GET|DELETE /shops/{shop_id}/items/{item_id}/images/{media_id}`.
- An item is always `GOODS`. Select its predefined stock/selling unit and purchase unit. `purchase_conversion_factor` records the stock quantity in one purchase unit (for example, one bag = 25 kg); brand/manufacturer may be selected or created inline. Inventory tracking is not an item form option.
- Purchase-order and bill quantities/rates use the item's purchase unit. Bill stock receipts convert received quantities into the stock unit, while POS quantities/prices use the stock unit and support fractional quantities such as 1.25 kg or 2.5 m. Stock units cannot be changed after inventory activity.
- Enabled sales information requires a nonnegative `selling_price` and same-shop sales account; enabled purchase information requires a nonnegative `cost_price` and same-shop purchase account. Dimensions and weight cannot be negative. Active SKUs and identifiers are unique case-insensitively per shop.
- Images are PNG, JPEG, or WebP, max 5 MiB each and 15 per item. File names are replaced by generated storage keys; uploaded bytes are stored below `STORAGE_ROOT`.

### Inventory

- `GET /shops/{shop_id}/inventory?q=...` returns active catalog items with on-hand, available, stock value, and average unit cost. Available stock equals on-hand stock.
- `POST /shops/{shop_id}/inventory/opening-balances` records positive starting quantities and unit cost. Each item can have opening stock recorded only before any stock movement; opening value is offset to Opening Balance Equity.
- `POST /shops/{shop_id}/bills/{bill_id}/inventory-receipts` posts a physical receipt with a date and one or more bill-item quantities in each line's purchase unit. Only posted, non-void standalone bills and catalog-linked bill lines are eligible; partial receipts are supported, and received quantities cannot exceed the remaining bill quantity. Received quantities are converted into stock units and valued from the bill's discounted item costs.
- `GET|POST /shops/{shop_id}/inventory/actions` lists and records `MANUAL_RECEIPT` and `STOCK_ADJUSTMENT` actions. Adjustments require an `adjustment_direction` (`INCREASE` or `DECREASE`) and `reason_code` (`EXPIRED`, `SPOILED`, `DAMAGED`, `STOLEN`, `PHYSICAL_COUNT`, `ENTRY_CORRECTION`, or `OTHER`); `OTHER` requires descriptive `reason` details. `POST .../inventory/actions/{action_id}/void` appends reversing movements and journals.
- Manual additions require a unit cost and credit the item's purchase account (or the system Purchases account if the item has no purchase account); no source account is selected during entry. Decreases remove stock at moving weighted-average cost and debit Inventory Loss / Damaged Goods. Increases use the current average cost, or item purchase cost converted to stock-unit cost / a supplied unit cost when no stock exists, and credit Inventory Adjustment Gain. Bill payments and vendor credits do not change physical stock.

### Point-of-sale checkout

- `GET /shops/{shop_id}/pos/items?q=...` searches sales-enabled goods by name, SKU, or barcode/identifier digits and returns the selling price, GST rate, unit, and available quantity.
- `POST /shops/{shop_id}/pos/sales` creates a saved draft; `GET /shops/{shop_id}/pos/sales` lists saved and completed sales. Update a saved order with `PUT /shops/{shop_id}/pos/sales/{sale_id}`.
- Complete a saved sale with `POST /shops/{shop_id}/pos/sales/{sale_id}/complete`, optionally providing cash and/or online payment amounts. Payments cannot exceed the total; the remaining balance is recorded in Accounts Receivable. Cash posts to Cash and online payments post to Bank. Additional collections use `POST .../{sale_id}/payments`.
- Customer name and phone are optional. Sales use the item selling price and GST percentage saved on the item, check available stock, reduce inventory at moving weighted-average cost, and post the sale and COGS to the ledger.
- Record a sale-linked return with `POST /shops/{shop_id}/pos/sales/{sale_id}/returns` when the customer has the bill. Each line requires a quantity and reason and includes a `restock` choice. Returned quantities cannot exceed the unreturned quantity sold. A return reduces any outstanding balance first and refunds any remainder in cash.
- For a return without a bill, use `POST /shops/{shop_id}/pos/returns`; it uses the item's current selling price and GST, refunds in cash, and records a standalone return. `GET /shops/{shop_id}/pos/returns` lists these returns. Restockable items return to stock; items marked not sellable are not added back to stock.
- New shops receive Accounts Receivable and Output GST system accounts. Existing shops receive them through the POS migration.

### Purchase orders and receives

- `POST /shops/{shop_id}/purchase-orders`, `GET /shops/{shop_id}/purchase-orders?status=...&q=...`, `GET|PUT /shops/{shop_id}/purchase-orders/{po_id}`.
- `PUT /shops/{shop_id}/purchase-orders/{po_id}/bulk-items` replaces draft PO lines; `POST .../{po_id}/send` snapshots the shop/address; `POST .../{po_id}/cancel` cancels an unreceived remainder.
- `POST /shops/{shop_id}/purchase-receives`, `GET /shops/{shop_id}/purchase-receives`, `GET /shops/{shop_id}/purchase-receives/{receive_id}`.
- `POST .../{receive_id}/receive` posts a draft receive, updates inventory quantities in the item's stock unit at the discounted purchase-order cost, and records the corresponding purchase-account journal entry; `POST .../{receive_id}/cancel` reverses the inventory movements and journal entry. Partial receipts are supported.
- PO line DTOs include `item_id`, `account_id`, positive `quantity`, nonnegative `rate`, optional item `discount_percent`, and GST information. PR DTOs include the PO id, date, and PO-line ids with quantities to receive. Ordered/already-received quantities are server snapshots.
- Tax level is `TRANSACTION` or `ITEM`; discount scope is `NONE`, `ITEM`, or `ORDER`. Only one discount scope can apply. Rates, quantities, tax codes, discounts, signed adjustment, tax, and final total are validated and calculated server-side.
- Posting a purchase receive updates inventory and the purchase-order received quantities. A bill linked to a purchase order uses this receiving workflow; bill-based inventory receipts are reserved for standalone bills to avoid counting the same goods twice. Bill payments and vendor credits do not change physical stock.
- PO attachments use the shared attachment routes and are limited to 10 files of 10 MiB each. PR attachments are limited to 5 files of 10 MiB each.

### Bills, payments, and vendor credits

- Bills: `POST /shops/{shop_id}/bills`, `GET /shops/{shop_id}/bills`, `GET|PUT /shops/{shop_id}/bills/{bill_id}`, `POST .../{bill_id}/open`, `POST .../{bill_id}/settlements`, and `POST .../{bill_id}/void`.
- Payments: `POST|GET /shops/{shop_id}/payments-made`, `GET /shops/{shop_id}/payments-made/{payment_id}`, `POST .../{payment_id}/paid`, and `POST .../{payment_id}/void`.
- Vendor credits: `POST|GET /shops/{shop_id}/vendor-credits`, `GET|PUT /shops/{shop_id}/vendor-credits/{credit_id}`, `GET /shops/{shop_id}/vendor-credits/available/{vendor_id}`, and `POST .../{credit_id}/open|void`.
- Vendor credits include credit notes (`credit_type: "CREDIT"`, the default) and advanced payments (`credit_type: "ADVANCE"`). Advanced payments are created through `POST /shops/{shop_id}/vendor-credits` with `vendor_id`, `amount`, `payment_date`, `payment_mode`, and `paid_through_account_id`, and appear in the same list and available-credit endpoints. Apply either type using `credit_allocation` when opening or settling a bill.
- Advanced-payment details and refunds use `GET /shops/{shop_id}/vendor-advances/{advance_id}` and `POST .../{advance_id}/refunds`; `advance_id` is returned in the credit's `advance` object. The existing advance creation, list, void, and `advance_allocation` endpoints remain supported.
- Bill DTOs require a same-shop vendor, delivery address, dates, and at least one line; `purchase_order_id` may be omitted or null. Add catalog items directly or optionally select a sent or received PO. When linked, the PO must belong to the same shop and vendor, and billed quantities are guarded against ordered quantities. Draft bills can be updated, linked, or unlinked; opening posts accounting entries and freezes snapshots. Opening a bill does not change stock; receive PO-linked items through purchase receipts, and standalone bill items through the bill inventory receipt endpoint.
- Like POs, bills support item-level or transaction-level GST percentages and item-level or whole-bill percentage discounts. The server calculates totals and saves the entered percentage snapshots; legacy tax-code inputs remain supported.
- Vendor credits support the same GST and discount percentage options. Existing fixed `discount_amount` and tax-code inputs remain supported, and older fixed discounts are preserved when editing a draft until the percentage is changed.
- `POST .../{bill_id}/open` optionally accepts `payments` and `credit_allocations` in one transaction. Later payments are made through a DRAFT payment then its `/paid` transition; later vendor credits use `/settlements`. The server prevents settlement above bill balance or available credit. Payments must use a same-shop asset account.
- Advanced payments are vendor credits backed by payment details, with `vendor_credits.credits_remaining` as the authoritative balance. Recording one debits Vendor Advances and credits the paid-through account; applying it debits Accounts Payable and credits Vendor Advances. Refunds debit the receiving asset account and credit Vendor Advances. Allocation and refund amounts cannot exceed the unused balance; only unused, unrefunded advanced payments can be voided. Voiding a bill restores its allocations and reverses their journals. Existing advance IDs and accounting history are preserved by migration.

### Audit history

- Record details expose a Logs tab for purchase orders and receives, bills, vendor credits, vendors, items, addresses, and editable master data. Related receive and bill-inventory-receipt events also appear in their parent record's history.
- Each entry records the action, changed fields with old/new values, timestamp, and actor (`SYSTEM` until user authentication is introduced). History begins after the audit-log migration; existing records do not receive backfilled entries.
- The shop-scoped history endpoint is `GET /api/v1/shops/{shop_id}/audit-logs?entity_type={type}&entity_id={id}`.
- Payment attachments: 5 files, 10 MiB each. Bill and vendor-credit attachments: 5 files, 25 MiB and 10 MiB each respectively.

### Shared document attachments

- `GET|POST /shops/{shop_id}/documents/{document_type}/{document_id}/attachments`.
- `GET /shops/{shop_id}/documents/{document_type}/{document_id}/attachments/{attachment_id}` downloads a file.
- `DELETE /shops/{shop_id}/documents/{document_type}/{document_id}/attachments/{attachment_id}`.
- `document_type`: `purchase_order`, `purchase_receive`, `bill`, `payment_made`, or `vendor_credit`. Each attachment has a shop/document foreign key, file metadata, and a generated storage key.

## State machines and posting

- PO: `DRAFT -> SENT -> PARTIALLY_RECEIVED -> RECEIVED`; `DRAFT` or an open sent PO may become `CANCELLED`. The PO cannot be cancelled after fully received or while a non-void bill exists.
- PR: `DRAFT -> RECEIVED -> CANCELLED`; posting updates PO received quantities, weighted inventory, and purchase-account journal entries. Cancelling reverses the receipt's stock and journal entries; historical receipts without inventory movements remain unchanged.
- Bill: `DRAFT -> OPEN -> PARTIALLY_PAID -> PAID`; posted bills can become `VOID` after paid payments are voided. Voiding reverses the original journal and restores active credit allocations.
- Inventory: opening stock is recorded once per item before any stock movement; posted bill receipts can be partial; stock actions append immutable movements and balanced journals where value changes.
- Payment: `DRAFT -> PAID -> VOID`; paying locks the bill and records AP-vs-cash/bank journal entries. Voiding appends a reversing journal and restores bill balance.
- POS sale: `DRAFT -> COMPLETED`; saved drafts can be resumed. Returns are sale-linked, append inventory movements and journals, and cannot exceed the remaining sold quantity.
- Vendor credit: `DRAFT -> OPEN -> PARTIALLY_APPLIED -> APPLIED`; `OPEN` credits can be `VOID` only when no active allocation remains. Applying a credit locks both credit and bill and reduces `credits_remaining` and `balance_due` atomically.

## Ledger and concurrency contracts

- `post_journal(session, ...)` validates positive balanced debit/credit totals, writes a journal header and lines in the caller's transaction, and returns the entry. `reverse_journal(...)` creates an inverse entry; posted journal rows cannot be updated/deleted by PostgreSQL triggers.
- `post_purchase_receive(...)` locks the receive, PO, and PO lines, validates remaining quantities, and records the received quantities in one transaction. Cancellation adjusts only PO quantities and status; neither operation writes inventory balances or movements.
- Inventory movement posting locks the catalog item and stock balance, updates quantity and weighted-average stock value, and appends an immutable movement in the same transaction. Opening-stock requests lock items in a stable order and reject any item with prior stock activity.
- Document numbers use one `document_sequences` row per shop/type/scope; the service inserts the row if missing, then locks and increments it using `SELECT ... FOR UPDATE`. Bill sequence scope includes vendor.
- Bill settlement locks the bill; credit settlement additionally locks the vendor-credit row. PO/PR sequence generation, stock balance writes, bill adjustment/update, and posting transitions run inside database transactions.
- `inventory_balances` is a current per-shop/item projection; `inventory_movements` is the authoritative immutable stock ledger. `journal_entries`/`journal_lines` are the authoritative double-entry accounting ledger. Application services enforce entry balance; database constraints enforce one-sided journal lines and shop/account references.
- API error responses use `{"detail": "..."}`. Validation errors are 422, missing resources 404, invalid state/concurrency conflicts 409, and unsupported upload formats 415.

## Deliberate v1 boundaries

- Customer master records, exchanges, and store credit are not implemented. POS customers are optional sale snapshots, and return refunds are cash-only.
- Inventory valuation uses moving weighted-average costing. Manual additions credit the item's purchase account, falling back to the system Purchases account.
- No authentication/roles, multi-organization tenant model, cross-shop vendor-credit use, or legacy database migration is included.
- Categories, vendors, accounts, and catalog records are shop-isolated rather than globally shared.
