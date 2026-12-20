# Finishing the accounting core — build plan

Status: agreed with the owner on 4 Dec 2026, before Layer Phase 3. The aim: the core works like Tally. Built by Claude Code (Sonnet writes,
Opus reviews each step). Read `docs/ACCOUNTING_DESIGN.md` §14 first: everything here extends it.

## Current scope (4 Dec 2026, supersedes the order below)

The owner does **not** want a copy of Tally. Keep only the Tally basics the books need, and build what
Tally can't do: follow each flock's money. The feature list with ids (F = flock, G = Tally's gaps,
B = foundations) is the claude.ai doc "Accounting core — features needed now". Build in this order,
one feature per commit, tests green, push after each:

1. **B1 businesses as settings**: §1 below.
2. **B2 account groups**: §2 below, Tally's group tree. Reports must not change by a paisa.
3. **The flock report.** Each flock is a cost centre; open its report for any date. It shows
   life-to-date figures, plus a column for a chosen period:
   - **Flock card**: flock, shed, breed; placed on; age; phase (rearing or laying); birds placed,
     died, culled, sold and alive; mortality % against the breed standard.
   - **Production**: eggs laid (by grade if grading is on); hen-day %; eggs per hen housed against
     the standard; eggs sold, used, broken and in stock; feed eaten as kg, g per bird per day and kg
     per dozen.
   - **Costs**: chicks, feed (at batch cost), medicine and vaccines, labour and supervision, shed
     share. Each as a total, per bird housed and per egg, and each opens to its entries.
   - **Income**: egg sales billed (with average rate against NECC), cull and spent-hen sales,
     manure, eggs in stock at cost to produce (F7), total earned, money received, and still due by
     customer and age.
   - **Where it stands**: profit or loss to date; money still tied up (cost − received); payback week,
     or weeks to go at the current rate; cost per egg against sale rate; break-even egg rate.
   - **Roll-up**: to shed and whole farm. The same report serves a Feeds broiler batch, with birds and
     kg sold in place of eggs.
   *Built (14 Dec 2026) for Layer flocks and farms. Waiting on other work: breed and breed standards, eggs used
   on the farm, the NECC comparison (parked), the shed share by rules (step 4), money by shed, and the Feeds
   broiler batch (Feeds does not post to these books yet).*
4. **G3 overhead sharing rules**: electricity, labour and so on, shared across flocks by bird-days,
   eggs or feed kg, run at month end, so the "shed share" line is real.
   *Built (17 Dec 2026) for Layer, behind the switch "Share overheads at month end". Sharing is to flocks; money
   by shed needs shed cost centres and comes with step 5.*
   *Steps 3 and 4 were then moved into the core (17 Dec 2026): `statement` and `allocation` services, with Layer
   plugging in. Step 5 is built in the core.*
5. **G1 fixed asset register with monthly depreciation**, charged to the shed or business.
   *Built (18 Dec 2026) in the core for every business: cost, date, rate, WDV or straight line, charged to a cost
   centre or the business; monthly posting; sale works out gain or loss. Layer's shed depreciation reaches flocks
   through the ordinary overhead rules. Not yet: moving an asset between sheds, revaluation, tax-style half-year rules.*
6. *Built (18–19 Dec 2026):* **B3** contra and credit/debit notes; **B4** full GST, switched per business by
   `gst_registered` (tax on sales and purchases, notes, round-off, GST paid, GSTR-1 / GSTR-3B summaries, month-end
   set-off and Pay GST).
7. **Re-plan, 19 Dec 2026. Build only these, in order, one commit each, stop for review after each:**
   1. B4 fix: GSTR-1 B2C-large limit is ₹1 lakh from 1 Aug 2024 (₹2.5 lakh before), a dated list. *Built (20 Dec).*
   2. **B6** core reports with drill-down: Balance Sheet, P&L (gross then net), Trial Balance, Day Book, cash and bank
      books, ledgers, outstandings, stock summary; group → ledger → entry → source record; Excel and PDF. Generic.
   3. **B8** Feeds onto the core with all history (§8): plan shown first. Traders become parties (with a merge
      screen), go-live trader balances entered by the owner, rate-less sales listed for the owner to fill, an
      idempotent `--dry-run` command, a check report matching Feeds totals to the paisa, run on a copy of live first.
      `release/feeds-only` needs the accounting apps: that deploy change is planned separately; never force-push it.
   4. **F13** broiler batches in progress: Feeds' unsold batch costs held as stock at month end.
