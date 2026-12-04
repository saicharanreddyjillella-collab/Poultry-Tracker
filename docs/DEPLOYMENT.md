# Deployment

The app runs as Docker Compose services: `db` (PostgreSQL 16), `backend` (Django + gunicorn),
`frontend` (the built React app) and `nginx` (HTTPS, serves the app and proxies `/api`). The same
images run on the server and, for a final check, on a Mac.

## Which branch goes where

| Build | Branch | Status |
|---|---|---|
| Sai Ram Feeds | `release/feeds-only` | live on the server |
| Sai Ram Layer Farm | `release/layer` | ready; not deployed yet |
| Everything | `main` | development |

Only deploy a branch whose CI run is green.

## First set-up on a server (DigitalOcean droplet, Ubuntu)

```bash
bash deploy/setup.sh
```

As root, it installs Docker, clones the repo, writes `.env` with random secrets, builds and starts the
services, creates the admin login, and installs the nightly backups.

## Updating the server

```bash
cd ~/Poultry-Tracker
git fetch && git checkout <release branch> && git pull
docker compose up -d --build          # the backend runs migrations and loads any missing accounts/units on start
docker compose ps                     # all healthy?
```

## Settings (`.env` next to `docker-compose.yml`)

| Variable | What it does |
|---|---|
| `SECRET_KEY`, `DB_PASSWORD` | required; made by `setup.sh` |
| `DOMAIN`, `SERVER_IP` | allowed hosts and the site's address (CORS) |
| `SENTRY_DSN` (+ `SENTRY_ENVIRONMENT`, …) | error monitoring; off when blank |
| `WHATSAPP_PROVIDER` | `console` (default: messages are only logged; screens show the text and an "Open in WhatsApp" button) or `interakt` |
| `WHATSAPP_API_KEY` | the Interakt key (needs Meta-approved templates for messages outside a 24-hour chat window) |

Other backend settings (all optional, with safe defaults): `DISABLE_HTTPS` (only for a deliberate
plain-http internal deploy), `JWT_ACCESS_MINUTES`, `JWT_REFRESH_DAYS`, `THROTTLE_*_RATE`,
`LOG_LEVEL`. To use one on the server, add it to the backend's `environment:` list in
`docker-compose.yml` as well.

Each business's name, address, number prefixes, stock method and WhatsApp name are set in the app
(Settings → Business details). The old `WHATSAPP_NAME_<BUSINESS>`, `WHATSAPP_BUSINESS_NAME`,
`INVOICE_PREFIX_<BUSINESS>` and `PERIODIC_STOCK_BUSINESSES` variables are read once, by the migration
that creates those settings, so keep them in place for the first deploy of this version; after that they
do nothing and will be removed in the next release.

Safe by default: `DEBUG` is off and the backend refuses to start without a `SECRET_KEY`; secure
cookies, HTTPS redirect and HSTS are on.

## Branding

The frontend image takes the business names, logo, address and colours at build time
(`frontend/.env`, see `frontend/.env.example`). See [DEVELOPMENT.md](DEVELOPMENT.md#branding-white-label).

## Backups

Nightly database and uploads backup (02:30 IST), checked when made and restore-tested weekly. Runbook:
[BACKUPS.md](BACKUPS.md). Restore: `bash deploy/restore.sh latest`.

## Try the production build on a Mac

```bash
bash deploy/local.sh up       # build + start on http://localhost:8080 (first run creates .env.local)
bash deploy/local.sh status   # containers + health
bash deploy/local.sh logs     # follow backend logs
bash deploy/local.sh down     # stop (data kept)
bash deploy/local.sh reset    # stop and wipe the local database and uploads
```

To try a copy of the server's data: copy a backup file over and run
`BACKUP_DIR=<folder> bash deploy/restore.sh <file.sql.gz>`.
