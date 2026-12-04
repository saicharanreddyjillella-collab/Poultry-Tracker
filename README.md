# PoultryTrack — Sai Ram poultry business suite

![CI](https://github.com/saicharanreddyjillella-collab/Poultry-Tracker/actions/workflows/ci.yml/badge.svg)

One web app for three poultry businesses, built on one shared set of books.

| Business | What the app does | Branch it ships from |
|---|---|---|
| **Sai Ram Feeds** — contract broiler farming and the feed mill | farms, flocks, daily entries, feed orders and stock, closing and farmer bills, reports | `release/feeds-only` (live) |
| **Sai Ram Layer Farm** — laying hens and eggs | flocks (and sheds), daily entries on the phone, production by week, alerts, egg grading, sales and invoices, who owes what, stock, profit per flock, close-out | `release/layer` |
| **Sai Charan Chicken Center** — live-bird trading | purchases, sales, collections, ledgers | `main` |

**Stack:** Django 5.2 + Django REST Framework (JWT) on PostgreSQL 16 · React 19 + Vite ·
Docker Compose + nginx on the server · pytest, Vitest and Playwright in CI.

## Repository layout

```
backend/                 Django project
  config/                settings, urls
  core/                  shared platform (roles, settings, audit, approvals, WhatsApp) + the Feeds app
  accounting/            shared books: accounts, vouchers, parties, receivables, cost centres, reports
  invoicing/             shared numbered invoices and supplier bills
  inventory/             shared items, stock movements, valuation, counts
  layer_farm/            Layer Farm app
  chicken_center/        Chicken Center app (main only)
frontend/                React app (src/pages, src/components, src/api) + Playwright tests (e2e/)
deploy/                  server set-up, backups, restore, local production build
scripts/                 local test and release helpers (same checks as CI)
docs/                    architecture, accounting, Layer guide, development, deployment, backups
CLAUDE.md                how Claude Code works in this repo (routine, settled rules)
WORK_LOG.md              what changed, when and why — one entry per piece of work
```

## Getting started

```bash
bash scripts/dev-setup.sh      # once: Python venv, npm packages, test browser, test Postgres
bash scripts/check-all.sh      # everything CI checks
```

Run the app for development (two terminals):

```bash
cd backend && venv/bin/python manage.py migrate && venv/bin/python manage.py runserver   # API on :8000
cd frontend && npm run dev                                                               # app on :5173
```

Run the production build on this computer: `bash deploy/local.sh up` → http://localhost:8080.

## Documentation

| Doc | For |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | how the apps and the shared core fit together, access control, API map |
| [docs/ACCOUNTING_DESIGN.md](docs/ACCOUNTING_DESIGN.md) | the books: double entry, profit formula, receivables, invoices, cost centres, stock |
| [docs/LAYER_FARM.md](docs/LAYER_FARM.md) | what the Layer Farm app does, screen by screen, and who can do what |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | set-up, tests, branches and carrying work to `release/layer`, migrations, branding |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | server set-up, production settings, local production build |
| [docs/BACKUPS.md](docs/BACKUPS.md) | backups, restore and the weekly restore test |
| [WORK_LOG.md](WORK_LOG.md) | history of every change |
