# Architecture

One Django project and one React app serve three businesses. Each business is an app that keeps
its own operational records (birds, eggs, feed, bills) and posts every money and stock event into a
**shared core** that knows nothing about poultry. The same core is reused by every app — and is
built so another business could be added the same way.

```
                     React app (frontend/src)
        Feeds pages      Layer pages      Chicken pages     shared pages (Activity, invoices…)
             │                │                 │
             ▼                ▼                 ▼
   ┌──────────────┐  ┌──────────────┐  ┌────────────────┐
   │ core (Feeds) │  │  layer_farm  │  │ chicken_center │     business apps
   └──────┬───────┘  └──────┬───────┘  └───────┬────────┘
          │  post vouchers, invoices, stock   │
          ▼                 ▼                  ▼
   ┌────────────────────────────────────────────────────┐
   │ invoicing   — numbered invoices / supplier bills    │     shared core
   │ accounting  — vouchers, parties, receivables,       │     (business-agnostic)
   │               cost centres, P&L, balance sheet      │
   │ inventory   — items, stock movements, valuation     │
   │ core infra  — roles, settings, audit, approvals,    │
   │               WhatsApp, health, recycle bin         │
   └────────────────────────────────────────────────────┘
                     PostgreSQL 16 (one database)
```

## Dependency direction

Imports only point down: business apps → `invoicing` → `accounting` and `inventory`.
`accounting` never imports `inventory` (inventory hands it the stock value through
`accounting.services.ledger.STOCK_VALUER`, set in `inventory/apps.py`), and nothing in the core
imports a business app (apps register hooks instead, e.g. `invoicing.services.CANCEL_HOOKS`, set in
`layer_farm/apps.py`).

Note: the `core` app holds both the shared platform pieces *and* the Feeds business models (it was
the first app). Renaming it would rewrite every Feeds database table, so it stays; shared platform
modules in it are listed below.

## The shared core

| Piece | Where | What it does |
|---|---|---|
| Vouchers | `accounting/services/posting.py` | `post_voucher` is the one way money enters the books: balanced, atomic, book-lock checked. Corrections reverse (`reverse_voucher`), never edit. `memo=True` for stock-only events. |
| Reports | `accounting/services/ledger.py` | party and account ledgers, trial balance, P&L (revenue − cost of goods sold − operating expenses), balance sheet, cash book, profit per cost centre |
| Receivables / payables | `accounting/services/receivables.py` | open bills per party, part payments set against picked bills (`BillAllocation`) or the oldest first, ageing, credit limits, WhatsApp statements |
| Fixed assets | `accounting/services/assets.py` | register, monthly depreciation (WDV or straight line), sale gain or loss; untagged depreciation is shared by the ordinary allocation rules |
| Cost centres | `accounting/models/costcentre.py` | any voucher line can carry one (a Layer flock is one); profit per centre |
| Invoices | `invoicing/` | `create_invoice` posts money and stock together, numbers per business and financial year; `cancel_invoice` |
| Stock | `inventory/` | `record_movement` (base units, value), average cost, stock value, counts, reorder levels |
| Roles and access | `core/app_access.py`, `core/models.py` (`AppRole`) | per-app roles; the gate runs in the authentication class |
| Settings | `core/app_settings.py` | admin switches and values per app (e.g. Layer: track by shed, egg grading, edit window, alert margins) |
| Audit | `core/audit.py` | one activity log for every app (create / change / delete / reverse), with the app it belongs to |
| Edit window and approvals | `core/edit_window.py`, `core/views/approvals.py` | edits older than the window need a reason and the owner's approval |
| WhatsApp | `core/whatsapp.py` | pluggable sender (console until Interakt is configured), message per business name |

Details of the books: [ACCOUNTING_DESIGN.md](ACCOUNTING_DESIGN.md).

## Access control

Every request is authenticated with a JWT; `core/authentication.py` then calls
`core/app_access.denial()`:

- **Owner** (admin) can do everything.
- **App roles** (`AppRole`, e.g. Layer `manager`): a user reaches an app's URLs (`/api/layer/…`) only
  with a role in it. Owner-only actions inside an app are listed in `APP_ADMIN_ONLY` (Layer: reversals,
  opening balances, shed and egg-grade set-up, close/reopen a flock); `READ_OPEN` lists set-up lists
  everyone may read.
