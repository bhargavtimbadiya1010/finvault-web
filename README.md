<p align="center">
  <img src="app/static/finvault_logo.svg" alt="FinVault Logo" width="104" />
</p>

<h1 align="center">FinVault Web</h1>

<p align="center">
  <strong>Smart Personal Finance &amp; Wealth Manager — Exact INR (₹) Accounting, ML Forecasting, Custom Calendar UI &amp; Mobile PWA</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.13-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.13" />
  <img src="https://img.shields.io/badge/FastAPI-REST%20API-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Database-SQLite%20%7C%20PostgreSQL-4169E1?style=for-the-badge&logo=postgresql&logoColor=white" alt="SQLite & PostgreSQL" />
  <img src="https://img.shields.io/badge/Currency-INR%20(%E2%82%B9)-10B981?style=for-the-badge" alt="INR" />
  <img src="https://img.shields.io/badge/PWA-Laptop%20%26%20Mobile-6366F1?style=for-the-badge" alt="PWA" />
</p>

<p align="center">
  Web &amp; Mobile PWA edition of <a href="https://github.com/bhargavtimbadiya1010/Finvault"><strong>FinVault Desktop</strong></a> — rebuilt with 100% feature-for-feature parity so it runs smoothly on laptops, tablets, and phones via <strong>Render + PostgreSQL</strong> (or locally with zero-config SQLite).
</p>

<p align="center">
  <a href="https://github.com/bhargavtimbadiya1010/finvault-web/raw/main/app/static/downloads/FinVault.apk">
    <img src="https://img.shields.io/badge/Download%20Android%20APK-v1.0.0%20(224%20KB%20%E2%80%A2%20Offline)-10B981?style=for-the-badge&logo=android&logoColor=white" alt="Download FinVault Android APK" />
  </a>
</p>

---

## Screenshots

### Dashboard (Dark Mode)
<p align="center">
  <img src="docs/screenshots/dashboard-dark.png" alt="FinVault Web Dashboard (Dark Mode)" width="100%" />
</p>

### Split-Screen Login &amp; Custom FinVault Calendar Modal
<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/screenshots/login.png" alt="FinVault Split-Screen Login" width="100%" /><br/>
      <sub><strong>Split-Screen Login / Register &amp; 1-Click Demo</strong></sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/calendar-modal.png" alt="New Transaction Modal with Custom Calendar Popover" width="100%" /><br/>
      <sub><strong>New Transaction Modal &amp; Custom Dark Calendar</strong></sub>
    </td>
  </tr>
</table>

### Analytics &amp; ML Forecast + Transactions Ledger (Light Mode)
<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/screenshots/analytics-dark.png" alt="FinVault Analytics and ML Forecast" width="100%" /><br/>
      <sub><strong>Analytics, Net Worth Trajectory &amp; ML Expense Forecast</strong></sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/transactions-light.png" alt="FinVault Transactions Ledger (Light Mode)" width="100%" /><br/>
      <sub><strong>Transactions Ledger, Filters &amp; Custom Dates (Light Mode)</strong></sub>
    </td>
  </tr>
</table>

### Mobile Responsive PWA View
<p align="center">
  <img src="docs/screenshots/mobile-dashboard.png" alt="FinVault Mobile PWA Dashboard" width="300" />
</p>

---

## Highlights &amp; Feature Parity