8. **Deferred until after real use:** B5 bank ticking, B7 Chicken Center periodic, G4, G6–G13, and the rest.

**Not now:** the flock-as-asset write-off (F3, F4); orders, delivery and receipt notes; reversing
journals and memo as types; ratio analysis; full GST returns; the Tally export; Tally-style keyboard
entry (§9 below is parked). §3 is cut down to what step 6 lists.

## Owner's decisions

| Question | Decision |
|---|---|
| GST | None of the businesses sells anything taxable: live birds, eggs and poultry feed are nil-rated. Premix, medicines and similar *purchases* carry GST. Build full GST into the core anyway, switched per business, so the core can serve a GST-registered business later. |
| Feeds history | Post **all** past Feeds records into the books, not just from a cut-over date. |
| Like Tally | The core should work like Tally itself: Tally's group tree and reports with drill-down, all of Tally's voucher types, and Tally-style keyboard entry. |
| Export | No Tally export. The CA works from this app's reports, with Excel and PDF downloads. |
| Bank | Reconcile by ticking entries as cleared, with the bank date. No statement import. |

## Build order

Each step is one branch of work, carried to `release/layer` where it applies, with tests and an Opus
review before the next one starts.

1. **C7 businesses as data**: everything after this reads its settings from here.
2. **Groups (Tally's chart of accounts)**: ledgers sit under groups, and reports are built from them.
3. **Voucher types**: all of Tally's, with numbering per type. Contra entries live here.
4. **C9 GST**: needs the credit and debit notes from step 3.
5. **C13 bank reconciliation**.
6. **Reports with drill-down**: Tally's reports, each one opening down to the voucher.
7. **Chicken Center on periodic stock**.
8. **Feeds onto the core, with all history**: the largest data step; needs steps 1–3 and the TDS
   ledger.
9. **Tally-style keyboard entry**: the largest UI step; built last, on top of everything above.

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

## 2. Groups: Tally's chart of accounts

**Why:** today a ledger has only a type (asset, liability and so on) and a P&L group. Tally puts every
ledger under a group, groups can sit inside groups, and every report is laid out by group.

- New model `AccountGroup`: name, parent, nature (Asset, Liability, Income or Expense),
  `affects_gross_profit`, `business` (blank = shared), `reserved`. Reserved groups are Tally's and
  can't be deleted or renamed.
- Seed Tally's 15 primary groups and their standard sub-groups:

  | Nature | Groups |
  |---|---|
  | Liability | Capital Account (Reserves & Surplus); Loans (Liability) (Bank OD A/c, Secured Loans, Unsecured Loans); Current Liabilities (Duties & Taxes, Provisions, Sundry Creditors); Suspense A/c |
  | Asset | Fixed Assets; Investments; Current Assets (Bank Accounts, Cash-in-Hand, Deposits (Asset), Loans & Advances (Asset), Stock-in-Hand, Sundry Debtors); Misc. Expenses (ASSET) |
  | Income | Sales Accounts; Direct Incomes; Indirect Incomes |
  | Expense | Purchase Accounts; Direct Expenses; Indirect Expenses |

  Branch / Divisions is left out, because each business already has its own books.
- `Account.group` is a foreign key, required. `type` and `pnl_group` are then derived from the group
  and kept only as read-only properties, so existing code keeps working.
  - COGS = Purchase Accounts + Direct Expenses;
  - OPEX = Indirect Expenses.
- **Flock charges:** a new sub-group "Charged to flocks", under Direct Expenses, with a
  `nets_to_zero` flag. It keeps today's FLOCK behaviour: it shows in profit per flock, and nets to
  nothing for the business.
- **Parties** stay as sub-ledgers of their control ledger (DEBTORS under Sundry Debtors, CREDITORS
  and FARMERPAY under Sundry Creditors). In reports a party shows as a ledger under its group, as
  in Tally.
- A data migration puts every existing ledger into a group: CASH → Cash-in-Hand, BANK and UPI → Bank
  Accounts, stock ledgers → Stock-in-Hand, SALES/EGGSALES/… → Sales Accounts, the purchase ledgers →
  Purchase Accounts, TRANSPORT/LABOUR/… → Indirect Expenses (MILLING → Direct Expenses), CAPITAL and
  OBE → Capital Account.
  - The migration test checks that the Trial Balance, P&L and Balance Sheet totals don't change by
    a paisa.
- **Screens:** create, alter and delete groups (only empty, non-reserved ones can be deleted), and
  move a ledger to another group. Moving a ledger between natures, for example from an expense group
  to an asset group, needs the owner and a warning.

## 3. Voucher types

**Why:** Tally has a fixed set of voucher types, each with its own rules and numbering. The core has
some of them under different names.

- New model `VoucherType`: name, `base` (one of the types below), numbering prefix and suffix,
  `restart_yearly`, `business`, `active`. The owner can add his own types on top of a base, for
  example "Egg Sale" on Sales with prefix `ES/`. Every voucher gets a number from its type, not just
  invoices.

| Base | Effect | Notes |
|---|---|---|
| Contra (F4) | Cash ↔ bank only | New |
| Payment (F5), Receipt (F6) | Money out and in | Exist |
| Journal (F7) | Any ledgers | Exists |
| Sales (F8), Purchase (F9) | Invoice, stock and bill-wise | Exist (C8) |
| Credit Note (Ctrl+F8) | Sales return or allowance: reduces a debtor, returns stock, set against the original bill | New |
| Debit Note (Ctrl+F9) | Purchase return or claim: reduces a creditor, sends stock out, set against the bill | New |
| Sales Order, Purchase Order | No effect on the books; tracks what is still pending | New; a pending-orders report |
| Delivery Note, Receipt Note | Stock moves with no money yet; invoiced against later | New; pending notes show until invoiced |
| Stock Journal | Stock transfer, consumption, manufacture (raw in → finished out) | Today's PRODUCTION and Layer feed batches move onto this |
| Physical Stock | A stock count | Today's `StockCount` |
| Memo | Recorded but with no effect until turned into a real voucher | Today's `memo=True` |
| Reversing Journal | Has an effect only up to a chosen date (for provisional entries) | New |

- The existing type codes (`EXPENSE`, `SHRINKAGE`, `OPENING`) become voucher types on Payment,
  Journal and Journal bases. A migration gives every existing voucher a type and a number in date
  order, per business and financial year.
- **Altering a voucher** keeps today's safe rule: the old one is reversed and the new one posted
  under the same number, with both kept in the audit trail. On screen it looks like an edit, as in
  Tally.
- **Tests:**
  - numbering per type, restarting each year;
  - a credit note against part of a bill lowers that bill's balance and brings stock back at the
    sale's cost;
  - an order and a delivery note post nothing until invoiced;
  - a reversing journal drops out after its date;
  - after the migration every voucher has a unique number.

## 4. C9: GST (off by default for each business)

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
  liabilities). Also `ROUNDOFF` and `TDSPAY` (TDS payable, a liability, needed by Feeds in step 8).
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
- Cancelling an invoice reverses its tax, and a credit or debit note reverses tax in proportion.
- Turning `gst_registered` on affects only invoices dated after the switch.

