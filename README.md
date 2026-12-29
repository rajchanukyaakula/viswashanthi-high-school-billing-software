# Viswashanthi High School — Fee Billing & Management Software

Complete offline-ready school fee billing, receipt printing, crash-protection Excel backup, and role-based management software for **Viswashanthi High School** (Classes: **Nursery to 10th Class**).

## Quick Start

```bash
cd /Users/rajchanukya/.gemini/antigravity/scratch/viswashanthi-high-school-fees
./start.sh
```

Then open **http://localhost:8787** in your browser.

*(Requires only Python 3 with `openpyxl` and `reportlab`, already installed on this machine. No internet connection needed.)*

## Default Login Accounts (4 Distinct Roles)

| Role | Username | Default Password | Permissions |
|---|---|---|---|
| **Principal / Admin** | `admin` | `admin123` | Full control: tuition fees, bus routes, annual class promotion, receipt recovery/void, financial overview, daily reports, staff passwords, school details, audit log |
| **Editor** | `editor` | `editor123` | Add new students (with live duplicate code warning), edit records, remove/archive & restore students |
| **Accountant 1** | `accountant1` | `acc123` | Quick lookup by Unique Code, collect fees + discounts, print dual A4 receipts & save PDF, Today's Collection report, Parent Follow-Up Call Sheet, Excel backup download |
| **Accountant 2** | `accountant2` | `acc234` | Identical to Accountant 1, tracked separately under `Accountant 2` |

> Recommended: Change default passwords inside **Admin → Settings & Audit → 4 Staff Login Accounts** after setup.

## Persistent Storage & Automatic Backups

- **Database (SQLite WAL mode):** `data/school_fees.db`
- **Auto-Updated Excel Backup (4 sheets):** `backups/Viswashanthi_Fee_Backup_Latest.xlsx`
  - `Student Master`
  - `Fee Summary Ledger`
  - `Payment Transactions Log`
  - `Follow-Up Remarks`
- **Daily Excel Snapshots:** `backups/daily/Viswashanthi_Backup_YYYY-MM-DD.xlsx`
- **Auto-Saved Dual A4 PDF Receipts:** `backups/receipts/RCT-XXXX.pdf` (Parent Copy + Duplicate Office Copy)

## Key Project Files

- `app.py` — Threaded HTTP server, REST API, RBAC authentication & session management
- `db.py` — SQLite schema, password hashing, student ledger calculations, promotion history & seed data
- `excel_backup.py` — Atomic crash-safe 4-sheet `.xlsx` generator (`openpyxl`)
- `pdf_receipt.py` — Exact sample-layout dual A4 PDF receipt generator (`reportlab`)
- `static/` — Frosted-glass campus login, role dashboards, precision A4 `@media print` stylesheets, and school campus background photo (logo can be added later as `static/assets/school-logo.jpg`)
