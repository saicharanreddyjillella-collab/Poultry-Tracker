# Finishing the accounting core — build plan

Status: agreed with the owner on 4 Dec 2026, before Layer Phase 3. Built by Claude Code (Sonnet writes,
Opus reviews each step). Read `docs/ACCOUNTING_DESIGN.md` §14 first: everything here extends it.

## Owner's decisions

| Question | Decision |
|---|---|
| GST | None of the businesses sells anything taxable: live birds, eggs and poultry feed are nil-rated. Premix, medicines and similar *purchases* carry GST. Build full GST into the core anyway, switched per business, so the core can serve a GST-registered business later. |
| Feeds history | Post **all** past Feeds records into the books, not just from a cut-over date. |
| Export | The accountant uses Tally: build a Tally XML export. |
| Bank | Reconcile by ticking entries as cleared, with the bank date. No statement import. |

## Build order

Each step is one branch of work, carried to `release/layer` where it applies, with tests and an Opus
review before the next one starts.

1. **C7 businesses as data**: everything after this reads its settings from here.
2. **C9 GST**: touches invoices and posting.
3. **C13a contra entries and bank reconciliation**.
4. **Chicken Center on periodic stock**.
5. **Feeds onto the core, with all history**: the largest step; needs 1 and the TDS account.
6. **C13b Tally export**: last, because it needs the final list of ledgers.

---

## 1. C7: businesses as data

**Why:** today a business is a hard-coded choice (`BUSINESS_CHOICES`), and its settings are scattered
across environment variables (`INVOICE_PREFIX_*`, `PERIODIC_STOCK_BUSINESSES`, `WHATSAPP_NAME_*`).

- New model `accounting.Business`, keyed by `code` (the existing strings: `feeds`, `layer`,
  `chicken_center`; plus `common` for shared ledgers):
  - name, legal name, address, state and state code, phone, PAN;
  - `gst_registered` (default off) and GSTIN;
  - invoice prefix and bill prefix;
  - `stock_method` (`PERPETUAL` or `PERIODIC`);
  - financial year start month (default April);
  - WhatsApp display name;
  - `active`.
- **Keep every existing `business` CharField.** Drop `choices=` and validate against the table (a model
  `clean` plus a serializer validator). This avoids a foreign-key migration on every table.
- A data migration creates the three rows, filled from today's environment values, so nothing changes
  on deploy. The environment variables stay as a fallback for one release, then go.
- `ledger.PERIODIC_STOCK`, the invoice numbering and `whatsapp.py` read from `Business` (cached per
  request).
- Settings page: the owner can edit name, address, GSTIN, prefixes and WhatsApp name. Stock method and
  `gst_registered` are admin-only, and need a warning because they change how the books are read.
- Tests:
  - the migration gives the same prefixes and stock method as the old environment values;
  - an unknown business code is refused everywhere a code is accepted.

## 2. C9: GST (off by default for each business)

**Masters**
- `Item`: `hsn` and `gst_rate` (0, 5, 12, 18, 28; default 0).
- `Item.gst_exempt`: marks nil-rated or exempt goods. Mark all bird, egg and feed items exempt in a
  data migration.
- `Party`: already has `gst_number` and `state`. Add `state_code`, taken from the first two digits of
  the GSTIN when one is given, and validate the GSTIN's format and checksum.

**Invoice lines**
- Add `hsn`, `gst_rate`, `taxable_value`, `cgst`, `sgst`, `igst` and `cess` (cess stays 0 for now).
- Same state for both sides (business and party) means CGST plus SGST at half the rate each; a
  different state means IGST.
- Tax is worked out per line and rounded to the paisa. Any round-off on the invoice goes to a
  `ROUNDOFF` ledger.

**Posting**
- New ledgers, under `common` so every business can use them: `GSTIN_CGST`, `GSTIN_SGST`,
  `GSTIN_IGST` (input tax, assets) and `GSTOUT_CGST`, `GSTOUT_SGST`, `GSTOUT_IGST` (output tax,
  liabilities). Also `ROUNDOFF` and `TDSPAY` (TDS payable, a liability, needed by Feeds in step 5).
- When the business is **registered**:
  - a purchase bill debits the input-tax ledgers;
  - a sale credits the output-tax ledgers.
- When the business is **not registered** (all three businesses today):
  - the tax on a purchase is added to the line's own expense or stock value, because it can't be
    claimed back;
  - the line still keeps the tax amounts, so the "GST paid" report works;
  - average stock cost then includes the GST, which is correct for a business that can't claim it.
- Sales from a business that isn't registered, or of exempt items, carry no tax. The printout says
  **"Bill of Supply"** instead of "Tax Invoice" and shows the exemption.

