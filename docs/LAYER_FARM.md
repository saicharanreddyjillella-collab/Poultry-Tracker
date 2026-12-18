# Layer Farm — what the app does

Sai Ram Layer Farm's app: flocks of laying hens, the eggs they lay, what they eat, what's sold, and
what it all earns. It runs on the shared books (see [ARCHITECTURE.md](ARCHITECTURE.md)), so every
sale, purchase and payment is in one set of accounts with the other businesses.

## Who can do what

| | Owner (admin) | Manager |
|---|---|---|
| Daily entries, sales, purchases, collections, payments, expenses, stock counts | ✓ | ✓ |
| See money (rates, costs, cash, profit) | ✓ | ✓ |
| Correct an entry inside the edit window (default 3 days) | ✓ | ✓ |
| Correct an older entry | ✓ | asks — needs a reason and the owner's approval |
| Settings (switches, alert margins, edit window), sheds, egg grades, cost centres | ✓ | — (reads lists) |
| Place, edit or delete a flock or farm (a flock with entries, sales or costs can't be deleted; its birds can't change once entries exist — correct with deaths or culls) | ✓ | — (reads) |
| Credit limits and days; allow a sale over the limit | ✓ | — |
| Reverse a transaction, cancel an invoice, close / reopen a flock, day close, activity log | ✓ | — |

## Admin switches (Settings) — all off by default

| Switch | Off | On |
|---|---|---|
| Track flocks by shed | a flock is entered and reported as one | flocks can be split across sheds; one daily entry per shed; birds can be moved between sheds |
| Grade eggs | the daily entry takes just the number of eggs | from the day it's switched on, good eggs are entered by grade; stock and sales go by grade; earlier days stay plain counts |
| Fixed asset register | no Fixed assets page | owner keeps sheds and equipment in a register, posts depreciation monthly, sells with gain or loss; give Depreciation a sharing rule to reach the flocks |
| Share overheads at month end | a shared expense is split across the flocks by live birds the day it is entered | costs with a rule wait, and are split after the month is over by bird-days, eggs laid or feed kg; only expenses from the day it is switched on |

Also in Settings: edit window (days), alert margins (laying drop in points, deaths % of birds a day,
feed intake drop %; 0 turns one off), egg grades, sheds, other cost centres (a tractor, a shed…).

## Screens

**Farm**
- **Today** — entries due today, eggs and laying % today, the last 14 days, egg stock (by grade when
  grading is on), changes waiting for approval, and *Needs a look*: laying drop against the flock's own
  last 7 days (urgent when two days running), deaths over the margin, feed intake drop, low stock.
- **Daily entry** — made for a phone: every active flock (or shed), due first; eggs, broken, feed,
  deaths, culls, optional egg weight; the next flock opens after saving.
- **Flocks** — place a flock (birds, date, age when placed — 0 for chicks reared here, e.g. 17 for
  point-of-lay birds; sheds when that switch is on). A flock's page shows production (daily or by week
  of age: laying %, eggs per hen housed, feed per bird / egg / dozen, egg weight, losses, with a
  chart), corrections, birds per shed, spent-hen sales, closing, and the flock report (below).
- **Sales & purchases** — egg sale (makes an invoice; checked against egg stock and the trader's
  credit limit), purchases (make a supplier bill; stock comes in), feed to a flock, medicine / vaccine
  applied, collections and payments (set against picked bills, the rest to the oldest), expenses
  (charged to one flock or split across flocks by birds).
- **Feed Mill** — make feed from raw materials; its cost per kg comes from what went in.
- **Stock** — feed, raw materials and medicine on hand at average cost, reorder levels, physical counts
  (differences valued at average cost), past counts.

**The flock report** (flock page → *Report to date*; shown by itself once the flock is closed) runs to
any report date, with a second column for a chosen period:
- the flock card: farm, sheds, placed on, age, rearing or laying;
- birds placed, died, culled, sold and alive; eggs laid (by grade when grading is on), hen-day % from the
  day laying began, per hen housed, sold, broken, in stock; feed in kg, g per bird per day, kg per dozen;
- costs — chicks, feed at batch cost, medicine and vaccines, labour, **shed share** (expenses split across
  flocks), other — each in total, per bird and per egg, and each opens to its entries;
- income — egg sales and average rate, spent hens, manure, eggs in stock at the lower of cost to produce and the last four weeks' egg rate (an estimate,
  not in the books), money received, and what is still due by customer and age;