- **Shared books** (`/api/accounting/`, `/api/inventory/`, `/api/invoicing/`): reachable for the
  businesses of the user's apps only — checked on the `?business=` / body `business`, and on the
  record itself for detail URLs (`_object_business`).
- Feeds keeps its own region-based rules (supervisors, plant users) in `core/permissions.py`.

Role tests must use real JWT clients; `force_authenticate` skips the gate.

## How apps plug into the accounting core

The core knows nothing about an app's business. An app hands it what only the app knows, from its `AppConfig.ready()`:

| The core needs | Registry | Filled by |
|---|---|---|
| Closing stock value | `ledger.STOCK_VALUER` | inventory |
| The built-in businesses, ledgers, groups and the default business | `registry.register_chart(...)` | `core/chart_defaults.py` (in every build, so a fresh install gets the same chart whatever apps it carries) |
| Production figures for a cost-centre statement | `statement.register(business, Provider())` | layer_farm (`flock_report.LayerProvider`) |
| A month-end sharing switch, and what to share by | `allocation.register(...)`, `allocation.register_base(...)` | layer_farm (`services/overheads.register`) |
| Undoing an app's records when an invoice is cancelled | `invoicing.services.CANCEL_HOOKS` | layer_farm |

`accounting/tests/test_boundary.py` fails if the core mentions an app's business (flock, egg, layer, chicken…) or imports an app. Old migrations keep frozen copies of the data they used (`accounting/migrations/_chart_*.py`).

## API map

| Prefix | App | Main endpoints |
|---|---|---|
| `/api/` | core (Feeds + platform) | `auth/…`, `farms/`, `flocks/`, `daily-entries/`, `feed-orders/`, `bills/`, `reports/…`, `settings/rules/`, `change-requests/`, `audit-log/`, `trash/`, `health/` |
| `/api/accounting/` | accounting | `businesses/` (settings per business; owner edits), `groups/` (the group tree), `accounts/` (each in a group), `parties/` (+ `open-items/`, `statement/`), `cost-centres/`, `report-lines/` + `report-line-assignments/` (owner), `fixed-assets/` (+ `options/`, `<id>/sell/`, `sell-preview/`, `undo-sale/`; owner changes), `depreciation/` (`preview/`, `run/`, `runs/`, `runs/<id>/undo/`), `contra/`, `cash-bank-ledgers/`, `vouchers/`, `reports/{party,account,trial-balance,pnl,balance-sheet,cash-book,outstanding,ageing,cost-centres}/`, `book-lock/` |
| `/api/invoicing/` | invoicing | `invoices/` (+ `send/`, `cancel/`, `note/`), `reports/gst-purchases/`, `reports/gstr1/`, `reports/gstr3b/` |
| `/api/inventory/` | inventory | `units/`, `items/`, `movements/`, `stock-on-hand/`, `stock-value/`, `counts/` |
| `/api/layer/` | layer_farm | `farms/`, `sheds/`, `shed-transfers/`, `report/farm/` (+ `entries/`), `flocks/` (+ `summary/`, `production/`, `report/` (+ `entries/`), `costs/`, `close/`, `reopen/`), `daily-entries/`, `egg-grades/`, `overhead-rules/`, `overhead/…`, `dashboard/`, `egg-sales/`, `bird-sales/`, `purchases/`, `feed-batches/`, `feed-to-flock/`, `applications/`, `collections/`, `payments/`, `expenses/`, `opening/…`, `reverse/<kind>/<id>/` |
| `/api/chicken/` | chicken_center | sales, purchases, collections, ledgers, exports |

## Frontend

- `src/App.jsx` — routes and guards per app (`LayerRoute`, `ownerOnly`), the app shell and navigation.
  `release/layer` keeps its own `App.jsx` with Layer routes only.
- `src/api/client.js` — one axios client with token refresh; an API object per area
  (`layerAPI`, `accountingAPI`, `invoicingAPI`, `inventoryAPI`, …).
- `src/pages/` — one file per screen; `src/components/` — shared pieces (`ui.jsx`: Panel, StatTile,
  Chip; editors and dialogs); `src/utils/` — hooks (`useLoader`, `useApprovalSave`, `useEggGrades`,
  `useLayerRules`) and formatting.
- Branding comes from build-time environment variables (`src/config/brand.js`).
