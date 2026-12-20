# Work Log — Section 3 (Flock Performance & Benchmarking)

Implementation loop: implement → write tests → run → fix+log any bug → commit.
Order requested: 3.1, 3.3, 3.4, 3.2, 3.5, 3.6.

## 3.1 — EPEF performance index  ✅ DONE
- Added `avg_sold_weight_kg` and `epef` properties to `Flock` (models.py).
  - EPEF = (Livability% × Avg live weight kg × 100) / (Age days × FCR).
  - Returns None until flock is closed and has sales (needs final weight + FCR).
- Exposed `epef` + `avg_sold_weight_kg` on FlockSerializer & FlockListSerializer,
  and in the `flock_cumulative` API payload.
- Frontend: EPEF stat card on FlockDetail (shown when present).
- Tests: `core/tests/test_performance.py` — 8 tests (avg weight, EPEF value
  429.6 hand-verified, active/no-sales None, monotonicity, API exposure).
- Result: 8/8 passed. No migration needed. Frontend builds clean.
- Bugs found: none.

## 3.3 — Culling separate from mortality  ✅ DONE
- Added `DailyEntry.cull_count` field (migration 0020) + `Flock.total_culls`
  and `Flock.cull_percentage` properties.
- `live_birds` now subtracts culls: chicks - mortality - culls - sold.
- Mortality % stays deaths-only (comparable); culls reported separately.
- API: cull_count writable on daily entries (serializer __all__);
  total_culls + cull_percentage on both Flock serializers; total_culls,
  daily_culls, cumulative_culls and corrected live_birds in
  flock_cumulative.
- Frontend: Culls input on the daily-entry form; Culls stat card on
  FlockDetail.
- Tests: 7 new in test_performance.py (TestCulling).
- Result: 15/15 performance tests pass; migration consistent; FE builds.
- Bug/decision registered: BUG-001 (see below) — billing engine's
  live_birds does NOT yet subtract culls. Left unchanged deliberately
  (money-affecting); needs user decision before touching settlement.


## 3.4 — Daily bird-population reconciliation  ✅ DONE
- System has no bird transfers (only feed transfers), so the identity is
  opening(chick_count) - mortality - culls - sold = closing.
- `Flock.reconciliation` property returns opening/mortality/culls/sold/
  accounted/closing + is_balanced (closing >= 0) + overcount. Flags
  data-entry errors where losses+sales exceed birds placed.
- Exposed on both Flock serializers and in flock_cumulative payload.
- Frontend: red "Population mismatch" banner on FlockDetail when unbalanced
  (new .alert-banner-danger style).
- Tests: 5 new (TestReconciliation). 37/37 pass; no migration; FE builds.
- Bugs: none.

## 3.2 — Breed-standard weight variance  ✅ DONE
- Backend `Flock.weight_vs_standard` property: latest body-weight entry vs
  Cobb-400 standard for that age; returns day/actual/standard/variance_g/
  variance_pct/status (on_track within +/-3%, else above/below). None if no
  weight recorded. Authoritative (usable in API + future report exports),
  not just client-computed.
- Exposed on both Flock serializers + flock_cumulative summary.
- Frontend: "Weight vs Target" stat card (color by status); existing
  per-entry comparison table upgraded to the same +/-3% band with an
  "On track" state (new .weight-on_track style).
- Tests: 6 new (TestWeightVsStandard). 43/43 pass; no migration; FE builds.
- Bugs: none.

## 3.5 — Unified performance scorecard  ✅ DONE
- `Flock.scorecard` property composes available metrics into component
  scores (0-100) and an overall rating (Excellent>=85 / Good>=70 /
  Fair>=50 / Poor). Components: livability (always), weight-vs-target
  (once weighed), EPEF + FCR (closed flocks). Surfaces farmer_grade from
  the bill when one exists. Works for active and closed flocks.
- Exposed on both Flock serializers + flock_cumulative.
- Frontend: scorecard panel at top of FlockDetail — rating, overall score,
  grade, and per-component bars (new .scorecard styles).
- Tests: 6 new (TestScorecard); hand-verified 100/Excellent, 83.5/Good,
  Poor cases. 49/49 pass; no migration; FE builds.
- Bugs: none.

## 3.6 — Water:feed ratio + deviation alert  ✅ DONE
- DailyEntry.water_feed_ratio (L water / kg feed) + water_feed_status
  ('low' <1.2, 'high' >2.5, else 'normal'; None when no feed). Band
  constants WATER_FEED_LOW/HIGH.
- Flock.water_alerts lists flagged entries (date/day/ratio/status/water/
  feed), most recent first.
- Exposed: per-entry ratio+status in cumulative rows; water_alerts in
  summary; water_alerts on both Flock serializers.
- Frontend: 💧 water-alert banner on FlockDetail when any day is out of band.
- Tests: 7 new (TestWaterFeedRatio). 56/56 pass; no migration; FE builds.
- Bugs: none.

---
## Registered bugs / decisions
### BUG-001 — Billing engine ignores culls in live-bird count  [RESOLVED 2026-11-14]
`core/billing.py` computes `live_birds = chicks - total_mortality -
total_sold_birds` (no culls). Now that culls are tracked separately, culled
birds are currently counted as "live", which affects:
  - `admin_cost` (admin_birds = sold + live) → slightly overstated
  - shortage recovery (expected_live vs accounted) → may mis-flag shortage
Options for Sai Charan to decide:
  (a) Treat culls as accounted losses: live_birds = chicks - mortality -
      culls - sold (consistent with the model). Culls then neither inflate
      admin cost nor trigger shortage.
  (b) Treat culls as shortage/recoverable (grower answerable for them).
  (c) Make it a per-farm flag.
RESOLUTION (user decision): treat culls as mortality. billing.py now folds
cull_count into total_mortality, so live_birds, admin cost and shortage all
count culls as losses; first-week excess-mortality and negligence recoveries
also count culls. A flock with N deaths bills identically to one with the same
N split across deaths + culls (verified by test).
Also ported the full bill-engine test suite to main (core/tests/test_billing.py,
17 tests) + 3 cull-as-mortality tests. Suite now 32 tests, all passing.

### BUG-002 — data.py (release split) uses Sum without importing it  [RESOLVED 2026-11-14]
Found while cherry-picking 3.1/3.3 to release/feeds-only: the earlier
Feeds-only split of core/views/data.py left `Sum(...)` calls in the CRUD
module (lines creating/validating daily entries) without
`from django.db.models import Sum`. This is a latent 500 on daily-entry
create — only surfaced now because the new cull API test exercises that
path. Fixed by adding the import on release/feeds-only. (main's data.py was
never split, so main was not affected.)

---
## Section 3 complete — all 6 items done (3.1, 3.3, 3.4, 3.2, 3.5, 3.6). 2 bugs found & fixed (BUG-001, BUG-002).

---
## Section 2 (compliance)

### 2.2 — Grower PAN + entity-type master  ✅ DONE
- Farm.pan + Farm.entity_type (individual/huf/firm/company/llp/fpo/other).
  Helpers: has_valid_pan (PAN regex), is_individual_huf, tds_rate_pct
  (1% Individual/HUF, 2% others).
- FarmSerializer validates PAN format (normalised to upper); exposes
  has_valid_pan + tds_rate_pct.
- FarmForm: Grower Entity Type dropdown + PAN input.

### 2.1 — TDS on grower payments (Section 194C)  ✅ DONE
Policy (per CBDT Circular 4/2017; user decisions):
- Base = net payable to farmer (growing charges + incentive − recoveries);
  free-issued chicks/feed excluded.
- Rate by entity type: 1% Individual/HUF, 2% others. No-PAN is only FLAGGED
  (rate NOT bumped to 20%, bill NOT blocked) — per user decision.
- Thresholds (₹30k single / ₹1 lakh FY aggregate) behind a BillConfig flag
  apply_tds_thresholds (default on); apply_tds master switch (default on).
- billing.py computes tds_rate_pct, tds_amount, amount_paid, tds_pan_missing;
  FY aggregate summed from prior bills (Apr–Mar). config_snapshot records
  rate/entity/pan.
- Bill fields + BillConfig fields (migration 0021). BillView shows
  "Less: TDS @ x%", "Amount Paid (after TDS)", and a PAN-missing warning.
- Tests: core/tests/test_tds.py (11). Full suite 67 pass; FE builds.
- Bugs: none.

NOTE: tax rules — verify rates/thresholds with a CA before go-live.

---
## Section 1 (settlement correctness)

### 1.2 — Feed-lot reconciliation  ✅ DONE
- Flock.feed_reconciliation: dispatched (delivered orders + transfers in −
  transfers out) vs consumed (daily entries), per feed type + total.
  variance = dispatched − consumed; status balanced / over_dispatched
  (possible diversion or unused stock) / under_dispatched (under-recorded
  dispatch / mill under-fill, flatters FCR). Tolerance from BillConfig
  (feed_reconciliation_tolerance_pct, default 5%), migration 0022.
- Exposed on both Flock serializers + flock_cumulative.
- Frontend: "Feed Dispatched vs Fed" stat card on FlockDetail + a feed-
  variance warning inside the Close & Generate Bill modal (surfaces the
  variance before the payment run).
- Tests: core/tests/test_feed_recon.py (9). Full suite 76 pass; FE builds.
- Bugs: none.

### 1.1 — FCR benchmark band premium/deduction  ✅ DONE
Design (user decisions): keep BOTH FCR mechanisms, each its own farm flag;
per-kg unit; stepped by 0.1 FCR.
- New Farm.fcr_benchmark_enabled (default off), independent of the existing
  recovery_fcr (region-average). Both can run together by choice.
- BillConfig: fcr_benchmark (1.75), fcr_benchmark_tolerance_pct (5%),
  fcr_premium_per_kg_per_step (0.3), fcr_deduction_per_kg_per_step (0.3),
  fcr_benchmark_max_adjustment_per_kg (2.0). Migration 0023.
- billing.py: signed fcr_benchmark_adjustment (+premium below band /
  −deduction above band, stepped per 0.1 FCR, capped), folded into
  gross_payable. Bill.fcr_benchmark_adjustment field.
- Close modal: FCR Benchmark toggle (close view flag_fields). BillView:
  "FCR Benchmark Premium/Deduction" line.
- Tests: TestFcrBenchmarkBand (7); values hand-verified (+234.38 beat,
  −536.25 miss, 0 on-band, 125.00 capped). Full suite 83 pass; FE builds.
- Bugs: none.

### 1.5 — Pay basis ₹/bird vs ₹/kg  — NOT NEEDED
User: pay is ALWAYS per kg. No ₹/bird option required; growing charges and
the FCR benchmark already work per kg. No work item.

### 1.3 — Catastrophic-loss / partial-closure  — SKIPPED (user decision)
User: "keep it as normal, no change required." Disease/partial closures are
billed via the normal close flow for now; no separate disease-event path,
recovery waiver, or vet-certificate capture built. Revisit if needed later.

---
## Section A (grower-facing) — features

### A3 — Document repository  ✅ DONE
- Document model: FileField (upload_to by farm/flock), doc_type
  (agreement/kyc/bank/vet_certificate/invoice/other), title, notes,
  uploaded_by/at; links to Farm OR Flock (migration 0024). owning_farm
  helper resolves farm via flock.
- Media wired: MEDIA_URL/ROOT + 10MB upload cap in settings; urls serves
  media in DEBUG; nginx /media/ location added (prod); backend/media
  gitignored. docker-compose already had the media_files volume.
