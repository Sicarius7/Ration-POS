# Introduction
Making an inventory management system for Local Ration stores in India. 

# About the Project
It will be a project to help local ration stores in managing their inventory and processing orders and refunds and exchange.
When they buy new stock they will be able to add it to the system and update their existing inventory either manually or via barcode scanner.
They will be able to generate new barcodes aswell for the products that dont have one.
When they sell items again inventory will be updated with options like exchanging some items or refunds.

**CURRENTLY, WE ARE FOCUSING ON MAKING A BASIC SOFTWARE TO GET US STARTED AND IN LATER STAGES WE WILL BE ADDING MORE FUNCTIONALITIES.**


# Tech Stack
Backend

Python - FastAPI, SQLAlchemy

Database - PostgreSQL

Frontend - ReactJS, TailWindCSS

This project will be hosted locally on the customers PC and will work without the internet and will have option to send data to the cloud for backup (when internet is available)


# Functionality Required
- Inventory
    - Adding items to inventory via barcode scanner or manually
    - Removing items from the inventory
    - setting product price based on weight
    - Low inventory alerts
    - soon to be expired products alert
    - ability to mention GST % for each product
    - adding discount percent on each item
    - generating custom barcode for products not having a barcode
    - Make Batch Numbers and Expiry Dates Optional: Forcing expiry entry on non-perishables like salt, detergent, or brooms makes restocking painfully slow. Only prompt for expiry dates on products marked as perishable (dairy, bread, snacks, packaged flour).
    - Expiry Alerts Tied to the Supplier: Knowing bread, curd, or snacks expire in 15 days is only half the job. Wholesalers replace near-expiry stock if I catch the salesman in time. Show me which distributor supplied that batch so I can pull the packets and claim a credit note. add a barebones suppliers table (id, name, phone) linked as an optional foreign key on stock_batches

- Customer Management
    - Accepting customer phone number and name
    - linking all their orders.c
    - viewing customers past orders etc.

- POC
    - scanning products barcode and adding to bill
    - removing products
    - putting current order / billing on hold and proceeding with next customer
    - accepting part cash and part online payments
    - invoice generation
    - Handling exchange and refunds
    - Price-to-Weight Input for Loose Items: Customers rarely ask for "0.435 kg of sugar"they ask for "₹50 worth of sugar." On loose items, let the cashier type either the weight or the rupee amount and auto-calculate the other.
    - Unlisted / Quick-Add Item at Checkout: No shopkeeper enters 2,000+ SKUs before going live. If an unscanned packet holds up a queue, they will abandon the software. Add a fast inline "Quick Add" modal (name, price, optional GST) directly inside the POS screen so billing never stalls.

- Accounting / Finance
    - a daily, weekly and yearly reports of all transactions that can be shared with the CAs in Excel / PDF format. using start_date and end_date
    - reports will be sent on daily, weekly and yearly basis through email SMTP
    - End-of-Day Cash Reconciliation (Galla Check): Track Opening Cash + Cash Sales - Cash Refunds = Expected Drawer Cash. Letting the owner enter actual cash counted at closing time builds immediate trust in the system.

    