- where it stands — profit or loss (the same as its row in *By flock*), money tied up, payback (the week
  it covered its costs, or weeks to go at the last four weeks' rate), cost and sale rate per egg, and the
  break-even egg rate;
- by shed (birds, eggs, feed) when sheds are tracked.

*Reports → Farm report* is the same for a whole farm or all farms, added up from the flocks. The report
says on the line what it can't show yet: breed and breed standards, eggs used on the farm, the NECC
rate, money by shed.

**Accounts**
- **Transactions** — everything posted, by kind; owner reverses a mistake (the record stays, marked
  reversed); egg sales, purchases and spent-hen sales link to their invoice.
- **Invoices & bills** — numbered sales invoices (SRL/26-27/0001) and supplier bills (SRL-B/…), paid
  status; a form for other sales and bills with lines (spent hens, manure, transport…); each invoice
  prints on A4 and can be sent on WhatsApp.
- **Who owes what** — traders and suppliers by age (0–30, 31–60, 60+ days), advance, overdue against
  credit days, over-limit; each party's open bills; statement and payment reminder on WhatsApp.
- **Masters** — parties, items, accounts. **Reports** — P&L, profit by flock, balance sheet, cash book,
  trial balance.
- Owner: **Settings → Business details** — name, address, phone, GSTIN, invoice and bill number prefixes,
  WhatsApp name; stock method and GST registration (asks to confirm).
- Owner: **Chart of accounts** — the group tree (as in Tally) with every ledger under its group; add your own
  groups, move ledgers (a move that changes how a ledger is read asks first).
- Owner: **Share overheads** (when that switch is on) — give a running cost a rule (electricity by bird-days,
  labour by eggs, fuel by feed kg…). Expenses of that kind then wait, and after the month is over one button
  splits them across the flocks: the preview shows each flock's figure and share first. The farm's profit
  doesn't change, running it again only picks up late bills, and a share can be undone.
- Owner: **Fixed assets** (when that switch is on) — add a shed or machine (cost, date, rate, reducing balance or
  straight line); each month, once it is over, one button posts the depreciation (months go in order, the latest can be
  undone). Selling shows the gain or loss before you confirm. To put shed depreciation on the flocks, leave the asset
  "charged to the business" and give Depreciation a rule on **Share overheads**; post the month's depreciation first.
- **Move money** — cash put in the bank, taken out, bank to UPI. Profit doesn't change; the owner can undo a move.
- **Credit note / Debit note** — on an invoice or bill, take back some of each line (returned eggs, an allowance on
  price, feed sent back). What the customer owes (or you owe) falls and the sale is lowered on the flock; money
  received is unchanged. Cancelling an invoice that has a note means cancelling the note first.
- Owner: **Day Close** (lock the books up to a date), **Activity** (who changed what), **Settings**.

## How profit is worked out

The P&L is the standard business formula:

```
  Revenue                       egg sales, spent hens, manure…
− Cost of goods sold            opening stock + purchases − closing stock (stock at average cost)
= Gross profit
− Operating expenses            labour, power, transport…
= Net profit
```

A **flock's profit** uses the same formula from its cost centre: its sales minus its chicks, the feed
and medicine it used, and its share of expenses. In Reports → *By flock*, the flocks plus a *Shared*
row (costs not charged to a flock, stock differences) add up to the P&L's net profit.

Behind it (for the books): purchases are booked as expenses and stock on hand is counted back at
average cost; feed and medicine a flock uses are charged to that flock against an offset line, so the
business total doesn't change; feed batches only move stock.

## A flock's life

1. **Place** it (owner: Flocks → + Flock): birds, date, age when placed, sheds if used.
2. **Every day**: the daily entry (phone). Feed and medicine go to it from Sales & purchases.
3. **Sell eggs** (Sales & purchases → Egg Sale) — an invoice each time; collect money against it.
4. **Watch** Today's alerts and the flock's weekly production.
5. **End of lay**: sell the spent hens (flock page → Sell spent hens, by kg or per bird).
6. **Close** it once no birds are left (owner). The flock report is its final result.

## Not built yet

Vaccination schedule and treatments, body weight, shed environment, the owner's daily WhatsApp
summary, GST, bank reconciliation. Parked: daily NECC egg rate (L9) and feed phases (L12, formulas
change too often to be worth it) — if either is ever built, it will be an admin switch, off by default.