**Reports**
- *GST paid on purchases*, by month, supplier and rate. This is useful now: it's money that can't be
  claimed back, and the CA will want it.
- For registered businesses only:
  - a GSTR-1 summary (B2B by GSTIN, B2C by state and rate, HSN summary);
  - a GSTR-3B summary (output tax, input tax, net payable);
  - a "set off" journal helper that clears input against output tax at month end.
- Not now: e-invoicing, e-way bills, reverse charge. Leave hooks for them, but nothing wired.

**Tests**
- Intra-state and inter-state splits.
- Rounding.
- An unregistered purchase puts the GST into stock cost and changes average cost.
- An exempt sale prints as a Bill of Supply.
- Cancelling an invoice reverses its tax.
- Turning `gst_registered` on affects only invoices dated after the switch.

## 3. C13a: contra entries and bank reconciliation

- New voucher type `CONTRA`, for cash deposited in the bank, cash withdrawn, or bank to UPI.
  It has its own small form: from, to, amount, date, reference.
- `Entry` gets:
  - `cleared_on` (date, blank);
  - `instrument_no` (cheque number or UTR).
  
  These are only used on lines against `BANK`, and later against any bank ledger.
- **Several bank accounts:** let the owner add bank ledgers (for example "SBI CA 1234") under a
  "Bank accounts" group. `BANK` stays as the default. Payment and receipt forms let the user pick the
  ledger.
- **Reconciliation screen:**
  1. Pick a bank ledger and a "statement as of" date, and type the bank's closing balance from the
     passbook or statement.
  2. The screen lists entries not yet cleared, each with a tick box and a bank date.
  3. It shows: balance per books − receipts not yet in the bank + payments not yet cleared =
     balance per bank. Below that it shows the difference from the typed closing balance, which
     should come to 0.
  
  Ticking an entry is an edit, so the edit window and book lock rules apply. Clearing does not change
  the voucher itself.
- Report: the bank reconciliation statement as a PDF or Excel file, for the CA.
- Tests:
  - the reconciliation arithmetic;
  - clearing a line in a locked period is refused;
  - a reversed voucher's lines drop out of the uncleared list.

## 4. Chicken Center on periodic stock

- Set `chicken_center.stock_method = PERIODIC`.
- After this, shrinkage and mortality record quantity only and post no voucher. The loss shows up as
  a lower closing stock in the P&L, because cost of goods sold is opening stock + purchases − closing
  stock.
- A data migration rebooks past `SHRINKAGE` vouchers (Dr SHRINKAGE, Cr STOCK) by reversing them as
  of their own dates. This is the same pattern as Layer migration `0008`. Quantities stay as they are.
- Check that closing stock comes from stock valuation (C11) at average cost, and that the P&L for past
  months doesn't change by more than the shrinkage already booked.
- Tests:
  - the P&L before and after matches, net of the rebooked shrinkage;
  - no voucher is posted on new shrinkage;
  - the stock report still shows the loss in quantity.

## 5. Feeds onto the core, with all history

**What Feeds records today** (`core/models.py`)

| Record | Fields |
|---|---|
| `Sale` | date, birds, kg, rate per kg (can be blank), trader as free text |
| `Bill` | the grower bill: growing charges, incentives, recoveries, TDS, net payable; it has versions and needs approval |
| `BillPayment` | payment to the grower: date, amount, mode, UTR |
| `Medication.cost` | |
| Chick, feed and medicine cost on the bill | worked out from the rate card (`BillConfig`, `FeedRate`) |

Feeds records **no** collections from traders and **no** purchase bills for chicks, medicine or raw
material.

**Going forward** (live posting, in the same transaction as each Feeds record)

| Event | Debit | Credit | Notes |
|---|---|---|---|
| Sale to trader | DEBTORS (trader) | `BIRDSALES` (new, `feeds`) | Tagged to the flock's cost centre. |
| Collection from trader | Cash, bank or UPI | DEBTORS | New "Collect from trader" screen. Uses C10 allocation and ageing as-is. |
| Grower bill approved | `GROWCHG` (new, flock cost) | FARMERPAY (grower), and TDSPAY for the TDS | A new bill version reverses the old voucher and posts the new one. Only *approved* bills post. |
| Payment to grower | FARMERPAY | Bank etc. | Posted from `BillPayment`. |
| Inputs used by the flock | `CHICKUSED`, `FEEDUSED`, `MEDUSED` (tagged to the flock) | `INPUTSISSUED` | At rate-card cost, posted when the bill is approved. Real purchases of chicks and medicine go through C8 bills from now on. |

- **Traders become parties.** A trader is a `Party` (customer, business `feeds`). `Sale` gets
  `party` (a foreign key) in place of the free-text name.