## 5. C13: bank reconciliation

- Contra entries (cash deposited in the bank, withdrawn, bank to UPI) come from step 3.
- `Entry` gets:
  - `cleared_on` (date, blank);
  - `instrument_no` (cheque number or UTR).
  
  These are only used on lines against `BANK`, and later against any bank ledger.
- **Several bank accounts:** let the owner add bank ledgers (for example "SBI CA 1234") under the
  Bank Accounts group. `BANK` stays as the default. Payment and receipt forms let the user pick the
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

## 6. Reports with drill-down

Tally's reports, each opening down to the voucher (group → ledger → voucher), with Excel and PDF
downloads, for any period:

- **Balance Sheet** and **Profit & Loss** in Tally's layout. The P&L shows the trading part first:
  opening stock + purchases + direct expenses against sales + direct incomes + closing stock gives
  gross profit, then indirect expenses and incomes give net profit. This is the same formula
  already in use, laid out Tally's way.
- **Trial Balance** by group, expandable to ledgers.
- **Day Book:** all vouchers for a date or a period, filterable by type.
- **Account books:**
  - cash and bank books;
  - ledger;
  - group summary and group vouchers;
  - sales and purchase registers (month by month, then the vouchers);
  - journal register.
- **Statements of accounts:**
  - outstandings, receivable and payable, bill-wise and by group (payables come from C10, built the
    same way as receivables);
  - cost centre (and flock) breakup.
