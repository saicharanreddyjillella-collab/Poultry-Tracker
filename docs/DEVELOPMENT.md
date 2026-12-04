# Development

## Set-up (once per computer)

Needs Python 3.11+, Node 20+, and Docker Desktop running (or Homebrew) for the test database.

```bash
bash scripts/dev-setup.sh
```

It makes `backend/venv`, installs the npm packages and the test browser (Chromium), starts the test
Postgres (16, on 5433 or the next free port — kept in `.test-db-port`), and makes a second checkout of
`release/layer` next to this one (`../Poultry-Tracker-layer`).

## Running the app

```bash
cd backend && venv/bin/python manage.py migrate && venv/bin/python manage.py runserver   # :8000 (SQLite)
cd frontend && npm run dev                                                               # :5173
```

A fresh database opens the first-time Setup page to create the owner's login. `manage.py
seed_accounts` and `seed_units` load the chart of accounts and units; `seed_e2e` loads the test data
the browser tests use.

## Tests — the same checks as CI

| Command | Runs |
|---|---|
| `bash scripts/test-backend.sh [pytest args]` | Django check, migrations in sync, pytest on Postgres |
| `bash scripts/test-frontend.sh` | ESLint (0 errors), Vitest, production build |
| `bash scripts/test-e2e.sh [spec]` | Playwright in Chromium against the real API on a throwaway SQLite (seeded by `seed_e2e`); one worker |
| `bash scripts/check-all.sh` | all of the above |

Where tests live: `backend/<app>/tests/` (and `backend/core/tests/` for Feeds and the platform),
`frontend/src/**/*.test.jsx`, `frontend/e2e/*.spec.js`. Every feature ships with backend tests and a
browser test for its screens. Role tests use real JWT clients (`RefreshToken.for_user`);
`force_authenticate` skips the access gate.

CI (`.github/workflows/ci.yml`) runs on pushes to `main`, `release/feeds-only` and `release/layer`:
backend (check, migrations, pytest on Postgres 16), frontend (lint, Vitest, build), browser tests.

## Branches

- `main` — everything; all work starts here.
- `release/layer` — the Layer-only build: no Chicken Center, no Feeds-only pages; its own
  `frontend/src/App.jsx`, `backend/config/settings.py`, `backend/config/urls.py`.
- `release/feeds-only` — the deployed Feeds build. Changed only on purpose.

Carry finished work from `main` to `release/layer`:

```bash
bash scripts/carry-to-layer.sh <commit> [<commit>…]
```

It cherry-picks into `../Poultry-Tracker-layer`, drops files the release doesn't have, and lists
real conflicts (usually `App.jsx`, `settings.py`, `urls.py` — keep only Layer routes and apps there).
Then run `bash scripts/check-all.sh` in that folder, commit, and push both branches.

Each piece of work gets a `WORK_LOG.md` entry: what changed in plain words, bugs found, tests.

## Migrations

```bash
cd backend
DATABASE_URL=postgres://poultry:poultry@localhost:$(cat ../.test-db-port)/poultry_test DEBUG=True SECRET_KEY=x \
  venv/bin/python manage.py makemigrations <app> -n <what_changed>
```

Data migrations that move or re-book records get a test that steps the database back, writes
old-style data and migrates forward (example: `backend/layer_farm/tests/test_migrations.py`).

## Conventions

- Business logic in services, not views. Money goes through `post_voucher` / `create_invoice`, tagged
  to the right cost centre; corrections reverse.
- New optional features are admin switches in `core/app_settings.py`, off by default.
- Dates are the farm's day: `timezone.localdate()` (IST).
- Frontend: load data with `utils/useLoader.js` (no `setState` straight inside a `useEffect` body);
  `aria-label` on forms, tables and panels (the browser tests find them by it); phone layouts with
  `data-table cards-on-phone` + `data-label`.
- Comments say why, in plain words. Screen text is plain English for a farm owner.

## Branding (white label)

Names, logos, address and colours come from build-time variables read by
`frontend/src/config/brand.js`: `cp frontend/.env.example frontend/.env`, edit (e.g.
`VITE_BRAND_LAYER_NAME`), `npm run build`. Blank keys use the defaults. Only `.env.example` is committed.
WhatsApp names, invoice letterheads and number prefixes are each business's settings in the database
(`accounting.Business`, Settings → Business details), not build or server variables.

## Claude Code

`CLAUDE.md` holds the routine and the rules settled with the owner; `.claude/settings.json` sets
`opusplan` (Opus plans and reviews, Sonnet writes code) and lets the test scripts run without asking.
Start each work item with `/clear`.
