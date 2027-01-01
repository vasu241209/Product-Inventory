# StockFlow — Product Inventory Management System

A production-ready inventory management web app built with **Streamlit**, **SQLite (WAL mode)**, **pandas**, **Plotly**, and **bcrypt**.

## Features
- **Secure Authentication & RBAC**
  - `bcrypt` password hashing with seamless automatic upgrade of legacy SHA-256 hashes on login.
  - Persistent account lockout (5 failed attempts → 5-minute cooldown).
  - Password complexity checks and case-insensitive usernames.
  - Roles: `admin` (full access, delete products/categories, user management, DB backups) and `staff` (dashboard, catalog, add/edit products, stock movements, CSV import/export).
  - Safeguards preventing self-deactivation or removing the last active admin.
- **Executive Dashboard**
  - KPI cards (Active SKUs, Total Units, Inventory Value & estimated margin, Low Stock, Out of Stock).
  - Reorder alert list with suggested reorder quantities and one-click CSV download.
  - Interactive Plotly charts: Stock vs. Minimum Threshold, Value by Category, and Movement Activity.
- **Inventory Catalog**
  - Literal (`regex=False`) search across SKU, name, category, supplier, and location.
  - Multi-facet filtering (Category, Status, Supplier) and sorting.
  - Formula-injection-safe CSV export (`=`, `+`, `-`, `@` neutralized).
- **Stock Movements & Immutable Audit Ledger**
  - Dedicated **Stock In**, **Stock Out** (rejects negative stock), and **Adjustment** workflow with reason/reference tracking and actor timestamps.
  - Every initial creation, edit, import, adjustment, and deletion is logged.
- **Full Product & Persistent Category CRUD**
  - Extended product fields: SKU, name, category, description, supplier, cost price, selling price, minimum stock, unit, and warehouse location.
  - Database-backed categories (add, rename cascading to products, delete reassigning to `Uncategorized`).
- **Bulk CSV Import & Online DB Backups**
  - Downloadable CSV template, row-level validation preview, skip/update duplicate SKU handling.
  - Admin-only consistent SQLite snapshot download using SQLite's online backup API.
- **Performance Optimizations**
  - SQLite WAL mode, busy timeout, and indexes on `category`, `sku`, `product_id`, and `created_at`.
  - One-time schema init via `@st.cache_resource` and data caching via `@st.cache_data` with explicit invalidation on writes.
  - Vectorized pandas calculations (no slow row-wise `.apply(..., axis=1)`).

## Project Structure
```text
├── app.py                     # Entrypoint, caching, auth gate, sidebar router
├── db.py                      # SQLite persistence, migrations, auth, RBAC, audit ledger
├── utils.py                   # Validation, formatting, CSV sanitization & import parser
├── ui/
│   ├── common.py              # Theme CSS, flash messages, vectorized helpers
│   ├── auth.py                # Login & registration
│   ├── dashboard.py           # KPIs, reorder alerts, Plotly charts
│   ├── inventory.py           # Searchable/filterable catalog & CSV export
│   ├── movements.py           # Stock In / Out / Adjust & audit history
│   ├── products.py            # Add / Edit / Delete products
│   ├── categories.py          # Persistent Category CRUD
│   ├── import_export.py       # Bulk CSV import & SQLite backup
│   └── account.py             # Password change & Admin user management
├── .streamlit/config.toml     # Theme & XSRF configuration
├── tests/test_db_and_utils.py # Automated unit & migration tests
└── requirements.txt
```

## Quick Start
```bash
pip install -r requirements.txt
streamlit run app.py
```

## Configuration
- `INVENTORY_DB_PATH`: Optional environment variable to store the SQLite database outside the repo (recommended in production, e.g., a mounted persistent volume).

## Running Tests
```bash
python -m unittest discover -s tests -v
```