- API: DocumentViewSet (multipart upload, list filtered by farm/flock,
  delete), CanAccessDocument permission (reads open to authed; writes
  follow owning-farm edit rights; supervisors see only their farms' docs).
  documentAPI in client.js.
- Frontend: reusable DocumentsSection component (upload form + list + view/
  delete) on FarmDetail and FlockDetail, gated by canEditFarm.
- Storage decision: local media volume (user asked re OneDrive — advised
  against as an app backend; local now, S3/Spaces as the later upgrade path).
- Tests: core/tests/test_documents.py (10). Full suite 93 pass; FE builds.
- Bugs: none.

---
## Section F (planning)

### F1 — Feed requirement forecast  ✅ DONE
Design (user): all active flocks, 4-week default horizon, by week + phase;
standard intake curve (calibrate-from-history later); apply standard
mortality decline.
- standards.py: DAILY_FEED_INTAKE_G (g/bird/day by age) + get_daily_feed_intake
  (interpolated, clamped) + get_feed_phase (BPSC 0-10 / BSC 11-21 / BFP 22+).
- views feed_forecast(): per active flock, per future day, birds alive
  (declining by standard daily mortality = standard_mortality_pct/42) ×
  intake/bird → kg, attributed to phase, bucketed into weeks. Returns weekly
  (per-phase kg+bags), totals, and per-flock breakdown. weeks param (1-12,
  default 4). Route /api/reports/feed-forecast/.
- Frontend: FeedForecast page (horizon selector, summary cards, by-week and
  by-flock tables) + "Feed Forecast" nav link.
- Tests: test_feed_forecast.py (11). Full suite 104 pass; no migration; FE builds.
- Bugs: none.

### F4 — Owner BI dashboard  ✅ DONE
Design (user): all four sections — active-cycle overview, region/period
summary, performance leaderboard, alerts feed.
- owner_dashboard view (read-only aggregation): overview counts; active_cycle
  rows (age/live/phase/mortality/scorecard rating); region_summary from
  closed+billed flocks in the period (placed/sold/avg FCR/EPEF/mortality/
  settlement paid); leaderboard top/bottom by EPEF; alerts feed (stale data,
  population mismatch, weight-below, feed variance, water). period_days param
  (default 90). Route /api/reports/owner-dashboard/.
- Frontend: OwnerDashboard page (period selector, summary cards, alerts list,
  active-cycle table, leaderboard, region table) + "Owner View" nav link.
  New CSS: .badge, .alert-row*, .leaderboard-grid.
- Tests: test_owner_dashboard.py (7). Full suite 111 pass; no migration; FE builds.
- Bugs: none.

### F3 — Live-flock break-even projection  ✅ DONE
Design (user reframe): instead of a hypothetical form, project break-even for
every LIVE flock at current feed rates — a proxy for what a new placement
breaks even at.
- break_even_projection view: per active flock, feed-to-finish = consumed +
  remaining intake (standard curve, birds declining by standard mortality) to
  a finish age (default 42); total cost = chick + feed(kg × current rate) +
  medicine + admin; projected weight = projected-live × standard finish weight;
  cost/kg = total/weight = break-even price. Avg across flocks. finish_age
  param. /api/reports/break-even/.
- Frontend: BreakEven page (summary + per-flock table) + "Break-even" nav link.
- Tests: test_break_even.py (8). Full suite 119 pass; no migration; FE builds.
- FOLLOW-UP: added a pooled/blended break-even across ALL live flocks
  (total cost / total projected weight — the true weight-weighted figure,
  not the mean of per-flock rates) + pooled totals (cost, weight, feed,
  birds). Shown as the lead card on the page. +4 tests (TestBlendedBreakEven).
- Bugs found & fixed (both in the new code, caught by tests):
  BUG-003 Decimal*float in cost calc (coerced config rates via D());
  BUG-004 ROUND_HALF_UP not imported in data.py (added). NOTE for release
  cherry-pick: ensure ROUND_HALF_UP import exists in reports.py too.

### F2 — Multi-cycle farm performance trends  ✅ DONE
Design (user): on the farm detail page; track FCR, EPEF, livability,
mortality%, cost/kg, grade, settlement paid across cycles.
- farm_performance_history(farm_id) view: closed flocks in placement order,
  each with its metrics (from model props + bill); averages per metric;
  trend direction (first vs last non-null, direction-aware: lower FCR/cost/
  mortality = improving, higher EPEF/livability = improving).
  /api/farms/<id>/performance-history/.
- Frontend: FarmPerformanceHistory component (averages w/ trend badges +
  per-cycle table) on FarmDetail. .trend-badge CSS.
- Tests: test_farm_history.py (7). Full suite 130 pass; no migration; FE builds.
- Bugs: none.

---
## Section E (enterprise hardening)

### E1 — Harden production settings  ✅ DONE
Decisions (user): DEBUG default False (True via env for dev); SECRET_KEY
fail-fast in prod.
- settings.py: DEBUG defaults False; SECRET_KEY required when DEBUG off (raises
  RuntimeError otherwise, dev fallback key only under DEBUG); ALLOWED_HOSTS
  defaults localhost (env-driven); CORS allow-all only in DEBUG else restricted
  to CORS_ALLOWED_ORIGINS (+ CSRF_TRUSTED_ORIGINS); production SECURE_* block
  (SSL redirect, secure cookies, HSTS, nosniff, X-Frame DENY, proxy SSL header)
  gated on not-DEBUG with a DISABLE_HTTPS escape hatch.
- backend/.env.example documents every var; .env gitignored.
- pytest.ini sets test env (SECRET_KEY+DEBUG) via pytest-env (added to
  requirements-dev) so the hardened settings load under test.
- docker-compose already passed SECRET_KEY/DEBUG=False/ALLOWED_HOSTS;
  added CORS_ALLOWED_ORIGINS. README security section added.
- Verified: fail-fast raises without key (prod), boots with key, dev zero-config.
  Full suite 130 pass. (Settings-only; no migration, no FE change.)
- Bugs: none.

### E2 — Secrets audit + create_admin fix  ✅ DONE
- Audit: no real secrets committed (only the DEBUG-only dev fallback key from
  E1). Rewrote core/management/commands/create_admin.py: password from
  --password or ADMIN_PASSWORD env, REQUIRED (no insecure default), validated,
  never echoed. (Env-sourced secrets + .env.example were delivered in E1.)

### E3 — Password policy + login lockout  ✅ DONE
- AUTH_PASSWORD_VALIDATORS (similarity, min-length 8, common, numeric) in
  settings; enforced via a shared _password_error() helper at ALL set points:
  initial_setup, change_password, admin create-user, admin reset-password.
- Login brute-force protection: DRF ScopedRateThrottle, scope 'login' at
  10/min, wired on login_view (login_view.cls.throttle_scope).
- Tests: test_auth_security.py (7: weak/common/numeric rejected at 3 set
  points, strong accepted, 429 after login limit). conftest autouse fixture
  clears the cache between tests so throttle state doesn't leak across the
  many auth_admin logins.
- Full suite 137 pass. Backend-only; no migration, no FE change.
- Bugs found & fixed (both mine, caught by tests): throttle_scope must be set
  on login_view.cls (not in the body); throttle cache leaked across tests
  until the clear fixture was added.

### E4 — Audit log on money records  ✅ DONE
- core.AuditLog (append-only): timestamp, actor FK + actor_username (survives
  user deletion), action, model, object_id, object_repr, changes JSON
  (update = {field:[before,after]}; create/delete = full snapshot). Migration 0025.
- core/audit.py: pre_save/post_save/post_delete signal handlers on Farm, Flock,
  Sale, DailyEntry, Medication, FeedOrder, FeedTransfer, Bill, BillConfig,
  Document (FeedRate etc. deliberately excluded). Decimal/date/FK/file made
  JSON-safe; no-op saves record nothing. Wired in CoreConfig.ready().
- core/middleware.CurrentUserMiddleware: thread-local request so signals can
  resolve the actor. DRF's JWT auth sets request.user during the view (before
  save signals fire), so API changes capture the JWT user — verified by test.
- Read-only admin-only API /api/audit-log/ (filters: model, object_id, actor,
  action, limit). Read-only Django admin registration.
- Tests: test_audit.py (12). Full suite 149 pass.
- Bugs: none.

### E11 — CI pipeline  ✅ DONE
- .github/workflows/ci.yml: on push/PR to main + release/feeds-only.
  backend job: Postgres 16 service, pip cache, manage.py check,
  makemigrations --check, pytest. frontend job: node 22, npm ci, vite build.
- Verified the whole suite locally against a real Postgres 16 before pushing:
  149 pass on the production DB engine (first time run on Postgres; engine-
  agnostic, no fixes needed).
- README: CI badge + section.

### E6 + E8 — Logging & health endpoint  ✅ DONE
- settings.LOGGING: console handler always; in prod (DEBUG=False) a
  RotatingFileHandler at $LOG_DIR/app.log (default backend/logs/, 10MB x 5).
  LOG_LEVEL env (default INFO prod / DEBUG dev); django.request at WARNING;
  SQL logging opt-in via SQL_LOG_LEVEL. backend/logs/ gitignored.
- GET /api/health/ (core/views/health.py): unauthenticated, unthrottled,
  checks DB (SELECT 1) → {"status":"ok","db":"ok"} 200, or 503 "degraded".
  SECURE_REDIRECT_EXEMPT = ['^api/health/$'] so load balancers can probe over
  plain http in prod while everything else still 301s to https.
- docker-compose: backend healthcheck hits /api/health/ (30s interval,
  40s start_period).
- Verified in prod mode (DEBUG=False): manage.py check clean, app.log created,
  /api/health/ → 200 over http, /api/farms/ → 301 https.
- Tests: test_health_logging.py (7). Full suite 156 pass.
- Bugs: none in code. One test-setup slip: smoke test curled 127.0.0.1 with
  ALLOWED_HOSTS=localhost → 400 (DisallowedHost, correctly logged to app.log).

### E10 — Pin dependencies  ✅ DONE
- backend/requirements.txt pinned to exact versions; gunicorn + psycopg2-binary
  moved into it (Dockerfile no longer installs them ad hoc). requirements-dev.txt
  pinned and now includes -r requirements.txt.
- Finding: Dockerfile is python:3.11-slim, so prod could never get Django 6.x
  (needs 3.12+) and had been silently resolving to Django 5.2 while the dev
  venv ran 6.1 — exactly the drift pinning prevents. Pinned to Django 5.2.19
  (LTS, supported to Apr 2028), i.e. what production actually runs.
- Verified: fresh venv from the pinned files; main 156 pass, release 186 pass,
  manage.py check clean; also green with DeprecationWarning-as-error.
- Bugs: none.

### E5 — Bill immutability + reopen trail  ✅ DONE
- core/billlock.py: once a flock has a Bill, the Bill, the Flock and every
  settlement input (DailyEntry, Sale, Medication, FeedOrder, FeedTransfer —
  incl. rows being moved OFF a billed flock) are locked via pre_save/pre_delete
  signals → BillLocked (HTTP 409). Holds for API, admin and shell. Deleting a
  farm/flock with a bill or bill history is blocked (money trail).
  QuerySet.update() bypasses signals by design (documented).
- Reopen: POST /api/flocks/<id>/reopen-bill/ — admin only, reason ≥10 chars.
  Archives the bill as BillVersion (full JSON snapshot, net/amount paid,
  reopened_by/at, reason), deletes the live bill and sets the flock active.
  Re-closing generates the next version (Bill.version). BillVersion rows are
  permanent. GET /api/flocks/<id>/bill-history/ lists versions + current.
  Reopen is logged (WARNING) and audited (Bill delete + BillVersion create).
- Bill admin is read-only. Migration 0026_bill_lock_versions.
- UI (BillView): 🔒 Locked · Revision N badge, "Revision N" on the printed
  bill, admin Reopen panel with reason, bill-history table.
- Tests: test_bill_lock.py (24). Full suite 180 pass (SQLite + Postgres 16).
  Frontend build clean; bill page checked in a browser.
- Bugs (caught by tests, fixed): API posting an entry to a billed flock showed
  the unrelated "mortality exceeds live birds" error instead of "locked" →
  views now check the lock first (assert_flock_unlocked). Test-only: deletes
  raise inside Django's atomic(savepoint=False), poisoning the test
  transaction → assertions run under a savepoint (prod is autocommit).

### E7 — Error monitoring (Sentry)  ✅ DONE
- config/monitoring.py: Sentry initialised from settings only when SENTRY_DSN
  is set (dev/tests/CI send nothing). SENTRY_ENVIRONMENT (default production /
  development), SENTRY_RELEASE, SENTRY_TRACES_SAMPLE_RATE (default 0, clamped,
  junk-safe). Unhandled exceptions + ERROR logs → events; WARNING → breadcrumbs.
- Privacy for a system holding PAN/bank data: send_default_pii=False,
  max_request_body_size='never', EventScrubber with extra denylist (pan, gstin,
  aadhaar, account, ifsc, upi, phone, tokens...). Business numbers kept.
- `manage.py check_monitoring` sends a test event to confirm wiring.
- sentry-sdk==2.75.0 pinned; docker-compose passes SENTRY_* to backend;
  .env.example + deploy/setup.sh document SENTRY_DSN.
- Tests: test_monitoring.py (18) incl. end-to-end with the real SDK and a
  capturing transport: a forced 500 on /api/auth/login/ is reported with
  endpoint + release while the password/PAN in the body never appear.
  Full suite 198 pass. Prod-mode boot with a DSN verified.
- Bugs: none in code (test fixes only: scrubbed values are AnnotatedValue
  placeholders until serialisation; event carries `transaction`, not url).
- Frontend error capture deferred to E12 (error boundary).

### E9 — Automated, verified backups  ✅ DONE
- Findings in the old setup: backup.sh was never scheduled (setup.sh installed
  no cron/timer); uploaded documents (media volume) were not backed up at all;
  restore.sh piped a plain dump into the live DB without dropping first
  (restore over existing data would error/duplicate); paths hard-coded; no
  integrity check.
- deploy/backup.sh (rewrite): pg_dump --clean --if-exists → gzip, verified
  (gzip -t + pg_dump completion marker) before it counts, .partial→rename,
  sha256 per file; documents archived from the backend media volume; flock so
  runs never overlap; retention RETENTION_DAYS (30) but always keeps newest
  MIN_KEEP (7); off-box copy via rclone BACKUP_REMOTE (+ remote pruning; old
  onedrive: remote still auto-used); last_backup.json status; healthchecks.io
  style ping (…/fail on failure) so a backup that fails OR never runs alerts.
- deploy/restore.sh (rewrite): `latest` or a file; refuses a checksum
  mismatch before touching anything; pre-restore safety dump; stops backend;
  restores in ONE transaction (error → rolled back); restarts backend; then
  restores documents from the same run. --no-media, --yes.
- deploy/verify-backup.sh: weekly restore test into a throw-away postgres:16
  container; checks django_migrations/users and reports core table counts;
  last_verify.json + its own ping URL.
- systemd timers (daily 02:30 IST, weekly Sun 04:00 IST, Persistent=true so a
  missed run happens at next boot); deploy/install-backups.sh (idempotent,
  creates /etc/poultrytrack/backup.env from backup.env.example, retires any
  old cron entry); setup.sh runs it. Runbook docs/BACKUPS.md; README section.
