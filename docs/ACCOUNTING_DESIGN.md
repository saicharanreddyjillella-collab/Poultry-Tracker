# Design Doc — Shared Accounting Core

**Status:** Built. Sections 1–13 are the original design (Chicken Center was the first module);
section 14 describes what the core does now, including the pieces added for the Layer Farm.
**Author:** Sai Charan Reddy
**Scope:** A reusable double-entry accounting engine, and Sai Charan Chicken Center as its first module. Sai Ram Feeds and the Layer Farm will bridge into the same core later.

---

## 1. Goal

Build **one accounting core** that knows nothing about chickens, feed, or eggs — it only understands accounts, parties, and balanced vouchers. Each business (Chicken Center, Feeds, Layer Farm) is a **domain module** that posts transactions into that core.

Money lives in the core. Birds, weights, FCR, and grades live in the modules. They meet at exactly one boundary: **posting a voucher.**

### Non-goals (for now)
- Statutory GST filing / e-invoicing (fields reserved, not wired).
- Multi-currency (everything is INR).
- Exposing debit/credit terminology to end users — it stays internal.

---

## 2. Principles

1. **True double-entry, hidden behind plain screens.** Every transaction posts balanced debits and credits internally. Users only ever see "Sale to Ravi Shop ₹40,000" — never "Dr/Cr".
2. **Money is always fixed-decimal, never float.** `DecimalField(max_digits=14, decimal_places=2)` everywhere. (We already hit and fixed a float bug in Feeds billing — this rule is non-negotiable.)
3. **Vouchers are atomic.** All lines of a voucher post inside one `transaction.atomic()` block, or none do.
4. **Ledgers are derived, never stored as a mutable number.** A party's balance = sum of its entries. No "balance" column that can drift out of sync.
5. **Append-only spirit with an audit trail.** Edits/deletes are allowed but logged (who, when, what changed). Optional day-close lock on top.
6. **Clean boundary.** The core imports nothing from the business modules. Modules call `accounting.post_voucher(...)`. No chicken fields ever enter the core.

---

## 3. Architecture

```
landing page  →  Sai Ram Feeds (existing app)
              →  Sai Charan Chicken Center (new module)
              →  Layer Farm (future module)

accounting/            ← shared Django app — NO poultry knowledge
  models:   Account, Party, Voucher, Entry, AuditLog
  services: post_voucher(), reverse_voucher(),
            party_ledger(), account_ledger(),
            trial_balance(), cash_book(), profit_and_loss()

chicken_center/        ← domain module (new)
  models:   ShopCustomer, Supplier, Purchase, Sale, Collection, Expense
  each action → accounting.post_voucher(...)
  + WhatsApp messaging on Sale and Collection

feeds/                 ← existing app (bridged in phase 2)
  + posts farmer bills into accounting

layer_farm/            ← future, same pattern
```

Same Django project, same PostgreSQL DB, same auth/users/roles/backups you already run. The Chicken Center is a **new app inside the existing project**, not a new deployment.

---

## 4. The Accounting Core — data model

### 4.1 Account
The chart of accounts. Every account has a **type** that fixes its normal balance and where it lands in reports.

| Field | Notes |
|---|---|
| code | short unique code (e.g. `CASH`, `BANK`, `SALES`) |
| name | display name |
| type | one of: ASSET, LIABILITY, INCOME, EXPENSE, EQUITY |
| is_party_control | true for control accounts that group parties (Debtors, Creditors) |
| active | soft-disable without deleting |

### 4.2 Party
A customer or supplier (or any entity you transact with). Each party is tied to a control account.

| Field | Notes |
|---|---|
| name, phone, address | contact info |
| party_type | CUSTOMER / SUPPLIER (a party can be both) |
| control_account | FK → Account (Debtors for customers, Creditors for suppliers) |
| opening_balance | signed decimal; seeded as an opening voucher |
| business | which module owns it (chicken_center / feeds / layer) — for filtering, not for logic |

### 4.3 Voucher
One business event. Groups the entries that must balance.

