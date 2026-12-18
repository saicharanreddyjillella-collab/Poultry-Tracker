# Poultry-Tracker — notes for Claude Code

Software for Sai Charan's poultry businesses, built on one shared set of books.

| Business | App (backend folder) | Status |
|---|---|---|
| Sai Ram Feeds (contract broiler farming + feed) | `core` (Feeds models live here) | live — deployed from `release/feeds-only` |
| Sai Ram Layer Farm (laying hens, eggs) | `layer_farm` | current focus — built on `release/layer` |
| Sai Charan Chicken Center (live-bird trading) | `chicken_center` | `main` only |

Shared core every app builds on (reuse, don't re-invent in an app):
- `accounting` — chart of accounts, vouchers (`post_voucher`, `reverse_voucher`, never edit history),
  parties, receivables/payables bill by bill (C10, `services/receivables.py`), cost centres (C12),
  P&L / balance sheet / trial balance (`services/ledger.py`).
- `invoicing` — numbered sales invoices and supplier bills (C8): `create_invoice` posts money and
  stock together; `cancel_invoice` (apps register `CANCEL_HOOKS`). Sits above accounting + inventory.
- `inventory` — items, stock movements with value (C11), average cost, stock counts, reorder levels.
  Accounting never imports inventory (inventory fills `ledger.STOCK_VALUER` at start-up).
- `core` also holds the shared pieces: per-app roles (`app_access.py`, `AppRole`), settings
  (`app_settings.py`), one audit trail (`audit.py`), edit window + approvals (`edit_window.py`), WhatsApp.

Docs: `docs/ARCHITECTURE.md` (apps, core, access, API map), `docs/ACCOUNTING_DESIGN.md` (the books;
§14 is the current state), `docs/LAYER_FARM.md` (what the Layer app does), `docs/DEVELOPMENT.md`,
`docs/DEPLOYMENT.md`, `docs/BACKUPS.md`. The Layer scope doc lives in claude.ai ("Layer Farm &
Accounting Core — Feature Scope"). Every finished piece of work gets an entry in `WORK_LOG.md`, and
the docs are updated when behaviour changes.

**Current work: finishing the accounting core before Layer Phase 3** — follow the "Current scope"
section at the top of `docs/ACCOUNTING_CORE_PLAN.md`: B1 → B2 → flock report → overhead sharing → fixed
assets → the rest. Not a Tally copy; one feature per commit, tests green, push after each.

## Branches

- `main` — everything. All work starts here.
- `release/layer` — the Layer-only build (no Chicken Center, no Feeds-only pages; its own
  `frontend/src/App.jsx`, `backend/config/settings.py`, `backend/config/urls.py`). Every change that
  touches Layer or the shared core is carried over from `main` with `scripts/carry-to-layer.sh`.
- `release/feeds-only` — the deployed Feeds build. Don't change or force-push it unless asked.
- This folder should be on `main`; `../Poultry-Tracker-layer` is a second checkout of `release/layer`
  (made by `scripts/dev-setup.sh`). Never rewrite pushed history.

## How a work item goes

1. Plan first (plan mode). For anything touching money, stock, migrations or permissions, write out
   the data model, how it posts to the books, who may do it, and the tests — then build.
2. Build on `main` with tests: backend (pytest) and a browser test (Playwright) for the screens.
3. `bash scripts/check-all.sh` — everything CI runs — must pass. Lint must stay at 0 errors.
4. Add a `WORK_LOG.md` entry (what changed, in plain words; bugs found; test counts), commit.
5. `bash scripts/carry-to-layer.sh <commit>`; resolve the files it lists (usually App.jsx, settings,
   urls — release keeps only Layer routes and apps); run `bash scripts/check-all.sh` in
   `../Poultry-Tracker-layer`; commit.
6. Push `main` and `release/layer` (`git push origin main release/layer`) and check CI.
7. Report to Sai Charan in plain words: what he can now do, what changed in his numbers, anything
   he needs to do. He is the owner, not a developer.

Models: the repo default is `opusplan` (Opus in plan mode for design and review, Sonnet for writing
code). Ask for an Opus review (`/model opus`) of anything touching the books before committing.

## Rules settled with the owner (don't undo without asking)

- **Profit, the standard way.** P&L = Revenue − Cost of goods sold (opening stock + purchases −
  closing stock) = Gross profit − Operating expenses = Net profit. Accounts carry `pnl_group`
  (COGS / OPEX / FLOCK). A flock's profit is the same formula from its cost centre: its sales minus
  chicks, feed and medicine it used, and its share of expenses. "By flock" rows + "Shared" add up
  to net profit.
- **Layer stock:** purchases are expensed; stock on hand is valued at average cost and shown as
  closing stock (`PERIODIC_STOCK_BUSINESSES`, default `layer`). Feed batches move only stock (memo
  voucher). Stock a flock uses is charged to it (`FEEDUSED`/`MEDUSED`, tagged to the flock) against
  the `STOCKUSED` offset. No negative stock accounts.
- **One record each:** paid/part/unpaid comes from core receivables; flock costs come from the
  flock's cost centre. Apps keep no copies.
- **Layer roles:** owner (admin) and manager. Managers make daily entries and see money. Owner only:
  settings, sheds, egg grades, cost centres, credit terms, reversals, cancelling invoices, closing /
  reopening flocks, day close, approving old edits. Owner-only Layer URLs go in
  `APP_ADMIN_ONLY` (`core/app_access.py`).
- **Admin switches, off by default:** track flocks by shed; egg grading (starts the day it's turned
  on); share overheads at month end. New optional features follow this pattern (`core/app_settings.py`).
- Edits older than the edit window (default 3 days) need a reason and the owner's approval.
- Layer tracks by flock; a flock's age counts its age at placement (point-of-lay birds).
- Dates are the farm's day (`timezone.localdate()`, IST), never the server's UTC date.
- L9 (daily NECC egg rate) and L12 (feed phases) are parked — formulas change too often for L12 to
  pay off; if either is ever built, it's an admin switch, off by default.

## Code conventions

- Accounting core is generic: nothing in accounting/ may know about flocks, eggs or a specific
  business; apps plug in through registries.
- Business logic in services (`layer_farm/services/core.py`, core services), not views.
- Every new money flow goes through `create_invoice` / `post_voucher` with lines tagged to the
  right cost centre; corrections reverse, never edit.
- Data migrations that move or re-book records get a test that steps the database back, writes
  old-style data and migrates forward (see `layer_farm/tests/test_migrations.py`).
- Comments say *why*, in plain words. Screen text is plain English for a farm owner.
- Frontend: load data with `utils/useLoader.js` (never `setState` synchronously in a `useEffect`
  body); give forms/tables/regions `aria-label`s (browser tests find them that way); use
  `Panel`, `StatTile`, `Chip` from `components/ui.jsx`, `data-table cards-on-phone` with
  `data-label` for phone layouts.
- Role tests use real JWT clients (`RefreshToken.for_user`); `force_authenticate` skips the app
  access gate.
- Browser-test seed: `backend/core/management/commands/seed_e2e.py` (Layer: farm SRL, Batch-A,
  Batch-B, closed Batch-2025, party "Egg Trader", users `admin` (owner) and `meena` (Layer manager)).

## Commands

```
bash scripts/dev-setup.sh          # once: venv, npm, Chromium, test Postgres, ../Poultry-Tracker-layer
bash scripts/test-backend.sh       # check + migrations in sync + pytest (args go to pytest)
bash scripts/test-frontend.sh      # lint + vitest + build
bash scripts/test-e2e.sh [spec]    # Playwright (one worker; seeds its own SQLite)
bash scripts/check-all.sh          # all of the above
bash scripts/test-db.sh start|stop # test Postgres 16 on port 5433 (Docker, else Homebrew)
bash scripts/carry-to-layer.sh <commit>...
```

New migrations: `cd backend && venv/bin/python manage.py makemigrations <app> -n <name>` (with
`DATABASE_URL=postgres://poultry:poultry@localhost:5433/poultry_test DEBUG=True SECRET_KEY=x`).

## Don't

- Commit secrets (`.env*`, keys), or print tokens.
- Share the owner's email or personal details outside this repo.
- Rewrite commit authors, force-push, or touch `release/feeds-only` without being asked.
