# Ration Store POS

A local-first inventory and billing starter for Indian ration stores.

## Requirements

- Python 3.11 or newer
- Node.js 20.19 or newer
- PostgreSQL 15 or newer, running locally

## Local development

1. Create a PostgreSQL database named `ration_pos` (for example, `psql -U postgres -h localhost -d postgres -c "CREATE DATABASE ration_pos;"`).
2. In `backend`, copy `.env.example` to `.env` and set `DATABASE_URL` to your PostgreSQL credentials.
3. In a terminal, create and activate a virtual environment, then install backend dependencies:

   ```powershell
   cd backend
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   alembic upgrade head
   uvicorn app.main:app --reload
   ```

4. In a second terminal:

   ```powershell
   cd frontend
   npm install
   npm run dev
   ```

The development UI runs at `http://localhost:5173` and calls the API at `http://localhost:8000`. FastAPI serves `frontend/dist` when it exists, for a single-origin local deployment.

## Included workflows

- Separate product creation, stock-in, and product-list pages. Product names are unique among active products, and product barcodes can be typed or scanned into the optional barcode field.
- Inventory is tracked in each product's selected base unit; POS quantities are converted to the base unit before stock is deducted.
- Stock-in requires an MRP and records quantity, per-base-unit discount percentage, purchase cost, supplier, batch, and expiry. Retail price is calculated as MRP minus the percentage discount and updates the product's base sale unit.
- Customer discounts are applied separately to POS bill lines.
- Customers can be created, optionally assigned to bills, and viewed with their completed invoice and item history.
- Product, supplier, and stock-batch management; stock adjustments; custom Code 128 barcode SVG generation.
- Low-stock and supplier-linked upcoming-expiry alerts.
- POS product lookup, quick-add, loose-item amount/weight entry, held bills, split payments, and invoice printing.
- PostgreSQL transactions and row locks for checkout stock deductions.

Returns/exchanges, customer profiles, CA reports/email, cloud backup, and Windows service packaging are intentionally deferred.