| Field | Notes |
|---|---|
| date | transaction date |
| type | SALE, PURCHASE, RECEIPT, PAYMENT, EXPENSE, JOURNAL, OPENING |
| narration | human description ("Sale to Ravi Shop") |
| source_module | chicken_center / feeds / layer |
| source_ref | id of the originating record (Sale #123) — lets us trace back |
| created_by | user |
| is_reversed | vouchers are reversed, not edited, for corrections |

### 4.4 Entry
A single debit or credit line inside a voucher. **Sum of debits = sum of credits per voucher (enforced).**

| Field | Notes |
|---|---|
| voucher | FK → Voucher |
| account | FK → Account (or party's control account) |
| party | FK → Party, nullable (set when the line hits a party) |
| debit | decimal ≥ 0 |
| credit | decimal ≥ 0 |

Rule: exactly one of debit/credit is non-zero per line.

### 4.5 AuditLog
Who did what. Written on every create/edit/delete/reverse.

| Field | Notes |
|---|---|
| timestamp, user | |
| action | CREATE / EDIT / DELETE / REVERSE |
| object_type, object_id | what was touched |
| detail | JSON snapshot of the change |

---

## 5. How transactions post (the heart of it)

Users never see this. The module calls one function; the core does the rest atomically.

**Chicken Center — Sale of ₹40,000 to Ravi Shop:**
```
Dr  Ravi Shop (Debtors)     40,000     ← he now owes us
    Cr  Sales                    40,000 ← we earned income
```

**Collection — Ravi pays ₹25,000 cash:**
```
Dr  Cash                    25,000     ← cash increased
    Cr  Ravi Shop (Debtors)      25,000 ← his dues reduced
```

**Purchase — bought birds for ₹30,000 from a supplier on credit:**
```
Dr  Purchases               30,000
    Cr  Supplier (Creditors)     30,000 ← we now owe him
```

**Expense — ₹1,200 transport, cash:**
```
Dr  Transport (Expense)      1,200
    Cr  Cash                      1,200
```

**Feeds (phase 2) — farmer bill, net payable ₹1,03,234:**
```
Dr  Growing Charges (Expense)  1,03,234
    Cr  Farmer (Creditors)          1,03,234 ← we owe the farmer
```

Every one balances. Every one is one `post_voucher()` call. Ravi's statement, the cash book, and the P&L all fall out of these entries automatically — nothing is computed twice.

---

## 6. Default Chart of Accounts (starter — renamable later)

**Assets:** Cash, Bank, UPI, Debtors (customer control), Stock-in-hand
**Liabilities:** Creditors (supplier control), Farmer Payables (Feeds)
**Income:** Sales, Egg Sales (layer)
**Expenses:** Purchases, Transport, Labour, Ice, Fuel, Rent, Electricity, Miscellaneous
**Equity:** Capital, Opening Balance Equity

Each business tags which heads it uses; unused ones stay hidden.

---

## 7. Chicken Center module — screens & flow

1. **Customers / Suppliers** — master list, add/edit, per-party statement (passbook with running balance), outstanding.
2. **New Sale** — pick customer, birds, weight, rate/kg → amount auto → posts SALE voucher → **WhatsApp message** to customer (items, amount, new balance).
3. **New Purchase** — supplier, birds, weight, rate, transport → posts PURCHASE voucher.
4. **Collect Payment** — customer, amount, mode (cash/UPI/bank) → posts RECEIPT voucher → **WhatsApp receipt** (amount paid, balance left).
5. **Pay Supplier** — supplier, amount, mode → posts PAYMENT voucher.
6. **Expense** — category, amount, mode → posts EXPENSE voucher.
7. **Day book** — everything that happened today, cash position.

---

## 8. Reports (from the core, reused by every business)

- **Party statement** — passbook per customer/supplier, any date range.
- **Outstanding + ageing** — who owes what, how old (0–30 / 30–60 / 60+ days).
- **Cash book** — opening, receipts, payments, closing; reconciles to counted cash.
- **Profit & Loss** — income − expenses, by day/month.
- **Trial balance** — internal check that the books balance (debits = credits).
- **Day sales & collection sheet.**
All exportable to Excel/PDF (infra already exists).

---

## 9. Messaging (WhatsApp)

**Phase 1 — `wa.me` click-to-send (free, ships now).** App builds a pre-filled WhatsApp message; you tap send from your phone. Zero cost, no approval.

**Later — WhatsApp Business API (fully automatic).** Provider (Interakt/Gupshup/Twilio) with approved templates, ~₹0.30–0.80/msg. The message content and triggers are identical, so nothing is wasted upgrading.

**Triggers:** on Sale, on Collection. Optional: periodic outstanding reminder.

---

## 10. Reuse across businesses

| Business | Posts into core as |
|---|---|
| Chicken Center | Sales, Purchases, Receipts, Payments, Expenses |
| Sai Ram Feeds | Farmer bills → Farmer Payables; recoveries reverse it |
| Layer Farm | Egg sales → Income; feed consumption → Expense; bird cost |

One ledger structure, one set of reports, a **consolidated group P&L and cash position** across all three.

---

## 11. Build phases

**Phase 1 — Accounting core + Chicken Center MVP**
Core models + `post_voucher()` + party ledger. Landing page split. Customer/supplier masters, sale/purchase/collection/payment entry, per-party statement, outstanding report, WhatsApp click-to-send. *Replaces the paper ledger.*

**Phase 2 — Money & stock**
Expenses, cash book, stock-in-hand with shrinkage/mortality, collection summary.

**Phase 3 — Accounting outputs**
P&L, margin, ageing, printable invoices, Excel/PDF exports, trial balance.

**Phase 4 — Trust & scale**
Audit trail surfaced, day-close lock, WhatsApp API upgrade, GST fields, bridge Feeds into the core, then Layer Farm.

---

## 12. Decisions locked

- True double-entry core, hidden behind plain-language screens.
- Django, same project, new `accounting` app + `chicken_center` app.
- Fixed-decimal money everywhere.
- Chicken Center is the first module (greenfield proof); Feeds bridged second.
- WhatsApp click-to-send first, API later.

## 13. Open questions before Phase 1 code

1. Track **purchases/suppliers** in Phase 1 (for margin & payables), or sales + collections only?
2. **Expenses** in Phase 1 or Phase 2?
3. **Invoices/GST** now or later?
4. Editing: **strict day-close lock**, or **edit-with-audit-log**?
5. Rough scale: shops count, sales/day (decides manual click-to-send vs API urgency)?


---

## 14. The core as built (December 2026)

### 14.1 Profit — the standard formula
`accounting/services/ledger.py → pnl_detailed`:

```
  Revenue                      income accounts
− Cost of goods sold           opening stock + purchases (accounts with pnl_group COGS) − closing stock
= Gross profit
− Operating expenses           expense accounts with pnl_group OPEX
= Net profit
```

Each account has a `pnl_group`: `COGS` (purchases of goods, feed inputs, medicine, vaccine, premix,
chicks), `OPEX` (everything else), or `FLOCK` (charges of stock to a flock and their offset — they net
to nothing for the business and are left out of the business P&L). The older keys (`income_lines`,
`expense_lines`, `profit`) are still returned for the Chicken Center screens and exports.

### 14.2 Stock in the books
Businesses in `PERIODIC_STOCK_BUSINESSES` (default: `layer`) book purchases as expenses and count stock
back at average cost: the P&L shows opening and closing stock, the balance sheet shows stock on hand.
The value comes from inventory through `ledger.STOCK_VALUER` (accounting never imports inventory).
In the Layer app a feed batch moves only stock (a memo voucher), and stock a flock uses is charged to it
(`FEEDUSED` / `MEDUSED`, tagged to the flock's cost centre) against `STOCKUSED` — so no stock account
goes negative and the flock's cost is complete.

### 14.3 Receivables and payables (C10) — `services/receivables.py`
A party's bills are the vouchers that put money on their account; payments take it off. A payment set
against picked bills (`BillAllocation`) counts there first; the rest pays the oldest bills. Worked out
on read, so a reversal needs no clean-up. Ageing (0–30, 31–60, 60+ days), overdue by the party's credit
days, credit limit (`check_credit`; only the owner can allow a sale over it), WhatsApp statements.
Apps keep no copy of paid status — they read it from here.

### 14.4 Invoices and bills (C8) — `invoicing/`
`create_invoice(kind='SALE'|'BILL', business, party, date, lines)` — lines with item or description,
qty, unit, rate, discount, account and cost centre — posts the voucher and the stock movements together,
checks the credit limit, and numbers it per business, kind and financial year (`SRL/26-27/0001`,
bills `SRL-B/…`). `cancel_invoice` reverses money and stock (an app can register a hook in
`CANCEL_HOOKS` to undo its own records too).

### 14.5 Cost centres (C12)
`CostCentre` (flock, shed, batch, vehicle, other; parent for roll-up; linked to an app record by
`source_module`/`source_ref`). Any voucher line can carry one. `cost_centre_report` gives income, costs
and profit per centre; a shared row takes untagged items and the period's stock change so all rows add
up to net profit. A Layer flock is a cost centre; its income and costs are read from it.

### 14.6 Stock valuation and counts (C11) — `inventory/services/valuation.py`
Each movement carries its value (what was paid in; average cost × qty out). Average cost = everything
paid for stock brought in ÷ quantity brought in, up to a date (cancelled bills drop out). Stock value per
item and in total; physical counts post differences at average cost (a shortfall as shrinkage); reorder
levels feed the Layer "low stock" alert.

### 14.7 Businesses as settings (B1) — `accounting.Business`, `services/businesses.py`
One row per business (`feeds`, `layer`, `chicken_center`, `common`): name, legal name, address, state,
phone, PAN, GSTIN and `gst_registered`, invoice and supplier-bill number prefixes, stock method
(`PERIODIC` or `PERPETUAL`), first month of the financial year, WhatsApp name. Records keep a plain
`business` code, checked against this table everywhere one is accepted; an unknown code is refused.
The owner edits it under Settings → Business details (`/api/accounting/businesses/`); changing the stock
method or GST registration needs confirming, two number series can't share a prefix, and the financial
year can't change once there are entries. The migration filled the rows from the old server settings, so
nothing changed on deploy.

### 14.8 Account groups (B2) — `accounting.AccountGroup`, `services/groups.py`
Tally's group tree: 14 primary groups with their standard sub-groups (Branch / Divisions left out), plus
our "Charged to flocks" under Direct Expenses (it nets to nothing for the business and shows only in profit
per flock). Every ledger sits in a group. A ledger's `type` and `pnl_group` are stored but always worked out
from its group when it is saved, so they can't disagree: Capital Account → equity, Purchase Accounts and
Direct Expenses → cost of goods sold, Indirect Expenses → operating expense. Income in a group that doesn't
affect gross profit (Indirect Incomes) shows as "other income" below it and adds to net profit.
The upgrade filed every ledger by its code only when that kept its type and P&L group, else by those, so no
figure moved. Milling stays in Indirect Expenses (Direct Expenses would move it into cost of goods sold).
The owner adds, renames, moves and deletes their own groups and moves ledgers (Chart of accounts screen,
`/api/accounting/groups/`). A move that changes a ledger's type asks first; built-in ledgers can't change
type, nothing moves into or out of "Charged to flocks", and a business's own group takes only that
business's ledgers. Grouped report layouts with drill-down come with B6.

### 14.9 The cost-centre statement — `accounting/services/statement.py`
What a cost centre (or several together) has cost and earned on any date, to date and for a period: costs and
income by line, received and still due by age, profit, payback, cost per unit, break-even, and stock at the lower
of cost or recent sale value (an estimate, never posted). Stores nothing: money is the centre's entries (reversed
vouchers out), "received" is each sale's paid share from receivables settlement (`paid_by_bill`) as at the date.
Several centres are their raw sums added up, and the ratios worked from the sums.

- **Lines are data.** `ReportLine` rows are a business's lines; `ReportLineAssignment` puts a ledger or a group on
  one. An entry goes on its ledger's line, else the nearest group's, else the catch-all — and a cost with no line
  of its own, on a voucher that shares costs out, goes on the shared-costs line. The owner edits both
  (`/api/accounting/report-lines/`, `report-line-assignments/`).
- **Production is the app's.** An app registers a `statement.Provider` for its business: units and output for a
  window, the pack size, its default lines. Layer's is in `layer_farm/flock_report.py` (birds, eggs, feed, trays
  of 30), which also lays the statement out as the flock and farm report.

### 14.10 Month-end allocation (G3) — `accounting/services/allocation.py`
A cost posted for a business as a whole, on a ledger with an `AllocationRule`, waits with no cost centre. After the
month ends, `run()` posts one journal per ledger dated the last day of the month: the ledger debited once per cost
centre (tagged), by the rule's base, and credited once untagged. Same account both sides, so the P&L doesn't move.
"Waiting" is just the ledger's untagged entries in the month from the switch-on day, so re-runs are safe and
reversing the journal undoes a share. `AllocationRun` links the voucher and keeps the figures the shares were worked
from. Apps register their switch and their bases; Layer's are bird-days, eggs laid and feed kg, behind the admin
switch `layer_overhead_rules` (`layer_farm/services/overheads.py`).

### 14.11 Fixed assets and depreciation (G1) — `accounting/services/assets.py`
`FixedAsset` (cost, in-use date, WDV or straight line, rate, value left, optional cost centre) sits on a ledger in the
Fixed Assets group. Buying posts Dr asset ledger / Cr cash, bank or supplier (or Opening Balance Equity for an asset
owned before the books). The monthly run (`preview`/`run`/`undo`, like allocation) posts one journal dated month end:
Dr Depreciation (tagged to the asset's cost centre, else untagged) / Cr Accumulated depreciation (a contra-asset in
Fixed Assets, so the balance sheet shows cost less depreciation). A year's amount is straight-line (cost − residual) ×
rate, or WDV (book value when the year/charging began) × rate; a month takes the year's amount by days to month end
less what the year already has, so twelve months add to the year exactly. Months go in order and only the latest can
be undone. Selling posts depreciation to the sale day, removes cost and accumulated depreciation, takes the money (or
the buyer's account) and puts the difference on Gain or Loss on sale of assets. `DepreciationLine` keeps each month's
figure per asset and counts while its voucher stands. Shed depreciation reaches flocks with no special code: untagged
Depreciation can be given an `AllocationRule` like any overhead; `allocation.check_month` refuses to share a month
until its depreciation is posted, and depreciation can't be redone or undone under a share. Owner changes; anyone with
the business may look. Layer's page is behind the switch `layer_fixed_assets`.

### 14.12 Contra and credit/debit notes (B3)
`post_contra` (accounting/services/posting.py) moves money between two ledgers under Cash-in-Hand or Bank Accounts
(voucher type `CONTRA`; same ledger, other ledgers and zero are refused). Credit and debit notes are `Invoice` rows
of kind `CRN` / `DBN` (numbers `<prefix>-CN/…`, `<bill prefix>-DN/…`), made by `invoicing.services.create_note`:
a credit note debits each line's income ledger (the original line's cost centre, so a flock's income falls) and
credits the customer; a debit note mirrors it for a supplier bill. Lines that name `against_line` take item, ledger
and rate from the original and can't take back more than it holds (earlier live notes counted). Stock comes back as
`SALE_RETURN` (at what the sale cost) or goes back as `PURCH_RETURN` (the purchase pool's cost falls with it, so the
average of what is left does not move); `stock=False` is a money-only allowance. A note given `against` is set
against that bill with a `BillAllocation`. A note is **not money received**: `receivables.settle_split` keeps what
notes account for apart from what was paid, and the cost-centre statement's "received" excludes it. An invoice with
a live note can't be cancelled until the note is. Layer's egg stock is not changed by a credit note (returned eggs
are not resold).

### 14.13 GST (B4, C9) — `accounting/gst.py`, `invoicing/services.py`, `invoicing/gst_reports.py`
Switched per business by `Business.gst_registered`; documents dated on or after `gst_registered_from` use the
registered treatment (turning the switch on asks to confirm, needs a valid GSTIN and a state code). Items carry
`hsn`, `gst_rate` (0/5/12/18/28) and `gst_exempt` (ticked by the owner; the core never guesses); lines can override.
Parties carry `state_code` (from the GSTIN's first two digits, or typed). GSTINs are checked for format, state and
check character. Place of supply is party state vs business state: same = CGST + SGST (half each, the second the
remainder), different = IGST; a party with no state counts as same-state. Tax is rounded per line to the paisa;
a document that carries tax is rounded to the rupee, the difference going to `ROUNDOFF` (Indirect Expenses).
- **Not registered:** sales charge no tax and print as a *Bill of Supply*. Purchase tax goes into the line's ledger
  and the stock value (so average cost includes it) and is kept on the line (`claimed=False`) for the "GST paid"
  report.
- **Registered:** sales credit `GSTOUT_CGST/SGST/IGST`, bills debit `GSTIN_CGST/SGST/IGST` (both in Duties & Taxes,
  made on first use; input tax keeps a debit balance, the Tally way). A document with only exempt lines prints
  as a Bill of Supply; 0% taxable and exempt are kept apart.
- **Bill tax follows the supplier.** A line with no rate typed gets none when the supplier party has no GSTIN, and the
  item's rate (editable per line) when it has one. A rate typed on the line always wins.
- **Notes** reverse tax in proportion to the amount taken back; the note that exhausts a line takes the remainder, so
  a full return reverses the tax exactly. Cancelling reverses the voucher, tax included.
- **Hooks only:** `Invoice.reverse_charge` (True is refused for now), `Invoice.e_docs` (reserved for e-invoice / e-way
  bill numbers), `invoicing.services.DOCUMENT_HOOKS` (`fn(invoice, event)`, `'created'`/`'cancelled'`; may veto a cancel).
- **Report:** `GET /api/invoicing/reports/gst-purchases/?business&from&to` — by month, supplier and rate: taxable,
  CGST/SGST/IGST, claimed vs counted in cost.
- **GSTR-1 summary** (`/reports/gstr1/`): B2B by GSTIN, B2C large (inter-state, invoice by invoice above a limit that is a dated list in `gst.B2C_LARGE_LIMITS`: ₹2.5 lakh before 1 Aug 2024, ₹1 lakh from then; each invoice uses the limit on its own date) and
  small (by state and rate), credit notes, exempt and nil-rated, HSN summary; parties with no state are listed. Only
  documents under the registered treatment count; credit notes subtract. **GSTR-3B summary** (`/reports/gstr3b/`):
  3.1(a) taxable outward, 3.1(c) nil/exempt, 4 input credit claimed, and tax payable after set-off, worked from the
  tax owed and credit in hand at the start of the period plus the period's own. (Zero-rated exports and reverse
  charge are not covered.) Both download as Excel (`&download=xlsx`, `accounting/exports.py`).
- **Month-end set-off** (`accounting/services/gst_setoff.py`, `GstSetOff`): once a month is over, one journal dated its
  last day, Dr output head / Cr input head, from the book balances, in the order the law gives (IGST credit → IGST,
  CGST, SGST; CGST credit → CGST, IGST; SGST credit → SGST, IGST). Locked per business so two requests post once;
  only the latest month can be undone; credit left stays in the books as carried forward. **Pay GST** (owner) is
  Dr output heads / Cr a cash or bank ledger, up to what is owed.
- Not covered: Chicken Center posts its own vouchers, so its invoices stay untaxed until it moves onto `create_invoice`.

### 14.14 Core reports with drill-down (B6) — `accounting/services/books.py`, `accounting/books_views.py`
Tally's layout, for any business, read-only. Every figure opens to what is under it: **group → ledger → entry → the record
that made it**. Reports are plain trees of nodes (`group` nodes with their ledgers under them, sums added up the tree;
`ledger` nodes carry the account id): **trial balance** (opening, debit, credit, closing per group and ledger; closing
nets to nothing), **balance sheet** (liabilities and capital, with the period's earnings, against assets; stock on hand
and earnings link to the stock summary and P&L), **profit and loss** (trading: sales − cost of goods sold = gross
profit; then expenses and other income = net profit; the same figures as `ledger.pnl_detailed`), **day book** (vouchers
by date and type, first 1000 on screen, all in Excel), **cash and bank books** (every ledger in the Cash and Bank groups,
so a second bank account appears by itself), **ledger** (opening, each entry with a running balance, closing), **voucher**
(entries and the record it came from), **outstandings** (bill-by-bill ageing, both sides), and the **stock summary**
(`/api/inventory/stock-value/`). Endpoints `/api/accounting/books/<name>/?business=&from=&to=&as_of=`; `&download=xlsx`
gives Excel. **PDF is the browser's print** of the same screen (print styles hide the controls). An app tells the core how
a voucher points back at its record by adding a function to `registry.SOURCE_LINKS` (invoicing does, so an invoice's
entries open the invoice); otherwise the voucher's source text is shown. Screen: `Books.jsx`, `/layer/books` (owner and
manager) and `/chicken/books` (owner).

### 14.15 Still to come
Bank and cash reconciliation (C13), Tally's voucher
types and reports (grouped layouts with drill-down: B6), sites as data (the rest of C7), Feeds' grower payments,
purchases and expenses posting to the core, and the Chicken Center moving to the periodic-stock method (its shrinkage
still credits Stock in Hand). The build plan and the owner's decisions are in `docs/ACCOUNTING_CORE_PLAN.md`.