- **Merging names:** a one-off screen groups the distinct `trader_name` values, ignoring case and
  spacing. The owner then merges them, for example "Ramesh", "ramesh " and "Ramesh Traders", into one
  party.
- **Feeds' P&L** is sales − (chicks, feed and medicine at card rate + growing charges) − expenses, by
  flock (cost centre) and in total.

**History** (management command `post_feeds_history`)
- Runs oldest first, inside one transaction per flock.
- It's **idempotent**: `source_module`/`source_ref` on each voucher means a re-run skips anything
  already posted.
- It has `--dry-run`, which prints totals without posting.
- It posts:
  - every sale with a rate;
  - every approved bill, latest version only, dated at approval;
  - every `BillPayment`;
  - the card-rate input charges per closed flock;
  - for still-active flocks, inputs to date. These are re-posted when the bill is approved.
- **Two things Feeds never recorded** have to be closed by the owner, or the books will be wrong:
  - **Trader collections.** Every historic sale will show as owed. The command posts no fake
    receipts. Instead the owner enters each trader's *real* balance as of go-live (a short form,
    listed by trader). The difference is posted as one receipt per trader dated the day before
    go-live. Its contra is a clearing account, `PREGOLIVE` ("Collections before go-live"), which the
    owner then moves to cash and bank, or to capital, with one journal his CA agrees to.
  - **Sales without a rate.** These are listed for the owner to fill in before the run. The command
    refuses to post a sale with no rate and reports the rows.
- **Check report**, printed after the run and saved:
  - totals per year for sales, growing charges, TDS and grower payments, computed straight from the
    Feeds tables and from the ledger;
  - these must match to the paisa;
  - grower balances per farm must match `Bill.balance_due`.
- **Run order:**
  1. Run on a copy of the live database first.
  2. The owner checks the report.
  3. Then run on live, right after deploy, while the app is in maintenance mode.

**Deploy note:** `release/feeds-only` doesn't ship the accounting and invoicing apps today. This step
needs them on that branch, plus their migrations and the seeds in the Dockerfile. This is a
deploy-shape change and needs its own review and a backup before migrating.

**Tests**
- A golden test on a small fixture farm: sales, two bill versions, a partial payment, TDS and a
  rate-less sale. Run the command twice: the second run posts nothing, and the check report shows
  zero differences.
- Approving a bill posts the voucher; re-generating the bill reverses and reposts it.
- Grower balance in the ledger = `balance_due`.
- A Feeds user can't see Layer or Chicken Center ledgers.

## 6. C13b: Tally export

- The export is Tally XML (`ENVELOPE` / `TALLYMESSAGE`), for one business at a time, over a date range.
- **Masters:** each ledger with its Tally group:

  | Our ledger | Tally group |
  |---|---|
  | Cash | Cash-in-Hand |
  | Bank ledgers | Bank Accounts |
  | Debtors' parties | Sundry Debtors |
  | Suppliers and growers | Sundry Creditors |
  | Sales | Sales Accounts |
  | Purchases | Purchase Accounts |
  | COGS / flock charges | Direct Expenses |
  | OPEX | Indirect Expenses |
  | GST and TDS | Duties & Taxes |
  | Stock | Stock-in-Hand |
  | Capital and OBE | Capital Account |

  The mapping is editable in settings. Parties go out as ledgers with GSTIN, state and address.
- **Vouchers:**
  - type mapping: SALE→Sales, PURCHASE→Purchase, RECEIPT→Receipt, PAYMENT→Payment, CONTRA→Contra,
    the rest→Journal;
  - each voucher has a stable `GUID`/`REMOTEID` (our voucher id plus business), so re-importing
    updates instead of duplicating;
  - invoices carry bill-wise details (`BILLALLOCATIONS`, from C10), so outstanding balances match in
    Tally;
  - cancelled vouchers go out cancelled;
  - stock items are not exported: accounting-only vouchers, inventory stays in this app. If the CA
    wants stock in Tally, that's a later change.
- An Excel day book and ledgers go out alongside, for a CA who doesn't import.
- **Tests:** the XML parses, debits equal credits per voucher, the same GUID is produced on
  re-export, and a golden file for a small fixture.
- **Check with the CA before building:** Tally Prime version, and the company's ledger and group
  names, so the export matches their existing ledgers rather than creating duplicates.

## Done when

- Each business has its own settings row.
- GST works switched on and off.
- Bank accounts reconcile to the bank.
- Chicken Center and Layer both use periodic stock.
- Feeds' full history is in the ledger and its check report shows zero differences.
- The CA can import a month into Tally without fixing anything by hand.