| Module | What FinVault Web Delivers |
| --- | --- |
| **Brand Splash &amp; Auth** | Animated hex-vault splash screen → Split-screen **Sign In / Create Account** with live 4-bar password strength meter, remember email, show/hide toggle, and **1-click Demo (`Bhargav Patel`)** |
| **Dashboard** | 4 KPI cards (`Net Worth`, `Income`, `Expense`, `Savings Rate`) with exact-paise hover tooltips, MoM delta badges &amp; sparklines; `6M`/`12M` Cash Flow area chart; clickable Expense Breakdown donut; Financial Health ring; Budget Watch; 1-click Bill Pay; Recent Transactions; Savings Goal rings |
| **Transactions Ledger** | Live search + type/category/account/range filters, custom date range popover, sortable columns, pagination, **double-entry transfers**, Edit/Delete with **Undo Toast**, CSV export, and a **3-step Bank Statement CSV Import Wizard** |
| **Accounts &amp; Wallets** | Bank, UPI, Cash, Credit Card (with utilization bar), Investment/FD &amp; Savings cards; archive/restore; **Balance Reconciliation** modal with live delta preview; quick Transfer Funds |
| **Monthly Budgets** | Overall + category budgets, `ON TRACK` / `WARNING` / `EXCEEDED` badges, safe daily spend, end-of-month projection, **Copy Previous Month**, and automatic stale-alert pruning |
| **Savings Goals** | Radial progress rings, deadline countdown &amp; required monthly save, quick-chip **Add Money / Withdraw** (`₹1,000`–`₹25,000`), optional linked ledger transaction, and complete contribution history |
| **Recurring Bills** | Weekly / Monthly / Quarterly / Yearly bills with **month-end date anchoring** (no Jan 31 → Feb 28 permanent drift), `OVERDUE` / `DUE SOON` / `UPCOMING` / `PAUSED` badges, 1-click `Mark Paid`, and payment history |
| **Analytics &amp; ML Forecast** | `3M`/`6M`/`12M` grouped Income vs Expense + Net Savings line, Net Worth trajectory, **scikit-learn Ridge Regression + Weighted Moving Average** next-month expense forecast (with confidence band &amp; top-5 category forecast), 5-pillar Financial Health Score, **interactive Daily Spending Calendar Heatmap** (click any day → filtered ledger), Weekday bars, Income Donut, Smart Insights &amp; Top Merchants |
| **Reports &amp; Backups** | Live period preview, **ReportLab Vector A4 PDF Statement** (Unicode `₹`), **5-sheet live-formula Excel `.xlsx`** (`SUM`/`SUMIF` formulas via `openpyxl`), UTF-8 BOM CSV export, and online SQLite `.db` backup/restore in local mode |
| **Custom Calendar &amp; Theme UI** | Zero-CDN Dark &amp; Light themes, custom theme-aware **Date Picker Popover** (`Mon–Sun`, `Today` ring, `Yesterday`/`Today`/`Tomorrow`/`Clear` chips), clickable topbar **Month/Year Jump Picker**, smart `Escape` key layering, frosted glass bars &amp; mobile bottom navigation with `+` FAB |
| **Settings &amp; Security** | Category manager (Lucide SVG icons + color swatches), Profile &amp; Appearance, Change Password, **Mathematical Ledger Integrity Audit** (verifies every balance against transaction history), Reset Data &amp; Delete Account |

---

## Try the Demo Account

| Field | Value |
| --- | --- |
| **Name** | `Bhargav Patel` |
| **Email** | `demo@finvault.in` |
| **Password** | `Demo@2026` |

*(Automatically seeded on startup with 12 months of realistic Indian INR data — or click **Try Demo Account** right on the login screen.)*

---

## Keyboard Shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl + N` | Open New Transaction modal |
| `Ctrl + F` | Jump to Transactions search |
| `Ctrl + T` | Toggle Dark / Light theme |
| `Ctrl + 1` – `Ctrl + 9` | Switch between all 9 pages |
| `Ctrl + Enter` | Save Transaction inside modal |
| `Esc` | Close active calendar popover → modal → drawer |

---

## Architecture

```text
Browser / Mobile PWA (Zero-CDN HTML + CSS + SVG Charts + Custom Calendar)
        │  Fetch REST JSON + HttpOnly Signed Session Cookie
        ▼
FastAPI Server (app/main.py)
   ├── Auth & Security     (scrypt KDF + itsdangerous signed cookies)
   ├── Finance Repository  (atomic double-entry integer-paise ledger)
   ├── Analytics & ML      (KPIs, health score, heatmaps, Ridge + WMA forecast)
   ├── CSV Import Wizard   (auto-mapper, Indian merchant guesser, SHA-256 dedupe)
   └── Export Engine       (ReportLab Vector PDF, openpyxl Excel, UTF-8 BOM CSV)
        │
        ▼
Dual Database Layer (app/database.py)
   ├── Local Dev  → SQLite 3 (WAL mode, strict Foreign Keys)
   └── Cloud/Prod → PostgreSQL (auto-enabled when DATABASE_URL is set)
```

---

## Run Locally

### 1. Clone &amp; Install

```bash
git clone https://github.com/bhargavtimbadiya1010/finvault-web.git
cd finvault-web
pip install -r requirements.txt
```

### 2. Start the Server

**Windows (PowerShell):**
```powershell
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

**macOS / Linux:**
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

- **Laptop:** `http://127.0.0.1:8000`
- **Phone (same Wi-Fi):** Run `ipconfig` (Windows) or `ifconfig` (macOS/Linux) to find your IPv4 address, then open `http://<YOUR_IPV4>:8000`

### 3. Run Automated Tests

```bash
python -m unittest discover -s tests -v
```

Covers exact INR paise math, PostgreSQL SQL dialect translation, month-end bill anchoring, cookie auth enforcement, per-user isolation, CRUD + transfer neutrality + Undo restore, budget stale-alert cleanup, goal initial deposit tracking, bill payments, CSV import + duplicate skipping, ledger integrity audit, PDF/Excel live-formula/CSV/backup exports, and ML forecast generation.

---

## Security Design