- Tests: test_backup_scripts.py (18) run the real scripts against real
  PostgreSQL DBs (skip when no Postgres/pg tools; run in CI's postgres job).
  Also round-tripped the full migrated app schema (113 FKs) incl. restoring
  over a damaged live DB; shellcheck clean at warning level.
- BUG-005 (found while wiring setup.sh, fixed): setup.sh still called
  create_admin with no password and printed "admin / admin123". Since E2
  create_admin requires a password, so a fresh server got NO admin and a
  login that didn't exist (failure masked as "Admin already exists"). Now a
  random strong password is generated, passed via ADMIN_PASSWORD and shown once.

### E12 — Error boundary + frontend tests  ✅ DONE
- components/ErrorBoundary.jsx: wraps the routed page area (resetKey = path,
  so navigating away recovers) — a crashing screen shows "Something went wrong
  on this page" with Try again / Go to dashboard / Reload while the navbar keeps
  working; a top-level full-page boundary in main.jsx catches the rest.
- utils/errorReporting.js: crashes, window errors and unhandled promise
  rejections are POSTed to /api/client-errors/ (fetch, not axios; dedupe 1/min
  per message, max 10 per page load, path only — no query strings, size caps,
  never throws). Axios HTTP errors are left to the screens.
- Backend /api/client-errors/ (AllowAny, throttled 30/min/IP, size-capped)
  logs at ERROR on core.client_errors → app.log and Sentry (E7) with no new
  frontend dependency.
- Vitest 5 + Testing Library + jsdom (pinned); `npm test`. 14 frontend tests
  incl. an App-level test proving a crashing page leaves the navbar usable.
  8 backend tests (test_client_errors.py). CI frontend job now runs npm test.
- CI FIX (found on the first real CI run of main, which failed): ubuntu-latest
  moved to Ubuntu 26 with a newer PostgreSQL client than the postgres:16
  service; pg_dump 17+ dumps don't restore into 16 → backup-script tests
  failed in CI only (pass locally with pinned deps on PG16). CI now installs
  postgresql-client-16; the tests skip with a clear reason on a client/server
  major mismatch; pytest-github-actions-annotate-failures surfaces failing
  tests as annotations (readable via the API — job logs aren't).
- Note: pre-existing ESLint debt (43 errors in older files) left as is; all new
  files lint clean. Suite: backend 224, frontend 14.

### E15 — Silent token refresh  ✅ DONE
- Finding: there was NO refresh endpoint — the stored refresh token was never
  used, so every user was hard-logged-out exactly 24 h after login (mid-entry,
  unsaved form lost).
- Backend: POST /api/auth/token/refresh/ (throttled 60/min/IP; returns 401 —
  never 500 — for expired/blacklisted/malformed tokens or deleted/inactive
  users; simplejwt's own serializer 500s on a deleted user). Access tokens now
  30 min (JWT_ACCESS_MINUTES), refresh 7 days (JWT_REFRESH_DAYS), rotated on
  every use with the old one blacklisted (token_blacklist app) → sliding
  session: active users stay signed in, 7 days idle → sign in again.
  POST /api/auth/logout/ revokes the refresh token (idempotent, works with an
  expired access token). Admin password reset signs that user out everywhere.
  flushexpiredtokens runs on container start.
- Frontend (api/client.js): on 401 → one shared refresh (single-flight;
  Web Lock across tabs; reuses a token another tab already refreshed, since
  rotation revokes the old refresh) → replay the request. Auth endpoints and
  already-retried requests never refresh (no loops). Dead refresh → session
  cleared → /login?expired=1 with "Your session expired" notice. Logout calls
  the revoke endpoint.
- BUG-006 (fixed): change-password returned only a message but the page
  stored res.data.access/refresh → "undefined" tokens → user kicked out right
  after changing their password. Now returns fresh tokens and revokes all
  other sessions ("signed out on other devices"); page min length 6 → 8 to
  match the server policy.
- Tests: backend 17 (test_token_refresh.py), frontend 8 (tokenRefresh.test.js,
  real interceptors over a fake adapter). Browser E2E: stale access → 4
  concurrent 401s → exactly one refresh → page loads; revoked session →
  /login?expired=1 with notice. Suite: backend 241, frontend 22.

### E13 — API pagination + throttling  ✅ DONE
- Constraint: every screen (Feeds, Chicken, Layer) expects plain JSON arrays;
  turning DRF pagination on globally would break them all.
- core/pagination.py OptionalPageNumberPagination (project default): plain
  list unless ?page= / ?page_size= is given → {count,next,previous,results};
  page_size 50, capped at 500; unordered querysets ordered by pk for stable
  pages. Verified no existing frontend/backend code sends page params.
- GuardedListMixin on the high-volume lists (daily-entries, sales,
  medications, flocks): a list with no ?flock= (flocks: ?farm=/?status=) is
  always paged, so an unfiltered "everything ever" request can't run away.
  Screens always filter, so they're unaffected. Flocks list gained ?farm= and
  ?status= filters and a stable order. (Unfiltered /api/flocks/ previously
  returned every flock; nothing in the UI calls it.)
- Throttling: UserRateThrottle 600/min per user + AnonRateThrottle 60/min per
  IP on top of the scoped ones (login, client errors, token refresh);
  env-configurable (THROTTLE_USER_RATE / THROTTLE_ANON_RATE). Health check stays
  exempt.
- Tests: test_pagination_throttle.py (18) — shapes unchanged for every screen
  endpoint, paging correctness (no gaps/dupes), cap, guard, per-user isolation,
  anon limit, health exempt. One older test updated to use ?farm= (it relied
  on the unfiltered flocks list). Suite 259.

### E14 — Soft delete + Recycle Bin  ✅ DONE
- core/softdelete.py: Farm, Flock, DailyEntry, Sale, Medication, FeedOrder,
  FeedTransfer, Document are never destroyed by a delete — stamped
  deleted_at / deleted_by / deletion_batch and hidden by the default manager
  and every reverse relation (so totals, bills, dashboards and reports ignore
  them automatically); `all_objects` sees everything. QuerySet.delete() (incl.
  Django admin bulk delete) is soft too; hard_delete() exists for future purge.
  Actor comes from the request (E4 middleware).
- Soft cascades: farm → flocks, feed orders, documents; flock → entries,
  sales, medications, documents. One delete action = one batch; restore brings
  back exactly that batch (items deleted separately earlier stay deleted).
- Money trail (E5): a flock with a bill or bill history, or a farm owning one,
  can't be deleted (409 with a clear reason); records under a billed flock stay
  locked (delete and restore).
- Uniqueness is now among LIVE rows: farm_code and (flock, date) daily entry
  are partial unique constraints, so a deleted farm's code / a deleted day can
  be re-entered. Restore refuses with a clear message if it would clash, or if
  the parent is still deleted ("restore that first").
- Admin Recycle Bin: GET /api/trash/ (one row per delete action, with what was
  removed alongside it and who did it), POST /api/trash/<batch>/restore/
  (all-or-nothing). New Recycle Bin page + nav link (admin); delete prompts
  now say an admin can restore. Audit log records soft delete as `delete` and
  restores as a new `restore` action. Uploaded files are kept on delete.
- Migration 0027 verified on a database with existing data (rows kept, live
  duplicates still blocked by the DB, deleted code reusable).
- BUG-007 (caught by the new tests, fixed before commit): after moving
  farm_code to a live-only constraint, DRF no longer validated it, so a
  duplicate live code returned 500 → explicit serializer validation (400);
  same for duplicate daily entries. Also: the Recycle Bin fired a forbidden
  request for non-admins before redirecting; "4 daily entrys" pluralisation.
- Tests: backend 20 (test_soft_delete.py), frontend 5 (RecycleBin.test.jsx);
  browser E2E delete → bin → restore. Suites: backend 279 (Postgres + SQLite),
  frontend 27.

### Local production deploy kit  ✅ DONE
- docker-compose.local.yml (override: nginx on :8080 only, local nginx conf, no
  Let's Encrypt mount, DISABLE_HTTPS, localhost hosts/origins) +
  deploy/nginx.local.conf + deploy/local.sh (up/status/logs/down/reset;
  generates a git-ignored .env.local with random secrets; waits for health).
- Production fixes found while preparing it:
  - BUG-008: backend Dockerfile ran collectstatic at BUILD time with no
    SECRET_KEY; since E1 that raises and `|| true` hid it → new images ship the
    Django admin without CSS. Moved to container start (writes the static volume).
  - nginx /admin/ lacked X-Forwarded-Proto → admin redirect loop under the E1
    HTTPS settings. Fixed in deploy/nginx.conf.
  - No .dockerignore: on a Mac, `COPY . .` copies macOS node_modules over the
    image's Linux ones (frontend build breaks) and venv/db/media into the
    backend image. Added backend/ and frontend/.dockerignore.
  - Frontend image Node 20 (EOL) → 22, matching CI.
  - First-time Setup created an admin WITHOUT Django-admin access (create_admin
    made a superuser) → Setup now makes a superuser too (+1 test).
- Verified: compose merge (`docker compose config`); full production stack
  emulated without Docker (Docker Hub unreachable from the build workspace):
  Python 3.11 + pinned requirements, container start sequence, gunicorn,
  production frontend build, nginx with nginx.local.conf on :8080, Postgres 16.
  Browser walkthrough: fresh DB → Setup → dashboard → create farm → Django
  admin styled + login → Recycle Bin; no page errors, no 5xx; no https
  redirect; security headers present.

### BUG-009 — "Admin creates a supervisor but there's no way to set a password"  ✅ FIXED
- Reported by Sai. The New User form did have a Password field, but browsers
  treat a username + password pair as a LOGIN form and silently autofill the
  ADMIN's own saved credentials into it — so the field looked already filled
  (no visible way to set one), and creating the user could quietly give the
  supervisor the admin's password. The admin then had no way to know or hand
  over the supervisor's password, no visible reset, and nothing made the
  supervisor replace a password someone else chose.
- Fix (User Management): autocomplete off/new-password so the browser never
  injects the admin's login; Show/Hide + Generate (strong, readable, e.g.
  Kp7m-Qx4t-Rw9a); policy hint; after Create, a "Share these login details"
  card (username + password, Copy, shown once); per-user "Reset password"
  (new temporary password, signs them out, shown once); "temporary password"
  marker in the list; server error messages shown properly.
- Temporary passwords: UserProfile.must_change_password (migration 0028) set
  when an admin creates a user or resets a password. The supervisor logs in
  with it, is taken to "Set your password" (welcome message) and can't reach
  anything else — enforced by the server too (JWT auth returns 403
  password_change_required except /auth/me, change-password, logout). Choosing
  the same password again is refused. First-time Setup admin is not forced.
- Tests: backend 9 (test_user_passwords.py), frontend 11 (UserManagement,
  ChangePassword, password generator). Browser E2E: admin Generate → card shows
  password → supervisor logs in on a phone-size screen → forced to set own →
  dashboard → re-login with own password; temp password then rejected (401).
  Suites: backend 289, frontend 38.

### Owner View / Break-even / Feed Forecast → admin only  ✅ DONE
- Requested by Sai: these business-sensitive screens (owner P&L and grower
  leaderboard, break-even per flock, feed demand) were visible to every
  non-plant user, supervisors included.
- Backend: /api/reports/owner-dashboard/, /break-even/, /feed-forecast/ now
  require an admin (IsAdmin) → 403 for supervisor/plant, 401 anonymous — so the
  data can't be fetched by URL or API either.
- Frontend: nav links shown to admins only; AdminRoute sends anyone else who
  opens the URL to their dashboard. Supervisors keep Today, Farms, Feed, Reports.
- Tests: backend 13 (test_admin_only_reports.py), frontend 5. Suites: backend
  302, frontend 43.

### Access audit + fixes (BUG-010 … BUG-016)  ✅ DONE
Requested by Sai after BUG-009 / Owner View: "check for other similar bugs".
Method: an access matrix — every API endpoint called as admin, as a Zone-A
supervisor against Zone-A and Zone-B records, as the feed-mill (plant) user
and anonymously; plus reading the views. Policy agreed with Sai: supervisors
see and edit only their regions (incl. their own farms' bills); billing
settings admin-only; plant user = feed only.
- BUG-010 (write): anyone logged in could create a FLOCK on ANY farm —
  supervisors in other regions and the feed-mill user (CanEditFlock skipped
  the farm check on create).
- BUG-011 (write): the plant user could create FARMS (any region); a
  supervisor with no regions could create farms anywhere.
- BUG-012 (write): FEED ORDERS — anyone could create orders for any farm, and
  supervisors / the mill could edit or delete any order, incl. other regions'
  and already-dispatched ones. Now: farm's supervisor or admin; edits/deletes
  only while pending (admin any time); the mill only marks sent; an order's
  flock must belong to its farm.
- BUG-013 (write): FEED TRANSFERS — anyone could move feed out of another
  region's farm/flock. Now both farms must be the user's (admin: any); flocks
  must belong to the chosen farms.
- BUG-014 (read): every logged-in user could read every region's farms,
  flocks, daily data, feed, dashboard, cumulative/performance history,
  monthly/region/till-date reports, exports and BILLS. Now one rule
  (core/access.py visible_farms) scopes all of them; other-region records
  return 404. Billing settings (GET too) admin-only.
- BUG-015 (read): the plant user (Feed screen only) could read everything via
  the API. Now NotPlant blocks flocks, daily data, dashboard, reports, bills;
  their farm list is names only (no PAN/grower data); frontend sends them to
  /feed from any other URL.
- BUG-016: flock/farm cumulative and flock export crashed with 500 on an
  unknown id (bare .get) → 404. close-and-bill returned an existing bill
  before checking permission → now checked first.
- Also: the farm form derived a supervisor's regions only from farms already
  assigned, so a newly assigned (empty) region couldn't be chosen → uses
  assigned_regions too.
- Tests: test_access_matrix.py (71: 37 read checks × 4 roles, 19 write checks
  × 3 roles, list-content checks, own-region work still allowed). Suite 373.

### Browser test suite + more bugs it found (BUG-017 … BUG-020)  ✅ DONE
- Playwright suite in frontend/e2e (84 tests, ~3 min, CI job "e2e"): real
  production build + real API on a throwaway SQLite DB seeded by
  `manage.py seed_e2e` (refuses to run unless DEBUG=True and E2E_SEED=1 — it
  wipes the database). Specs: auth (login per role, wrong password, logout,
  silent refresh, revoked session, first-login password), roles (menus, every
  restricted URL per role), regions (lists, dashboard, direct links → not
  found, feed page, dropdowns, reports), flock (entries incl. duplicate /
  out-of-range / negative / high-mortality confirm OK+Cancel / over-mortality /
  over-stock, edit, delete, sale incl. over-sale, medicine, export), billing
  (close → bill → lock on screen and API → admin reopen with reason →
  revision 2 + history), farms (create, duplicate code, supervisor regions,
  edit, new flock), feed (order → mill sends → supervisor receives, dispatched
  lock, cancel, transfer, rates), users (generate → first login → reset →
  delete), Recycle Bin (entry + whole farm restore, billed farm refused),
  reports (all tabs, exports, admin reports, no page errors), phone (menu,
  daily entry, no sideways scroll).
- Settings: SQLITE_PATH (separate test DB) and THROTTLE_LOGIN_RATE env
  (production default 10/min unchanged).
- BUG-017 (main only): Chicken Center, Layer Farm, accounting and inventory
  APIs only required a login — a Feeds supervisor or the feed mill could read
  and change another business's sales, payments, P&L and balance sheet. Now
  admin-only (one check in core/authentication.py); "Switch Business" and the
  business switcher shown to admins only; others go straight to Feeds.
- BUG-018: opening another region's / a deleted farm showed a blank page
  forever; a flock showed raw "No Flock matches the given query." → clear
  "not found" messages with a way back. FarmDetail no longer calls the
  admin-only user list for supervisors.
- BUG-019: "Update Rate" for a week that already had a rate (e.g. correcting
  this Monday's rate) failed with raw JSON {"non_field_errors": …}. Saving
  now corrects that week's rate.
- BUG-020: several screens showed raw JSON or a generic "Failed" instead of
  the server's reason (farm form, feed order / transfer / rate forms, feed
  actions, closing a flock, setup, document upload) → readable messages.
- Noted, not changed: with all admin links the desktop menu wraps to two lines
  at 1280px wide (cosmetic).

### Status recheck: early-morning date bug + library security updates (BUG-021, BUG-022)  ✅ DONE
- BUG-021: every date field took "today" from `toISOString()`, which is the
  UTC date. Between midnight and 5:30 AM India time that is still yesterday,
  so a supervisor entering data early in the morning got yesterday as the
  default and could not pick today (max = yesterday); Chicken/Layer reports
  also started the month on the last day of the previous month. All 18
  screens now use `utils/dates.js` (local date). The server was already
  correct (Django runs on Asia/Kolkata).
  The browser tests had the same flaw (their "today" was UTC while the server's
  is IST → random failures 6 PM–midnight UTC, e.g. on CI); helpers now use the
  India date and the test browser runs in Asia/Kolkata like real users.
  Tests: utils/dates.test.js (1:30 AM and 1 Dec 2 AM cases), e2e
  early-morning.spec.js (browser clock at 1 AM IST).
- BUG-022: `npm audit` reported 5 vulnerable libraries (axios, react-router,
  follow-redirects, form-data — 4 high). Updated within the same major
  versions (lockfile only): axios 1.21.1, react-router 7.18.6. 0 left.
  Backend `pip-audit`: no known vulnerabilities.
- Found, not changed yet (next work item E20): the dashboard runs ~50 database
  queries per farm (3 farms → 166, 18 → 929); farm list ~41/farm, flock list
  ~38/flock, owner view ~23/farm. Fine today, slow at 100+ farms.

### Feed leakage detector (Insights #1)  ✅ DONE
- Supervisors record a physical **bag count** (BPSC/BSC/BFP) on the flock page
  ("Feed Bag Counts" → "+ Bag Count"); the app shows paper stock vs counted and
  the difference right away. One count per flock per day; only an admin can
  change or remove a count (it is evidence); counts lock with the bill; audited.
- Paper stock at a date = delivered + transferred in − transferred out −
  recorded as eaten, up to that date (core/feed_audit.py).
- Admin **Insights → Feed Audit** (/feed-audit): active flocks + flocks closed in
  the last 45 days, worst first, with feed value at risk (BillConfig feed ₹/kg):
  - Bags short: count below paper by ≥ 2 bags and ≥ 2% of feed received (high)
  - Bags extra: count above paper — feeding recorded that didn't happen (medium)
  - Above standard: recorded feed > 10% over the Cobb intake standard for the
    birds' ages and numbers while weight < 95% of standard (high) or not
    weighed (medium)
  - Left at close: paper stock left on a closed flock, never moved (high)
  - Count due: no count in 7 days, flocks 7+ days old (low)
  The report loads everything in a fixed number of queries (test proves it
  doesn't grow with the number of flocks).
- Menu: Feed Forecast / Owner View / Break-even moved into one **Insights** page
  (admin), which also fixes the admin menu wrapping at 1280px and leaves room
  for the next insight pages.
- Tests: backend test_feed_audit.py (24), vitest Insights/Feed Audit access,
  e2e feed-audit.spec.js (count → short → audit → filter → admin removes).

### Heat-stress forecast (Insights #2)  ✅ DONE
- Admin sets **one map point per region** (type it, or "Use my location") on
  the Heat Stress page → Region locations. Regions without a point are listed,
  never guessed.
- Weather: Open-Meteo hourly forecast (free, no key), 5 days, cached 2 hours
  per region; an outage shows a message, not an error. The production server
  needs outbound internet to api.open-meteo.com.
- Risk: livestock heat index THI = 0.8·T + RH/100·(T − 14.4) + 46.4 at the
  hottest hour → OK < 74 · Watch 74–78 · Danger 79–83 · Emergency ≥ 84; then
  birds 28+ days one level up, chicks under 14 days two down, EC shed one down
  — using the birds' age on each forecast day.
- **Heat Stress page** (/heat-stress): weather by region, every active farm ×
  5 days, and what to do at each level. Admin: all farms (Insights card);
  supervisor: their regions, reached from a **dashboard heat alert** shown when
  any of their farms is at Danger or worse in the next 3 days.
- WEATHER_FAKE=1 gives a fixed hot week (used by the browser tests).
- Tests: backend test_heat.py (29, incl. Open-Meteo parsing + cache, outage,
  region scoping, bad coordinates), vitest HeatBanner (3), e2e heat.spec.js (4).

### Chick quality by hatchery (Insights #3)  ✅ DONE
- Flock gets **hatchery** (from an admin-kept list), **dead on arrival** and
  **average chick weight**. Recorded in the "Place New Flock" form and editable
  on the flock page ("Chicks:" bar → Edit) while the flock is active. DOA is
  for hatchery quality only — not deducted from chicks placed, not in the bill.
  Checks: DOA ≤ chicks, chick weight 20–80 g, retired hatchery can't be picked
  for a new flock (old flocks keep theirs).
- Hatchery list: everyone except the feed mill can read it; only an admin adds,
  retires ("not used") or removes one; one with flocks can't be removed.
- Admin **Insights → Chick Quality** (/hatcheries): per hatchery for flocks
  placed in the last 90/180/365/730 days — first-week mortality (days 1–7,
  only flocks past week 1; Recycle-Bin entries excluded), flocks over the
  BillConfig first-week limit, DOA %, average chick weight, final mortality of
  closed flocks; verdict: above limit (high) / ≥ 0.5 pt worse than average
  (warning) / OK; click a hatchery for its flocks. "Not recorded" grouped last.
- Tests: backend test_hatchery.py (15), e2e hatchery.spec.js (5).

### Best day to lift (Insights #4)  ✅ DONE
- Admin enters the day's **market rate** (₹/kg live bird) on the Lift Planner
  page; saving a date again corrects it (20–500, not in the future). If none in
  the last 7 days the planner uses the weight-weighted rate of our own sales in
  the last 7 days; if neither exists it asks for today's rate.
- **Insights → Best Day to Lift** (/lift-planner, admin): every active flock
  aged 28–56 days, value of lifting today vs each of the next 10 days =
  birds left × projected weight × (price − grower charge/kg) − feed eaten
  meanwhile. Weight: last weighing carried on the Cobb curve at the same % of
  standard (standard if never weighed). Deaths: the flock's last 7 days (the
  standard rate otherwise). Feed: standard intake × birds at the latest BFP
  feed rate (or BillConfig). Price: flat, or "follow the trend" = half the
  recent 14-day change, capped at ±₹1.5/kg/day. Shows best day, extra ₹ vs
  lifting today, advice, and a day-by-day table.
- Sanity check (10,000 standard birds, flat price): ₹90 → lift now; ₹110 → a
  30-day flock is best around day 38; ₹130 → hold to the end of the window.
- Tests: backend test_lift.py (17), vitest access, e2e lift.spec.js (5).

### Page speed (E20)  ✅ DONE
- Cause: every flock figure (live birds, mortality, feed used, sales, medicine
  cost, feed stock, weight vs standard, water alerts, …) ran its own query, and
  pages computed 20–40 of them per flock, flock by flock.
- Fix: `core/prime.py` — `prime_flocks(flocks)` loads those totals for all
  listed flocks in ~8 grouped queries and stores them on each instance; the
  figures read from memory when primed. Un-primed flocks behave exactly as
  before (fresh queries), and serializers prime → serialize → unprime, so
  nothing ever shows stale totals after a save. Farm lists fetch all farms'
  flocks and supervisors at once; Dashboard, Owner View, Till-date, Feed
  Forecast, Break-even and Feed Stock load per-farm totals in grouped queries.
- Database queries per page (2 farms → 12 farms), before → after:
  Dashboard 115→623 ⇒ 34→32 · Farms 85→495 ⇒ 13→13 · Flocks 81→461 ⇒ 13→13 ·
  Owner View 51→281 ⇒ 13→13 · Till-date 26→116 ⇒ 16→16 · Feed Stock 14→64 ⇒
  9→9 · Feed orders 8→28 ⇒ 4→4 · Feed Forecast 10→40 ⇒ 12→12 · Break-even
  12→52 ⇒ 12→12.
- Proof nothing changed: the old and new code produced byte-identical JSON
  (timestamps aside) for 15 pages on the same messy dataset (deleted entry,
  transfers, pending orders, closed + billed flock, unpriced sale).
- Tests: test_page_speed.py — query count must not grow from 2 to 12 farms on
  10 pages; every primed figure equals its un-primed value (incl. a flock with
  no data, a Recycle-Bin entry, a closed billed flock); primed figures need 0
  queries; a saved entry shows up at once on detail and list.

### Settings → Features: switch Feed Audit and Best Day to Lift on/off  ✅ DONE
- New admin **Settings** page (user menu, top right → Settings). "Features"
  lists each switchable feature with what it does and what turning it off
  does, an on/off switch, and who changed it last.
- Switchable now: **Feed Audit (bag counts)** and **Best Day to Lift**. Both
  start on. Adding another feature = one entry in `core/features.py`.
- Off means: screens hidden for everyone (Insights card, the page shows "turned
  off" with a link to Settings for the admin, bag counts gone from the flock
  page) and the API refuses (403 "… is turned off. An admin can turn it on in
  Settings → Features."). Data already saved (bag counts, market rates) is
  kept and comes back when switched on. Every switch is in the audit log.
- BUG-023 (browser tests): switching user inside one test could leave the
  previous user in browser storage (their page was still loading and wrote it
  back), so the admin was briefly treated as a supervisor and redirected →
  random failures. `loginAs` now clears storage first (32/32 repeated runs).
- Tests: backend test_features.py (7), vitest Settings.test.jsx (3), e2e
  settings.spec.js (4).

### Who gets the next chicks — grower ranking + placement plan (admin only)  ✅ DONE
- **Insights → Who Gets the Next Chicks** (/grower-ranking), admin only, with
  its own on/off switch in Settings → Features (starts on).
- Score 0–100 per farm from its last 4 settled (billed) flocks in 2 years,
  using the bill's final numbers: FCR 45%, mortality 35%, consistency (spread
  of FCR between cycles; one cycle = middle) 20%. Each part is a percentile
  among your scored growers (best = 100). Farms with no settled flock are
  listed separately as new growers. Click a grower for its cycles.
- Availability: a farm can take chicks when it has no running flock, its last
  flock is billed, and it was settled at least N rest days ago (default 14).
- Plan: enter chicks available (+ rest days, region) → free farms filled in
  score order, then new growers; each gets its capacity, or the chicks left
  when that is within the ±5% capacity rule, else it is skipped; chicks that
  fit nowhere are shown as left over.
- Tests: backend test_placement.py (11), vitest access, e2e
  grower-ranking.spec.js (4).

### System Health page (admin, E16)  ✅ DONE
- **Settings → System Health →** (/system-health), admin only. Overall
  status, then a card per check (✓ / ! / ✕ / i):
  - Database: answering + size.
  - Backups: last nightly backup from deploy/backup.sh's last_backup.json —
    OK ≤ 26 h, "needs a look" ≤ 50 h, "needs action" if older or FAILED;
    "not set up on this computer" on the Mac. docker-compose.yml now mounts
    ${BACKUP_DIR:-/root/backups} read-only into the backend for this.
  - Errors (24 h): server + screen errors. ERROR logs are now also stored in
    the database (core/error_log.py, newest 500 kept, never breaks a request).
  - Yesterday's daily entries: active flocks missing one, by farm.
  - Weather (Heat Stress): forecast service reachable?
  - Switchable features: which are on/off.
  Then the 20 most recent errors and "Who is active": each user's last
  sign-in, last change and changes in 7 days.
- Sign-in now records "last login" (wasn't recorded before).
- Tests: backend test_system_health.py (15), vitest access, e2e
  system-health.spec.js (3).

### Access audit #2 + company costs / PAN admin-only (BUG-024 … BUG-026)  ✅ DONE
- Probed every API endpoint (185 on main, 99 on release) as admin, Zone-A
  supervisor, feed-mill user and signed out (reads), plus a POST to every list
  endpoint (writes). No other-region data, nothing for signed-out users,
  every admin page / Settings / Insights refused for non-admins, and writes
  limited to each role's own work. Decided with Sai:
- BUG-024 Supervisors saw company costs → now hidden for everyone but the
  admin, from every API response in one place (core/redaction.py middleware):
  bill production cost + chick/feed/medicine/admin cost + avg selling price +
  config snapshot; feed prices, total feed cost, total sale amount and cost
  per kg in dashboard/reports/farm history; Cost/Kg column in the monthly
  Excel. Kept: the grower's payment (growing charges, incentive, recoveries,
  TDS, net payable), birds/feed/weights/FCR, their own sale rates and
  medicine costs. The Feed rates list is refused for supervisors (admin and
  the feed mill keep it). Screens hide those columns/cards instead of showing
  blanks; Feed Stock no longer loads prices for supervisors (it would have
  broken the page).
- BUG-025 Grower PAN visible to supervisors → admin only (screens + API);
  "has a valid PAN" yes/no kept.
- BUG-026 A supervisor saving a farm sent PAN too → now ignored for
  non-admins, so they can't change or clear it.
- Kept as is (Sai's call): region names list visible to supervisors.
- Tests: backend test_company_costs.py (7, incl. "no hidden field anywhere in
  15 supervisor pages"), access matrix updated, e2e company-costs.spec.js (4).

### UI redesign 1/3 — Style B foundation: sidebar app frame + design system (+ BUG-027)  ✅ DONE
- Sai picked Style B ("control room") from the mockups.
- New app frame (components/AppShell.jsx, styles/shell.css): navy sidebar
  with grouped navigation (Operations / Analysis / Admin — only what the
  role can use), user menu at the bottom (Settings for admin, Change
  Password, Logout; opens on hover or tap), slim top bar with farm search
  (opens Farms filtered, ?q=) and the alert bell. Phones: the sidebar slides
  in from the menu button. Chicken Center and Layer Farm (main) use the same
  frame with their own groups. Line icons (components/Icon.jsx) replace emoji.
- Design system (styles/theme.css, loaded last): IBM Plex Sans + Plex Mono
  for figures, teal accent (white-label: VITE_BRAND_PRIMARY_COLOR), cool
  grey ground, flat bordered panels, compact tables, status chips
  (.chip-ok/warn/danger/info), .panel/.panel-head. Every existing page picks
  it up; key screens get redesigned next.
- BUG-027: "Water:feed ratio low" was shown on every flock where water
  wasn't recorded (0 L counted as "drank nothing"). Water 0 = not measured:
  no ratio, no alarm.
- Tests: vitest AppShell (4), water test, e2e helpers read the sidebar; all
  browser tests pass on the new frame.

### UI redesign 2/3a — Control-room dashboard (+ BUG-028)  ✅ DONE
- Dashboard rebuilt in Style B: key figures with 14-day trend lines (live
  birds, mortality, daily entries done/due, feed used, feed on farms + pending
  orders; feed rates admin-only), Regions panel, Alerts panel, and a
  "Flocks on the ground" table — age, live, mortality %, weight vs standard,
  feed on farm, last entry and a NEXT ACTION per flock (Close & bill / No
  entry for N days / Daily entry due / Order feed / On track), worst first.
  Empty farms listed under the table. Phones: two figures per row, flocks as
  cards.
- Backend: core/control_room.py adds the figures to /api/dashboard/ from the
  already-primed flocks (no extra per-flock queries).
- Shared UI pieces: components/ui.jsx (StatTile, Sparkline, Panel, Chip,
  Meter), utils/format.js (fmtNum, fmtDate).
- BUG-028: a farm's rest period (Who Gets the Next Chicks) and the owner
  dashboard's "closed in period" took the bill's date from its UTC time, so a
  bill settled between 00:00 and 05:30 IST counted from the day before. Now the
  Indian date. Tests also failed in that window (they worked out "today"
  before Django set the clock to IST); conftest sets IST first.
- Tests: test_control_room (4), e2e dashboard.spec (2); all suites pass.

### UI redesign 2/3b — Farms as a table  ✅ DONE
- Farms page is now one table: farm (name, code, owner, place), region, shed,
  capacity, status chip (Running · day N → opens the flock; Sold out · bill
  due; Empty), live birds, mortality %, batches, supervisors.
- Filters: All / Running / Empty with counts, region (when there is more than
  one), search across code, name, owner, region, place and supervisor. All
  kept in the address (?status=&region=&q=), so the top-bar search and
  bookmarks open the same view. Phones: one card per farm.
- Tests: e2e farms-table.spec (2).

### UI redesign 2/3c — Flock page with tabs  ✅ DONE
- Breadcrumb (Farms / farm / flock placed …), status chip next to the title
  (Active · day N / Sold out · bill due / Closed), actions on the right.
- Tabs, kept in the address (?tab=): Overview · Daily entries · Sales · Feed ·
  Health · Documents, with counts. After saving an entry, sale, medicine or
  feed order the matching tab opens, so the new row is in view.
- Overview: four key figures (live birds, mortality with trend, FCR + EPEF,
  weight vs target), body-weight vs Cobb standard and mortality charts,
  and a side column with the summary, performance score and chick quality.
  Feed tab: flock stock, schedule progress, feed-by-type chart, bag counts.
  Health tab: water warnings and medicines. Charts restyled to the theme.
- No change to forms, saving, billing or permissions.
- Tests: tabs e2e; flock, feed-audit, settings and recycle-bin tests open
  the right tab. 127 browser tests pass.

### Billing rate cards (no code change when rates change)  ✅ DONE
- Asked for: the bill formula was hardcoded; the new Jangaon card (effective
  1 Nov 2026) uses a different growing-charge rule. Make rates a setting.
- Rate cards: BillConfig is now a list of named, dated cards (name, effective
  from, notes). Settings → Billing Rates: add a card (copied from the latest),
  edit, copy, make default, delete (not the default, not one used by a bill).
  A live "check" shows the growing charge at ₹90/93/95/98/102 cost.
- Two growing-charge methods, chosen per card:
  - Standard (new card): standard charge ± % of (standard cost − actual
    cost) — separate up/down %, minimum, optional maximum; same for all
    grades. ₹8.50, ₹95, 50%/50%, min ₹5.50: cost 93 → 9.50, 98 → 7.00,
    102 → 5.50.
  - Margin & grade (old cards): selling price − cost, ± % by grade. Unchanged.
- New card fields: medicine at actual for every farm, standard avg body weight.
- Billing: the card in effect on the flock's placement date is used by
  default; an admin can pick any card in Close & Generate Bill and sees a
  preview (growing charge, incentive, recoveries, net payable, after TDS)
  before anything is saved (/bill-preview/, rolled back). Supervisors always
  get the placement-date card. The bill records its card (rate_card + name,
  method and rule in the snapshot) and shows "Rate card" and the rule.
- Existing card renamed "Original rates" by the migration; old bills unchanged.
- Tests: test_rate_cards (14), e2e rate-cards.spec (3); all suites pass.

### Supervisors cover for each other; regions only for performance  ✅ DONE
- Asked for: any supervisor can view and enter data for any farm (someone covers
  when the responsible supervisor is on leave); regions only for metrics and
  reports; keep a log of who entered a farm's figures each day.
- Access (core/access.py): supervisors see every farm; UserProfile.can_edit_farm
  is true for any supervisor (entries, sales, medicines, feed orders/transfers,
  bag counts, documents, new flocks, close & bill). A farm's own details and
  deleting it stay with its region's supervisor (can_manage_farm) or admin.
  Admin-only items (company costs, PAN, billing rates, users…) unchanged.
- Regions = performance scope: dashboard, reports (monthly + Excel, region,
  till date) and the heat warning open on the supervisor's regions; a
  "My regions / All farms" switch (?scope=all) shows everything. Admins have
  no switch (always all). The alert bell follows the dashboard default.
- Who entered: DailyEntry / Sale / Medication get entered_by and edited_by
  (set by the server, read-only to clients), filled in for older records from
  the change history. Shown as "Entered by" (and "edited by …") on the flock's
  entries, sales and medicines tables, and "by …" in the dashboard's last-entry
  column. No extra queries (page-speed tests unchanged).
- Users page explains what regions now do.
- Tests: test_entered_by (3), access matrix rewritten for the new rule
  (lists show every farm; dashboards/reports scoped; farm details still
  region-only), regions.spec rewritten (covering, scope switch, who entered).

### Edit window + admin approval of older changes  ✅ DONE
- Asked for: supervisors may change only recent records; older changes need an
  admin's approval with a reason; window configurable by admin (default 3 days).
- Settings → Rules (new, core/app_settings.py + AppSetting): "Edit window
  (days)", default 3 (today + 2 days before), 0 = no limit. Admin only to change.
- Daily entries, sales, medicines (core/edit_window.py, EditWindowMixin): a
  supervisor's add / change / delete dated before the window (or moving a
  record into it) returns "give a reason"; with a reason it becomes a
  ChangeRequest (values asked for + the record as it was) and nothing changes.
  Mistakes are shown at once, not at approval. Admins are never limited.
- Approve applies it as the supervisor's change through the same viewset
  checks (stock, live birds, bill lock); if it no longer fits, approval is
  refused with the reason and the request stays pending. Reject leaves the
  record. Each request records who asked, why, who decided and a note.
- Screens: reason dialog on the flock page (entries, sales, medicines, entry
  delete); "Waiting for admin approval" box on the flock; Approvals page in
  the admin menu (approve/reject, changes shown as "Mortality 3 → 9",
  recently decided list); dashboard alert + bell for the admin.
- Tests: test_edit_window (9), e2e edit-window.spec (4). Access-matrix and two
  e2e files that edit weeks-old entries turn the window off for themselves.

### Bill approval and payments (+ BUG-029)  ✅ DONE
- Asked for: supervisor closes → admin approves → payments recorded; part
  payments allowed.
- Bill.approval_status (pending / approved), approved_by / at / note. A bill an
  admin generates is approved at once; a supervisor's waits. Existing bills were
  marked approved by the migration (already settled).
- BillPayment (date, amount, mode bank/UPI/cheque/cash/other, UTR/reference,
  notes, recorded by). Kept on the flock, so payments survive a reopen and
  count against the re-generated bill (shown "on bill v1"). Only on approved
  bills; not above the balance; not dated before the bill; admin can remove a
  mistaken payment (change history keeps it).
- Bill: paid_total, balance_due, payment_status (unpaid / part / paid).
  /api/bills/?approval=…&payment=…; approve, add/remove payment endpoints.
- Screens: "Approval & payments" box on the bill (approve, record payment with
  the balance pre-filled, payments table, remove); Approvals page now lists
  bills waiting for approval and approved bills still to pay; dashboard/bell
  alert for bills waiting.
- BUG-029: the payment-date check read the bill's date in UTC, so a bill made
  just after midnight IST accepted a payment dated the day before. Now IST.
- Tests: test_bill_payments (5), e2e bill-payments.spec (3).

### Feed types configurable by admin (+ BUG-030)  ✅ DONE
- Asked for: feed types are BPSC / BSC / BFP1 / BFP2 now and will change; make
  them configurable; names as the admin sets them; no age-based schedule.
- FeedType (Settings → Feed types): permanent `key` (what records store) +
  editable code, name, colour, order, kg per bird, active. Admin adds,
  renames (BFP → BFP1 keeps all history), reorders, retires (kept on old
  records, not offered for new ones); delete only if never used; at least
  one active type. Everyone reads the list; only admin changes it.
- Storage: daily entries' three columns → DailyEntryFeed lines (any number of
  types per day); bag counts → bags {key: n}; orders / transfers / rates keep
  the key (fixed choices removed, validated against the list). Per-bird
  estimates moved from each flock to the feed types. Migration 0039–0041
  copies everything and is reversible (tested both ways on real old-style
  rows; running it back and forth no longer duplicates rows).
- No ages: the feed a flock is on = first type whose kg-per-bird isn't used up
  (last type = the rest); feed schedule shows each type against its amount;
  the forecast splits each day's feed by those amounts from what the flock has
  already eaten. Lift planner uses the last active type's rate.
- Every screen follows the list: daily entry (defaults to the flock's current
  feed; "+ Another feed" for two feeds in a day), order / transfer / rate
  forms, feed stock table and rate cards, flock stock bar, schedule, chart,
  entries table, farm page, bag counts, forecast, dashboard rates, approvals.
- Dashboard low-stock alert now uses the flock's own stock (incl. transfers).
- BUG-030: the flock's "Feed by Type — Cumulative" chart asked for fields the
  server never sent, so it was always empty. Rebuilt from the per-type data.
- Removed three report pages no menu or link reached (MonthlyReport,
  TillDateReport, RegionPerformance — the Reports page covers them).
- Tests: test_feed_types (6, incl. migration forward/back), forecast split
  test, all feed tests moved to per-type data; e2e feed-types.spec (3).

### BUG-031: Farms filters could undo each other  ✅ FIXED
- Found by CI (farms-table e2e, timing-dependent). Each filter change rebuilt
  the address from the copy of it the page had when it last drew, so quick
  changes (All → clear region → type a search) could bring back the region
  just cleared ("Zone-B + lakshmi" → no rows). First fix (build on the latest
  address) wasn't enough — the router doesn't chain quick updates. Final fix:
  filters are page state (always applied in order) and the address only
  mirrors them; a top-bar search arrives with a fresh searchId and replaces
  the search text. farms/regions/mobile e2e passed 48/48 on repeat.

### UI redesign 3/3 — remaining pages + supervisor phone mode  ✅ DONE
- New "Today's entries" screen (/entry): every flock needing today's entry,
  due first. Tap a farm → short form (mortality, culls, feed by type with
  stock shown, water, weight) → save → the next due farm opens. Done rows
  show who entered.
- Phone bottom bar (Today · Farms · Entry · Feed · Menu); hidden on computers.
- Restyled: Feed stock/orders/transfers (panels, status chips, empty fields
  hidden on phone cards), Users (role chips, region chips), owner dashboard
  alerts, farm page (current flock panel with tiles + feed stock line),
  login logo; phone page headers tightened.
- control_room rows now carry current_feed_type and feed_stock_by_type.
- Tests: e2e quick-entry.spec (4: bottom bar, save flow + stored values,
  stock error shown, no bar on desktop); farms/hatchery/mobile e2e and the
  Users vitest updated to the new markup. Backend, vitest 63, e2e 140 green.
- Bugs found: none (quick-entry form overflowed on phone during review —
  fixed before commit).

### UI redesign 3/3 (cont.) — reports and insight pages  ✅ DONE
- Restyled to panels, figure tiles, status chips and phone cards: Reports
  (view switch as a segmented control), Break-even, Feed forecast, Feed audit,
  Who gets the next chicks, Best day to lift, Chick quality by hatchery,
  Heat stress, System health, Recycle bin, and the bill page toolbar.
- Long explanations moved into a one-line page description; expandable rows
  (lift days, grower cycles, hatchery flocks) open inside the row on phones.
- Heat grids scroll sideways on phones with the farm name kept in view.
- Tests: feed-audit e2e uses the labelled Region select. Backend, vitest 63,
  e2e 143 green; phone and desktop screenshots reviewed.
- Bugs found: none.

### Layer Farm: new look + phone mode (start of release/layer)  ✅ DONE
- New branch plan: release/layer = Layer Farm only (like release/feeds-only),
  built from main. Shared WhatsApp sender moved from Chicken Center to
  core/whatsapp.py so Layer no longer depends on Chicken Center.
- Today screen (/layer): eggs and laying % today, entries done/due, eggs in
  stock (trays), 14-day egg trend; each flock shows today's status and who
  entered it.
- Phone mode: bottom bar (Today · Flocks · Entry · Sales · Menu) and
  "Today's entries" (/layer/entry): tap a flock → eggs, broken, feed, deaths,
  culls with live laying % → save → next flock opens.
- Restyled: flocks, flock page (laying % and feed-per-egg chart, production
  cards on phone), sales & purchases, feed mill, transactions, masters,
  reports, day close.
- Daily entry checks: no future date, not before placement, closed flocks
  take no new entries, broken ≤ eggs, eggs ≤ live birds; records who entered.
- Bugs found:
  - BUG-032: Layer used the server clock (UTC) for "today" and flock age —
    wrong between 00:00 and 05:30 IST. Now uses the India date.
  - BUG-033: Masters opened on a section that didn't exist (blank page until
    a tab was clicked).
  - BUG-034: Transactions could show the previous kind's list when switching
    quickly (a slow answer overwrote the newer one).
  - feed.spec e2e picked the order row by the text "33", which another row
    can contain; now matched on the farm and the quantity cell.
- Tests: backend layer_farm/tests (12); e2e layer.spec (5: today, phone
  entry + next flock + too-many-eggs error, flock production, egg sale from
  stock, supervisors kept out). e2e seed now includes a layer farm.

### Layer Phase 1 · step 1 — Sheds (admin setting; flocks stay the main unit)  ✅ DONE
- Decision (30 Nov): track mainly by flock; splitting a flock across sheds is an
  admin setting, off by default. Off = nothing about sheds shows anywhere.
- Shared settings (start of C4): rules now carry an `app` and can be on/off
  switches; each app's Settings page asks for its own (`?app=layer`); Feeds
  Settings shows only Feeds rules. New Layer Settings page (/layer/settings):
  the switch + the farm's sheds (add, capacity, not-in-use, remove if unused).
- With the switch on: place a flock across sheds (counts must add up, sheds on
  the flock's farm); daily entry per shed (one per shed per day; a single-shed
  flock needs no shed picked); move birds between sheds; live birds per shed;
  Today and quick entry go shed by shed ("1 of 2 sheds"); production per day
  adds the sheds together, or shows one shed.
- Switching off again goes back to one entry per flock; a day already entered
  per shed can't also get a whole-flock entry (and the other way round).
- Bugs found: Settings "Add shed" could wipe a name typed while the list was
  reloading (cleared after reload) — now cleared as soon as the save succeeds.
- Tests: backend layer_farm/tests/test_sheds.py (10); e2e layer-sheds.spec (5).
  Backend, vitest 63, e2e 153 green.

### Layer Phase 1 · step 2 — Roles per app (C1, shared core)  ✅ DONE
- New shared model AppRole (user, app, role) + core/app_access.py. The company
  admin owns every app; anyone else opens an app only through an AppRole
  (today: Layer manager). New global role "App staff" = no Feeds at all.
- Layer manager (decided 30 Nov): daily entries, flocks, sales/purchases, feed
  mill, masters, reports — money included. Owner only: undoing posted
  transactions, opening balances, shed set-up, settings, day close, users.
- Shared books (accounting/inventory) open to a manager only for their app's
  business: a business must be named, and a party/item/stock group of another
  business can't be read or changed. Units and account names stay open.
- Users page: "App staff" role and a "Layer Farm access" choice; the list shows
  each user's other apps. Single-app builds (release/layer) show Owner/Manager.
- Screens: manager lands on /layer; Day Close, Settings, Switch Business hidden;
  owner pages and Feeds pages send them back to /layer; Reverse and Opening
  Balances hidden.
- Note: the access checks live in the sign-in layer, so tests sign in with a
  real token (force_authenticate would skip them).
- Tests: core/tests/test_app_roles.py (20); e2e layer-roles.spec (5); e2e seed
  adds a Layer manager (meena). Backend, vitest 63, e2e 158 green.
- Bugs found: none.

### Layer Phase 1 · step 3 — One audit trail (C3, shared core)  ✅ DONE
- The shared AuditLog now covers every app: each row says its app (feeds,
  layer, chicken, or books), who did it, and before → after. Layer Farm, Chicken
  Center, accounting and inventory records are recorded automatically (line
  items inside a parent are left out); Feeds keeps its list as before.
- The accounting app's own log was merged in (migration copies every row with
  its business and time, then drops the old table). Voucher reversal is one
  "reverse" row; day close is recorded through the same trail.
- A layer setting is recorded under Layer, in plain words ("Track flocks by
  shed: on").
- API /api/audit-log/: owner only; filters app, date / date_from / date_to
  (India dates), person, kind, words; rows carry a plain label, the person's
  name and plain field names.
- New owner page Layer → Activity: today / 7 / 30 days, filter by person and
  kind, tap a row for before → after. The Activity page is shared — any app
  can show its own trail.
- Bugs found:
  - Audit signals fired for migrations' historical models, so a migration
    adding an audit column broke test-database set-up. Historical models are
    now skipped (they aren't user activity).
  - A serializer field named `field_names` clashed with DRF's own method;
    renamed `field_labels`.
- Tests: core/tests/test_shared_audit.py (8, including the merge migration);
  e2e layer-activity.spec (3). Backend, vitest 63, e2e 161 green.

### Layer Phase 1 · step 4 — Settings values (C4)  ✅ DONE
- Shared settings gain a `decimal` type and a `group` (the heading a setting
  sits under). Settings pages show groups; errors name the setting.
- Layer settings: Grade eggs (on/off), Edit window (days, default 3 — separate
  from the Feeds window), alerts: laying drop (points vs the flock's previous
  7 days, default 5), deaths (% of birds a day, default 0.1), feed intake drop
  (% vs previous 7 days, default 10). 0 turns an alert off.
- Tests: layer_farm/tests/test_settings.py (6); e2e layer-settings.spec (1).
- Bugs found: none.

### Layer Phase 1 · step 5 — Edit window and approvals for any app (C2)  ✅ DONE
- core/edit_window.py now serves any app: each app has its own window setting
  (Feeds edit_window_days, Layer layer_edit_window_days) and its viewsets are
  named in VIEWSETS. ChangeRequest gains app, subject and subject_id (the Feeds
  flock link stays, now optional).
- Layer daily entries: managers change or delete days inside the window at
  once; older days (and adding an old day) need a reason and wait for the
  owner. Approval applies it through the same checks; the audit trail shows
  the owner who approved, the request keeps who asked and why.
- Screens: flock page → Production → Edit on any day (change, delete); the
  reason box says "Needs the owner's approval". Waiting requests show on the
  flock page and on Today, where the owner approves or rejects.
- /api/change-requests/?app=layer for anyone with a Layer role; app staff get
  no Feeds requests.
- Bugs found: the reason box sat inside the edit form — a form inside a form
  submits the outer one, so the reason never went. Moved outside.
- Tests: layer_farm/tests/test_edit_window.py (6); e2e layer-edit-window.spec (3).

### Layer Phase 1 · step 6 — Egg grading (L7)  ✅ DONE
- Grades (Large, Medium, Small, Double yolk, Dirty to start) are kept on Layer
  Settings → Egg grades by the owner; a used grade is marked not in use rather
  than removed. Everyone in Layer can read the list.
- With "Grade eggs" on, the daily entry (phone quick entry, flock page, entry
  editor) asks for good eggs per grade; eggs laid = graded + broken and is
  worked out on screen. An entry made before grading keeps its single eggs
  figure and is edited that way.
- Egg stock is kept per grade (eggs entered before grading show as Ungraded);
  Today shows stock by grade. An egg sale picks a grade and is checked against
  that grade's stock.
- Bugs found: saving the Rules page wrote every setting, so the activity log
  showed settings nobody changed, and a first-time setting was logged twice.
  Now only changed values are written, once.
- Tests: layer_farm/tests/test_grading.py (11), core shared audit (+1);
  e2e layer-grading.spec (4).

### Layer Phase 1 · step 7 — Production tracking (L3)  ✅ DONE
- Flocks record their age when placed (weeks): 0 for chicks reared here,
  e.g. 17 for point-of-lay birds bought in. Every age, week and "day" figure
  counts it.
- Daily entry gains an optional egg weight (g, from a sample; 20–100).
- Flock → Production has Daily / Weekly. Weekly gives, per week of age (and
  per shed with the shed filter): eggs, laying % (eggs per live bird-day),
  eggs per hen housed (to date), feed per bird a day, feed per egg, feed per
  dozen, egg weight, losses with % of birds, live birds; a chart of laying %
  and eggs per hen housed. New tiles: eggs per hen housed, feed per dozen,
  egg weight, peak week.
- Tests: layer_farm/tests/test_production.py (4); e2e layer-production.spec (3).
- Bugs found: none.

### Layer Phase 1 · step 8 — Drop alerts (L4)  ✅ DONE
- Today shows "Needs a look": each active flock (each shed when tracked by
  shed) checked on its latest day — today, or yesterday if today isn't in —
  against its own previous 7 entered days:
  - laying drop of the set points or more (urgent when it is 2 days running),
  - deaths above the set % of the birds that started the day,
  - feed per bird down by the set % or more.
  Each says what happened in words and opens the flock. Margins are in Layer
  Settings → Alerts; 0 turns one off. Under 3 earlier days: no comparison.
- The day-by-day production figures now come from one place
  (layer_farm/production.py), used by the report and the alerts.
- Tests: layer_farm/tests/test_alerts.py (12); e2e layer-alerts.spec (3).
- Bugs found: none.

### Layer · after Phase 1 review
- Grading starts the day the admin switches it on: off is normal (just the
  egg count); on, entries for that day onward are by grade, and a late entry
  for an earlier day stays a plain count. Settings shows "On since <date>".
  The start day is when the value last changed (re-saving the page leaves it).
- Deaths alert margin confirmed as the admin's setting (managers can't change it).
- CI fix: regions.spec clicked "Region" and also matched "My regions" — exact match.
- Tests: test_grading.py (+2); e2e layer-grading.spec (+1).

### Layer Phase 2 · C10 — Receivables and payables (shared core)  ✅ DONE
- accounting/services/receivables.py, for any app: a party's bills (vouchers
  that put money on their account) and payments; a payment set against picked
  bills (BillAllocation) counts there first, the rest pays the oldest bills.
  Worked out on read, so reversing a voucher needs no clean-up.
- Ageing per party: 0–30, 31–60, 60+ days, advance, total, overdue (past the
  party's credit days), over credit limit. Receivable and payable sides.
- Parties gain credit limit and credit days (only the owner sets them). A
  Layer egg sale that would go over the limit is refused; the owner can allow it.
- WhatsApp statement / payment reminder listing each open bill, signed with
  the business's own name; shows the text and an "Open in WhatsApp" link while
  WhatsApp isn't connected.
- API: /api/accounting/reports/ageing/, parties/<id>/open-items/,
  parties/<id>/statement/. Layer collections and payments take
  `against: [{bill, amount}]`.
- Layer screens: Accounts → "Who owes what" (ageing, open bills, statement,
  reminder, owner's credit terms); Collection / Payment show the party's open
  bills to set the money against.
- Bugs found: recording a Layer collection crashed on Postgres (row lock on an
  outer join: "FOR UPDATE cannot be applied to the nullable side of an outer
  join") — collections couldn't be saved on the live database. Fixed.
- Tests: accounting/tests/test_receivables.py (14); e2e layer-receivables.spec (3).

### Layer Phase 2 · C8 — Invoices and bills (shared core)  ✅ DONE
- New app `invoicing` (sits above accounting and inventory, which stay
  independent): Invoice + lines (item or description, qty, unit, rate,
  discount, amount, account). create_invoice() posts the voucher and any stock
  in one go and checks the customer's credit limit (C10); cancel_invoice()
  reverses both (apps register a hook to undo their own records — Layer's egg
  sale / purchase). Numbers per business, kind and financial year:
  SRL/26-27/0001 for sales, SRL-B/26-27/0001 for bills (prefix per business,
  env INVOICE_PREFIX_<BUSINESS>). Due date from the party's credit days.
  Paid / part paid / unpaid comes from C10.
- Layer: every egg sale is now a sales invoice and every purchase a supplier
  bill (with the supplier's own bill no.). The egg-sale WhatsApp is the
  invoice ("Sale: 10 trays kg" wording fixed).
- Screens: Accounts → "Invoices & bills" (list with paid status, filter; form
  for other sales and bills with lines — spent hens, manure, transport…);
  A4 invoice page (print, send on WhatsApp, owner cancels); Transactions link
  each egg sale and purchase to its invoice.
- API: /api/invoicing/invoices/ (list, create), <id>/send/, <id>/cancel/ (owner).
- Tests: invoicing/tests/test_invoices.py (11); e2e layer-invoices.spec (2).

### Layer Phase 2 · C12 — Cost centres (shared core)  ✅ DONE
- accounting.CostCentre (flock, shed, batch, vehicle, other; parent for
  roll-up; linked to an app record by source_module/source_ref). Any voucher
  line can carry one (post_voucher lines take 'cost_centre'; reversals keep it);
  invoice lines too.
- Profit per centre: income on income accounts, costs on expense accounts plus
  asset accounts tagged to it (a flock's cost-to-date held as Flock Cost WIP);
  children roll into parents; untagged shown as one row. Reversed vouchers out.
- Layer: every flock is a cost centre (made, renamed and closed with it). Egg
  sales, chicks, feed, medicine and expenses are tagged; an expense split across
  flocks becomes one line per flock. A migration tags existing history the same
  way (split expenses split into per-flock lines, same voucher and total).
  The flock's own cost lines and its centre agree (tested).
- Screens: Reports → "By flock" (income, costs, profit per centre); Settings →
  Other cost centres (owner adds a tractor, a shed…); the other-sale/bill form
  picks a flock or centre.
- API: /api/accounting/cost-centres/ (owner changes), reports/cost-centres/.
- Bugs found: Reports kept the answer of whichever tab's request finished last,
  so switching tabs quickly could show the wrong report. Only the latest
  request fills the page now.
- Tests: accounting/tests/test_cost_centres.py (6); e2e layer-cost-centres.spec (2).

### Layer Phase 2 · C11 — Stock valuation and counts (shared core)  ✅ DONE
- Stock movements carry their cost (value): what was paid for stock in;
  average cost × qty for stock out (worked out when not given). Average cost =
  everything paid for stock brought in (purchases, production) ÷ quantity, up
  to a date; stock from a cancelled bill drops out.
- Stock value per item (qty, average cost, value) and in total.
- Closing stock: for businesses that book purchases as expenses (Layer; env
  PERIODIC_STOCK_BUSINESSES), the P&L shows opening and closing stock at
  average cost and the balance sheet shows stock on hand — the books now count
  feed and medicine still in the store. (Accounting gets the value through a
  hook filled by inventory; it still never imports it.)
- Physical count: book vs counted per item; a shortfall goes out as shrinkage,
  an excess comes in, both at average cost; each count is kept with its lines.
- Reorder level per item (owner sets it); Today shows "Low stock" alerts.
- History: a migration fills in the cost of Layer stock already moved (from
  purchases, bills, feed batches, feed to flocks, medicine applied, reversals)
  and of Chicken Center purchases.
- Screens: Farm → Stock (value, average cost, reorder levels, count stock,
  past counts); Reports P&L shows opening/closing stock.
- API: /api/inventory/stock-value/, /api/inventory/counts/ (GET, POST).
- Tests: inventory/tests/test_valuation.py (9); e2e layer-stock.spec (3).

### Gap fix 1 — Layer stock booking; P&L the standard way  ✅ DONE
- The P&L now reads: Revenue − Cost of goods sold (opening stock + purchases −
  closing stock) = Gross profit − Operating expenses = Net profit, with
  margins. Accounts carry a P&L group (cost of goods sold, operating,
  charged-to-flocks); purchases of feed inputs, medicine, vaccine, premix and
  chicks are cost of goods sold. The older keys stay for Chicken Center.
- Layer no longer credits stock accounts nothing ever filled (Raw Material,
  Finished Feed, Stock in Hand) or holds flock cost as an asset (Flock Cost
  WIP): a feed batch moves only stock (memo voucher); feed and medicine a flock
  uses are charged to it ("… used by flocks", tagged to the flock) against one
  offset line, so the business P&L is untouched and the flock's profit uses the
  same formula (egg sales − chicks − feed and medicine used − its share of
  expenses). The balance sheet shows stock on hand once, at average cost.
- Profit by flock: a "Shared" row takes costs not charged to a flock and the
  stock change, so the rows add up to the P&L's net profit (tested).
- History re-booked by migration (same dates, amounts and flock tags).
- Chicken Center's shrinkage still credits Stock in Hand — left for Phase 4,
  when it moves to the same method.
- Tests: accounting/tests/test_pnl.py (4); e2e layer-stock P&L check.

### Gap fix 2 — One record each  ✅ DONE
- Egg-sale paid status (paid / part / pending, amount due) is read from the
  core's receivables (C10); Layer's own bill matching (Allocation, amount
  received, status, collection advance) is gone.
- A flock's earnings and costs are its cost centre in the books (C12): total
  cost, cost breakdown, the costs list and net position (sales − costs) all
  read from there; Layer's flock-cost lines (FlockCost) are gone. Net position
  now counts every sale tagged to the flock (e.g. spent hens), not just eggs.
- Migration carries the old records over first: Layer's collection-to-bill
  matching becomes core bill allocations; any flock cost that wasn't tagged
  becomes a charge to the flock (with its offset). Tested by stepping the
  database back, writing old-style records and migrating forward.
- Tests: layer_farm/tests/test_migrations.py (1), test_layer.py (+1).

### Gap fix 3 — Frontend lint clean, and checked in CI  ✅ DONE
- 33 lint errors → 0 (3 old dependency warnings left). Most were pages setting
  "loading" inside an effect's body; they now load through one small hook
  (utils/useLoader.js) that runs after the render and drops a slow, replaced
  answer (stale tab results can't overwrite newer ones on those pages either).
  Also: a trend badge made as a component during render (remounted every
  time), skeleton widths from Math.random during render, sign-in check that
  used logout before it existed, unused imports and variables, empty catches.
- CI runs `npm run lint` before the unit tests.
- No behaviour change: backend, vitest 63, e2e 186 green.

### Layer Phase 2 · L14 — Spent hens and flock close-out  ✅ DONE
(built by Sonnet from an Opus brief; reviewed by Opus)
- Sell spent hens from a flock (or one of its sheds) by kg or per bird: a
  sales invoice (Cull Hen Sales) tagged to the flock's cost centre, checked
  against the trader's credit limit. The birds leave the flock's (and shed's)
  count; laying % after the sale uses the birds still there.
- Owner closes a flock once no birds are left (date not in the future or
  before its last entry or sale); its cost centre is retired. Reopen undoes it.
- Flock report (closed flocks, or "report to date"): birds (housed, deaths,
  culls, sold, livability), eggs (total, per hen housed, peak and average
  laying), feed (per egg, per dozen), and money the same way as the P&L —
  revenue (eggs, spent hens) − costs = profit, per egg and per bird housed.
  Printable.
- Transactions gets a "Bird sales" tab; flocks show their closing date.
- API: /api/layer/bird-sales/, flocks/<id>/report/, flocks/<id>/close/ and
  /reopen/ (owner only).
- Review fixes: the bird count is checked with the flock locked (two sales at
  once can't sell the same birds); a spent-hen sale on a closed flock can't be
  undone until the flock is reopened (it would bring birds back to a closed flock).
- Tests: layer_farm/tests/test_spent_hens.py (23); e2e layer-spent-hens.spec (3).

### Working with Claude Code on this computer
- CLAUDE.md: the businesses, the shared core, branches, the work routine (plan → build with tests
  → check-all → WORK_LOG → carry to release/layer → push → CI), the rules settled with the owner
  (profit formula, Layer stock booking, one record each, roles, admin switches), code conventions.
- .claude/settings.json: model `opusplan`; the test scripts run without asking; force-push and
  reading .env files are refused.
- scripts/: dev-setup.sh (venv, npm, Chromium, test Postgres, second checkout for release/layer),
  test-db.sh (Postgres 16 on 5433 via Docker or Homebrew), test-backend.sh / test-frontend.sh /
  test-e2e.sh / check-all.sh (what CI runs), carry-to-layer.sh (cherry-pick to release/layer,
  dropping files release doesn't have, listing real conflicts).

### Docs reorganised; two deployment gaps fixed
- README rewritten as a front page (businesses, branches, layout, getting started, docs index).
  New: docs/ARCHITECTURE.md (apps and shared core, dependency direction, access control, API map,
  frontend), docs/LAYER_FARM.md (what the Layer app does, roles, switches, profit, a flock's life),
  docs/DEVELOPMENT.md (set-up, tests, branches and carrying to release/layer, migrations,
  conventions, branding), docs/DEPLOYMENT.md (server, updating, settings, backups, local
  production build). ACCOUNTING_DESIGN.md gains §14 "the core as built". frontend/README no longer
  the Vite template. CLAUDE.md points at the docs.
- Bug: the server's docker-compose passed no WhatsApp settings to the backend, so an Interakt key in
  .env would never be used. Now passed (provider, key, names per business); blank values fall back
  to the defaults (also for invoice prefixes).
- Bug: nothing loaded the chart of accounts or units on a server — a fresh Layer deploy would fail on
  its first sale. The backend now runs seed_accounts and seed_units (both only add what's missing)
  after migrations on every start.

### Layer review fixes (owner-only flocks and farms, corrections, counts, books)
- Flocks and farms: placing, editing and deleting is the owner's (403 for managers, enforced in the viewsets).
  A flock's status is read-only (close / reopen only); its birds can't change once entries, sales or shed
  placements exist; a flock with entries, sales or money can't be deleted.
- Daily entries: a correction is checked like a new one (closed flock, live birds with the entry's own
  losses added back, per shed). A graded day can't have eggs / broken changed without grades; grades already
  on the entry stay valid when retired.
- Counts: a spent-hen sale is also checked against the flock's live birds; a lone shed is used when none is
  given; a shed move can't be deleted if it leaves a shed below zero; sheds with moves out or sales can't be deleted.
- Books: Layer sales / purchases only take Layer parties and items; feed cost ignores reversed batches; a feed
  batch whose feed went to flocks can't be reversed; costs and sales refuse closed flocks and future dates (eggs
  of a closed flock can still be sold; the sale locks the flock); bad numbers are a 400 in every view; stocked
  purchases need an item; migration 0009 books un-taggable old costs to OTHERUSED (not "medicine").
- Alerts: deaths alert counts culls too. Serializers return is_reversed everywhere.
- Screens: Balance Sheet and Cash Book drawn, by-flock total counts top-level rows only; flock page entry asks
  for a reason when back-dated; delete entry asks first; party credit limit / days (owner); no double submits;
  commas stripped from numbers; open-bills race fixed; flock / farm buttons hidden from managers.
- Also done: `seed_accounts` has OTHERUSED (FLOCK group); turning off "track by shed" is refused while an active
  flock is split across sheds (core/app_settings.py GUARDS, registered by layer_farm/apps.py).

### Shared books and access review fixes (from the Opus review, Dec 2026)
Access:
- /api/invoicing/ was outside the app gate — any signed-in Feeds user could list or create invoices of any
  business. Now gated like accounting and inventory.
- The gate checked ?business= while views used the body's business: a manager could write into another
  business by naming theirs in the URL. Every named business is checked; a URL/body mismatch is refused.
- Units and the chart of accounts are read-only for non-owners (a manager could retype an account or a unit's
  factor for every business). Account balances are scoped to the business asked for.
- Party statements are gated by the party's business (and 404 for unknown parties).
- A party, item or stock group can't be moved to another business; control-account changes and credit terms
  (also on create) are owner-only.
Money and stock:
- Units convert only within their family (a bag item bought as "100 kg" was recorded as 100 bags).
- Stock movements and counts obey the book lock (a count inside closed books changed that period's profit).
- Profit by flock with only a start date, and the combined (all-business) P&L and balance sheet, now count
  stock correctly. Cost-centre rows say whether they are top-level (totals add those only).
- Invoice discounts and amounts are rounded to paise, and post_voucher rounds each line before the balance
  check (on Postgres a three-decimal discount could store an unbalanced voucher).
- Known limit: overdue days use the party's current credit days, not the invoice's own due date.
Tests: accounting/tests/test_access_and_money_fixes.py, inventory/invoicing additions (17, each failing on the
old code); layer_farm/tests/test_review_fixes.py; e2e layer-review-fixes.spec.

### Decision: L12 feed phases parked
- Owner: feed formulas change too often for phases to be worth tracking. Parked like L9; if ever built, an admin
  switch, off by default. Feed batches already record their ingredients and cost per kg.

### Plan: finish the accounting core before Layer Phase 3
- Owner's decisions: full GST in the core, switched per business (all sales nil-rated today; GST on
  purchases becomes cost); post all Feeds history; Tally XML export; bank reconciliation by ticking.
- Plan and order in `docs/ACCOUNTING_CORE_PLAN.md`: C7 → C9 → C13a → Chicken Center periodic → Feeds → Tally.

### Plan change: the core works like Tally
- Owner: Tally's group tree and reports with drill-down, all Tally voucher types (contra, credit/debit notes,
  orders, delivery/receipt notes, stock journal, memo, reversing journal), and Tally-style keyboard entry.
  No Tally export — the CA works from the app's reports and Excel/PDF downloads. Order now: C7 → groups →
  voucher types → GST → bank → reports → Chicken Center periodic → Feeds history → keyboard entry.

### B1: businesses as settings (accounting core)
- Each business now has its own settings in the app (Settings → Business details): name, legal name, address,
  state, phone, PAN, GSTIN, invoice and supplier-bill number starts, WhatsApp name; and, behind a confirmation,
  how stock is treated and whether it is GST-registered. Owner only; a Layer manager can read Layer's.
- Filled from the server's current settings on upgrade: numbers (SRL/…, SRL-B/…), stock treatment, WhatsApp
  names and every report stay as they were. The old environment variables are read once, then retire.
- Printed invoices take their heading (name, address, phone) from these settings, not from the build's brand
  name, and say "Invoice" unless the business is GST-registered ("Tax invoice").
- A business code that doesn't exist is now refused everywhere one is accepted (it used to be stored or give
  an empty report).
- Number starts can't be shared between businesses or between invoices and bills; the financial year's first
  month can't change once there are entries.
- Bugs found: Layer payment receipts on WhatsApp were signed with the Chicken Center's name; the Mac's test environment was Python 3.9 / Django 4.2 against the project's 3.12 / 5.2 (rebuilt).
- Tests: accounting/tests/test_businesses.py; e2e layer-business.spec.js.

### B2: account groups (accounting core)
- Every ledger now sits in Tally's group tree (Capital Account, Current Assets → Cash-in-Hand / Bank / Stock-in-Hand /
  Sundry Debtors, Sales Accounts, Purchase Accounts, Direct and Indirect Expenses …). New screen: Chart of
  accounts (owner) — add your own groups, rename, move, delete empty ones, move a ledger between groups.
- No figure moved: the upgrade filed each ledger without changing its type or profit-and-loss group; trial
  balance, P&L and balance sheet on the sample farm are identical before and after (also checked by a test with
  hand-worked figures, including a ledger the owner had set up differently).
- A ledger's type and profit-and-loss group now come from its group, so they can't disagree. Income put in
  Indirect Incomes shows as "Other income" below gross profit (nothing uses it yet).
- Moving a ledger so its type changes asks first; built-in ledgers (Cash, Debtors, Egg Sales …) can't change
  type, flock charges stay in "Charged to flocks", a business's own group takes only its ledgers.
- Milling is in Indirect Expenses, not Direct (Direct would move it into cost of goods sold and change gross
  profit) — the owner can move it.
- Bugs found: the Layer migration test checked results with today's models while the books' tables were at an
  old step; it now finishes migrating first.
- Tests: accounting/tests/test_groups.py (+ layer_farm migration test adjusted); e2e layer-accounts.spec.js.

### Fix after B2: the groups list shows only your own businesses' groups
- Asking for account groups without naming a business used to list every business's groups to anyone with an app
  role. A manager now sees the shared tree and their own businesses' groups; the owner still sees all.
- Test added in accounting/tests/test_groups.py.

### Step 3: the flock report (accounting core)
- A flock's page → "Report to date" now gives the full report for any date, with a second column for a chosen
  period: birds, eggs, feed, costs by head (each per bird and per egg, and opening to its entries), income, money
  received and still due by customer and age, profit, money tied up, payback, cost and break-even egg rate.
- Reports → Farm report: the same for one farm or all, added up from the flocks.
- Profit on the report is the flock's row in Reports → By flock. No figure in the books changed; no migration.
- Shown on screen as not available yet: breed and breed standards, eggs used on the farm, NECC comparison, money
  by shed. "Shed share" is the expenses split across flocks by live birds, until the month-end sharing rules.
- "Eggs in stock at cost to produce" is an estimate on the report only.
- Fixed on the way: an expense given to one flock through the API without saying "don't split" was recorded as
  split (the screen already sent it correctly).
- Feeds broiler batches are not covered: Feeds does not post to these books yet.
- Tests: layer_farm/tests/test_flock_report.py (hand-worked figures); e2e layer-flock-report.spec.js.

### Fix after step 3: eggs in stock at the lower of cost and sale rate
- On the flock report, eggs in stock are now valued at the lower of the flock's cost per egg and the average rate
  its eggs sold at in the last four weeks (cost when it sold none), so stock is never shown above what it would
  fetch. This only changes the report's "eggs in stock", "total earned" and "profit counting eggs in stock" lines;
  the books are untouched.
- Tests: figures in test_flock_report.py reworked by hand (790 eggs: 5,600 ÷ 900 = ₹6.22 an egg → ₹4,915.56).

### Step 4: overhead sharing rules (accounting core, G3)
- New switch in Layer Settings, off by default: "Share overheads at month end". With it on, the owner gives a
  running cost a rule (bird-days, eggs laid or feed kg); those expenses wait, and after the month is over
  Accounts → Share overheads splits them across the flocks, with a preview first and an Undo after.
- In the books it is one journal per cost: the same account debited per flock and credited for the farm, so net
  profit doesn't change. Only expenses from the day the switch is turned on are included; past months don't move.
- The flock report's "Shed share" includes these shares and says if earlier months are still waiting. Shared
  labour stays on the labour line.
- With the switch off, or for a cost with no rule, nothing changes (split by live birds on entry).
- Not included: money by shed (comes with fixed assets, which needs shed cost centres too).
- Migration layer_farm 0011 (two new tables, no data moved).
- Tests: layer_farm/tests/test_overheads.py (hand-worked shares); e2e layer-overheads.spec.js.


## Flock report and overhead sharing moved into the accounting core  ✅ DONE (17 Dec 2026)
Both were built inside the Layer app; the money side of each belongs to every business. Nothing on any screen
and no figure changed.
- The accounting core now has a cost-centre statement (`services/statement.py`: costs and income by line,
  received, due, profit, payback, cost per unit, stock value) and month-end allocation
  (`services/allocation.py`: rules, preview, run, undo).
- Report lines are data: which line a ledger counts on is a row the owner can change
  (`/api/accounting/report-lines/`, `report-line-assignments/`), not a ledger code in the code or a word in its
  name. Existing ledgers keep the line they had. A new ledger counts under Other until it is put on a line.
- Layer supplies birds, eggs and feed, and its three ways of sharing (bird-days, eggs, feed kg).
- Migration `layer_farm/0012` moves existing rules and runs across with their journals (reversible, tested).
- Checked before and after: every flock report, farm report and overhead answer the tests make, and every
  ledger entry they post, is identical; a database built with the old code gives byte-identical reports,
  trial balance and P&L after migrating.
- New: core tests on a made-up dairy business, and a test that the core doesn't mention an app's business.

### Accounting core made fully generic (second part of the move)
- Everything in `accounting/` that named a business is gone: the built-in businesses (names, invoice prefixes,
  stock method), the chart of ledgers, the group each sits in, and the default business now live in
  `core/chart_defaults.py` and are handed to the core at start-up. A fresh install gets exactly the same 40
  ledgers, 28 groups and 4 businesses as before (compared row by row).
- The stored P&L group "charged to flocks" is now called "nets to nothing" (`FLOCK` -> `NETS`); migration
  accounting 0012 renames the four ledgers it applies to. Screens show the same group name, "Charged to flocks".
- Cost-centre "kind" is now a free label chosen by the app.
- One message reworded: moving a ledger in or out of the "Charged to flocks" group now says "Ledgers in 'Charged to
  flocks' stay there, and nothing else goes in: …". Everything else reads the same.
- Old migrations keep frozen copies of the data they used, so an old database upgrades the way it always did.
- Checked: every report and ledger entry in the Layer tests identical; an old database migrated gives byte-identical
  reports, trial balance and P&L; backend 879 passed.


## Step 5 — Fixed asset register with monthly depreciation (G1)  ✅ DONE (18 Dec 2026)
Built in the accounting core, for every business; Layer plugs in only through its switch and menu entry.
- You can add an asset (cost, date in use, rate, reducing balance or straight line, value left at the end, charged to a
  cost centre or the business) and say how it was paid: cash or bank, a supplier on credit, owned before the books
  (with what is already written off), or already in the books.
- Each month, once it is over, one button posts the depreciation: months go in order, only the latest can be undone, and
  closed books refuse it. Twelve months always add to the year's figure to the paisa; charging stops at the value left.
- Selling or scrapping shows the gain or loss first, then posts it (part-month depreciation up to the sale day, cost and
  depreciation come off, money or the buyer's account goes on). A sale can be undone while no later month is posted.
- Shed depreciation reaches the flocks with no Layer code: give the Depreciation ledger a sharing rule on Share
  overheads. The month's depreciation has to be posted before it can be shared, and can't be undone under a share.
- New switch in Settings: "Fixed asset register" (Layer, off by default). Chicken Center gets the page in its menu.
  Feeds has no accounting pages yet, so it has none.
- Tests: core tests on the made-up dairy (figures worked by hand), Layer test (shed to flocks, net profit still adds
  up), API role tests, a browser test. Boundary test unchanged.

### Step 5 follow-up: two fixes after review  ✅ DONE (18 Dec 2026)
- Two requests for the same month at once could post it twice. The run now locks the business's assets inside the
  transaction and checks again, so the second request is refused. Sales and undo take the same lock. Test with two
  threads (it fails without the lock).
- Changing an asset's rate, method or value left now applies from the next month not yet posted. A month is the year's
  amount by its end less the year's amount by the end of the month before, both at the current figures, so months
  already posted are never re-worked and nothing is caught up. With no change the figures are exactly as before.


## Step 6, part 1 — Contra and credit/debit notes (B3)  ✅ DONE (18 Dec 2026)
- **Move money** (accounting core, every business): cash ↔ bank ↔ UPI (and any bank ledger you add). New voucher type
  Contra; refuses the same ledger twice, anything that isn't a cash or bank ledger, and zero. Layer has a "Move money"
  page; the owner can undo a move.
- **Credit notes and debit notes**: an invoice or bill gets a button to take back part of each line. A credit note lowers
  the sale (and the flock's income) and what the customer owes; a debit note lowers the bill and sends stock back to the
  supplier. Can't take back more than the line held, across all earlier notes. Numbered `SRL-CN/…` and `SRL-B-DN/…`.
- Stock comes back at what the sale cost (or goes back at what the bill cost, without moving the average cost of what is
  left); a "money only" tick leaves stock alone. A debit note can't send back stock already used.
- **A credit note is not money received.** The flock report's "received" is unchanged by a note; earned, billed and
  what is due all fall. (This was the known gap flagged when the flock report was built.)
- An invoice with a live note can't be cancelled until the note is cancelled; a note can't reach into another business.
- Egg stock in Layer is not changed by a credit note (returned eggs are not resold).
- Migrations: accounting 0014, inventory 0005, invoicing 0004 — choices and two nullable columns, no data moves.
- Tests: contra (5), notes core (11), flock report with a note, API roles with real tokens (4), browser test (2).
- Review fixes: two notes made at the same moment can no longer take back the same goods (the invoice's lines are
  locked; test with two threads, fails without it); a free-standing note's party must belong to its business.


## Step 6, part 2 — GST in the accounting core (B4, first half)  ✅ DONE (18 Dec 2026)
- **GST, switched per business.** Items get an HSN code, a GST rate and an "exempt" tick; parties get a state (taken from
  their GSTIN, which is now checked); the business has "GST applies from" a date. Nothing changes for today's three
  businesses: they are not registered, so their sales charge no tax and now print as **Bill of Supply**.
- **Not registered:** GST on a supplier bill is added to the cost (of the expense and of the stock, so average cost
  includes it) and is listed on the new **GST** page, "GST paid on purchases", by month, supplier and rate.
- **Registered:** sales charge CGST + SGST (same state) or IGST (other state); bills claim input tax; ledgers for each
  head are made on first use; documents are rounded to the rupee with the difference in a Round-off ledger. Credit and
  debit notes take back tax in proportion, and a full return takes back exactly all of it. Cancelling reverses it all.
- Hooks left for e-invoice, e-way bill and reverse charge (reverse charge is refused for now). Chicken Center posts its
  own vouchers and is not taxed yet.
- GSTR-1, GSTR-3B and the month-end set-off are next (B4 part 2).
- Migrations: accounting 0015, inventory 0006, invoicing 0005 (columns with defaults) and 0006 (old sales marked Bill of
  Supply; test steps the database back and forward).
- Tests: 19 new (GSTIN check, exact splits, rounding, switch date, notes, cancel, hooks, API, migration) + 2 browser tests.
  Full suite unchanged.
- Found while testing: a reused test database that an earlier test had flushed made unrelated tests fail; always run with
  a fresh test database (`scripts/test-backend.sh` does).

### B4 part 1 follow-up: tax on a bill follows the supplier  ✅ DONE (19 Dec 2026)
- A supplier bill line with no GST rate typed now gets **no GST when the supplier has no GSTIN**, and the item's rate when
  they have one (the rate can be changed on the line). Same for registered and unregistered businesses. Tests for both.
- Plan doc "Current scope" B4 line now says full GST, switched per business.

## Step 6, part 2b — GST returns and month-end set-off (B4, second half)  ✅ DONE (19 Dec 2026)
- The **GST** page (owner) now has four tabs: GST paid, **GSTR-1** (sales to GSTIN parties, other sales by state and rate,
  credit notes, exempt/nil, HSN summary), **GSTR-3B** (outward tax, input credit claimed, tax payable after set-off), and
  **Set-off**. GSTR-1 and 3B download as Excel. Each is for a month you pick.
- **Set-off:** once a month is over, one click sets input tax against output tax in the order the law gives; what is
  left to pay shows per head, and **Pay GST** posts the payment from a cash or bank ledger. Credit not used stays in the
  books for the next month. The owner can undo the latest month's set-off. Managers can look but not act.
- Two set-off requests at once post only once (test with two threads; fails without the lock).
- Migration: accounting 0016 (the set-off record, new table only).
- Tests: set-off order (pure), returns tie to the ledgers, 3B carrying figures forward, set-off/pay/undo, API roles and
  Excel, race; a browser test of the whole month (3B, set-off, pay).
- Not covered yet: zero-rated exports, reverse charge, and filing (these are summaries to read from, not a filing).

## Re-plan 19 Dec, item 1 — GSTR-1 large-sale limit by date  ✅ DONE (20 Dec 2026)
- An inter-state sale to someone with no GSTIN is listed invoice by invoice in GSTR-1 above ₹1 lakh from 1 Aug 2024
  (₹2.5 lakh before). The limit is a dated list in the core (`gst.B2C_LARGE_LIMITS`), and each invoice uses the limit
  on its own date, so old months still read as they did. Test: a ₹1.5 lakh inter-state sale is large from Aug 2024 and
  small in July 2024; a same-state one is never large.
- "Current scope" in the plan doc now follows the 19 Dec order (B6, B8, F13; B5, B7, G4 and the rest deferred).

## Re-plan 19 Dec, item 2 — Books: the core reports with drill-down (B6)  ✅ DONE (20 Dec 2026)
- A new **Books** page (Layer: owner and manager; Chicken Center: owner) with: Trial balance, Balance sheet, Profit & loss
  (gross profit, then net), Day book, Cash & bank books, Outstandings and Stock summary, for any dates.
- Every figure opens: a group folds open to its ledgers, a ledger opens to its entries with a running balance, an entry
  opens to its debits and credits and to the record it came from (an invoice's entries open the invoice).
- **Excel** from every report; **PDF** is the browser's Print / Save as PDF of the same screen (no PDF library).
- Cash and bank books cover every cash or bank ledger, so a second bank account appears by itself.
- The core stays generic: apps say how a voucher links to their record through `registry.SOURCE_LINKS`.
- Same figures as before: the P&L net/gross and balance-sheet totals are tested against the older reports.
- No migration. Tests: 8 core tests on a made-up dairy (group totals, ledger = tree figure, balance sheet, P&L, day book,
  extra bank ledger, source link, API/Excel/other-business), an invoice source test, 2 browser tests.