- **Stock:** stock summary (group → item → movements), with quantity and value, at average cost.
- **Cash flow** and **funds flow** by month.
- **Ratio analysis:** working capital, current ratio, quick ratio, debtors' and creditors' days,
  gross and net profit %, inventory turnover.
- **Not now:** budgets, scenarios, interest calculation and cheque printing. They can come later if
  wanted.

## 7. Chicken Center on periodic stock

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

## 8. Feeds onto the core, with all history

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

## 9. Tally-style keyboard entry

A separate **Accounts** workspace in the web app, for the owner and the accountant at a desk. The
existing touch-friendly forms stay as they are for phones and supervisors. Both post through the same
services, so this is a new face on the same books, not a second set of books.

- **Gateway:** a home menu like Tally's Gateway: Create, Alter, Vouchers, Day Book, Balance Sheet,
  Profit & Loss, Stock Summary, Ratio Analysis, Display More Reports. Each entry has a highlighted
  letter that opens it.
- **Voucher keys:** F4 Contra, F5 Payment, F6 Receipt, F7 Journal, F8 Sales, F9 Purchase,
  Ctrl+F8 Credit Note, Ctrl+F9 Debit Note, F10 other voucher types. Alt+F2 changes the period, and
  F2 changes the voucher date.
- **Moving through a voucher:**
  - Enter moves to the next field; Backspace on an empty field goes back one field;
  - Esc goes back one level, asking before it throws away a voucher with entries in it;
  - Ctrl+A saves the voucher; Page Up and Page Down step through earlier and later vouchers.
- **Ledger and item pickers:**
  - type-ahead, showing each ledger's current balance;
  - limited to the ledgers each voucher type allows, the same way Tally does it (a Contra only
    offers cash and bank ledgers);
  - Alt+C creates a ledger or item without leaving the voucher.
- **Bill-wise details:** a pop-up for New Ref, Against Ref, Advance and On Account, using the
  allocations from C10.
- **Cancelling and deleting:** Alt+X cancels a voucher (reverses it and keeps the number);
  Alt+D asks first, and is allowed only where the edit window and book lock allow.
- **Reports:**
  - Enter drills down from any report row, step by step: group → ledger → voucher;
  - Esc comes back up;
  - Alt+P prints, and Ctrl+E downloads Excel.
- The mouse works everywhere too. Every key is listed in a help strip at the side, as Tally shows
  its buttons.
- **Tests:** Playwright runs that do a full day's entries using only the keyboard (a sale, a receipt,
  a contra, a payment, a credit note), then check the Day Book and the Trial Balance.

## Done when

- Each business has its own settings row.
- Every ledger sits in Tally's group tree.
- All of Tally's voucher types post and number correctly.
- GST works switched on and off.
- Bank accounts reconcile to the bank.
- Every report drills down to the voucher.
- Chicken Center and Layer both use periodic stock.
- Feeds' full history is in the ledger, and its check report shows zero differences.
- A day's accounting can be entered start to finish without touching the mouse.
- The CA can work from the app's reports and Excel downloads without asking for a Tally file.