- **Zero Floating-Point Money Errors:** Every amount is stored as exact **integer paise** (`₹1 = 100 paise`) and parsed with `decimal.Decimal` (`ROUND_HALF_UP`).
- **Password Storage:** Memory-hard `scrypt` KDF (`N=16384, r=8, p=1`) with unique per-user random salts and constant-time verification (`hmac.compare_digest`).
- **Session Management:** Signed `HttpOnly`, `SameSite=Lax` cookies (`Secure` enabled automatically on HTTPS/Render).
- **Strict Tenant Isolation:** Every database query is scoped by authenticated `user_id`.
- **XSS Protection:** All dynamic DOM values are escaped via `escapeHtml()` before rendering.
- **No Secrets Committed:** `data/`, `*.db`, and `.env` are excluded via `.gitignore`.

---

## Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `DATABASE_URL` | *(empty)* | Set to a PostgreSQL URL (`postgres://` or `postgresql://`) for cloud mode; leave empty for local SQLite |
| `SQLITE_PATH` | `data/finvault.db` | Custom SQLite file path when running locally |
| `SESSION_SECRET` | dev fallback | Strong random secret used to sign session cookies (auto-generated on Render) |
| `COOKIE_SECURE` | `false` (`true` on Render) | Enforce HTTPS-only cookies in production |

---

## Key API Endpoints

| Group | Endpoints |
| --- | --- |
| **System &amp; PWA** | `GET /health`, `GET /api/meta`, `GET /manifest.json`, `GET /sw.js` |
| **Auth &amp; Profile** | `POST /api/auth/{login,register,demo,logout,reset-data}`, `GET /api/auth/me`, `PUT /api/auth/{profile,theme,password}`, `DELETE /api/auth/account` |
| **Core Ledger** | `GET /api/dashboard`, `GET /api/analytics`, `CRUD /api/transactions`, `POST /api/transactions/restore` |
| **CSV Import** | `POST /api/transactions/import/preview`, `POST /api/transactions/import/commit` |
| **Money Management** | `CRUD /api/accounts` (`+ /toggle-active`, `/reconcile`), `CRUD /api/categories`, `CRUD /api/budgets` (`+ /copy-prev`), `CRUD /api/goals` (`+ /adjust`, `/contributions`), `CRUD /api/bills` (`+ /pay`) |
| **Alerts &amp; Audit** | `GET /api/alerts`, `POST /api/alerts/{id}/read`, `POST /api/alerts/read-all`, `POST /api/audit` |
| **Reports &amp; Backups** | `GET /api/reports/{preview,pdf,excel,csv,backup}`, `POST /api/reports/restore` |

---

## Project Structure

```text
finvault-web/
├── app/
│   ├── main.py              # FastAPI REST API + SPA static server
│   ├── config.py            # Environment config (SQLite / Postgres / Cookies)
│   ├── auth.py              # scrypt hashing + signed HttpOnly sessions
│   ├── database.py          # Dual SQLite 3 + PostgreSQL adapter
│   ├── money.py             # Exact integer-paise INR math & Indian grouping
│   ├── repository.py        # Atomic double-entry CRUD + ledger audit
│   ├── seed.py              # Bhargav Patel 12-month realistic INR demo seed
│   ├── services/
│   │   ├── analytics.py     # KPIs, cash flow, heatmaps, health score, insights
│   │   ├── forecast.py      # Ridge regression + WMA ML spending forecast
│   │   ├── csv_import.py    # CSV auto-mapper, category guesser, dedupe
│   │   └── exports.py       # ReportLab PDF, openpyxl Excel, CSV exports
│   └── static/
│       ├── index.html       # Responsive SPA shell + PWA hooks
│       ├── manifest.json    # PWA manifest
│       ├── sw.js            # Lightweight shell service worker
│       ├── finvault_logo.svg
│       ├── css/styles.css   # Complete Dark/Light responsive design system
│       └── js/
│           ├── icons.js     # Inline Lucide-style SVG icons
│           ├── datepicker.js# Custom theme-aware Calendar & Month/Year picker
│           ├── charts.js    # Interactive zero-CDN SVG charts & tooltips
│           └── app.js       # Full 9-page SPA controller & modals
├── tests/
│   └── test_finvault_web.py # End-to-end API, ledger, PG translator & export tests
├── requirements.txt
├── render.yaml              # Render Blueprint (Web Service + PostgreSQL)
├── Procfile
├── .gitignore
└── README.md
```

---

## Author

Built with precision by **Bhargav Timbadiya** ([@bhargavtimbadiya1010](https://github.com/bhargavtimbadiya1010)) — Python Personal Finance Suite (INR ₹).

*Related Desktop Edition:* [Finvault (PySide6 + SQLite)](https://github.com/bhargavtimbadiya1010/Finvault)
