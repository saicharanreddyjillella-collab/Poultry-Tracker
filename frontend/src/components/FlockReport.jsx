import { Fragment, useState } from 'react';

import { layerAPI, getErrorMessage } from '../api/client';
import useLoader from '../utils/useLoader';
import { todayISO } from '../utils/dates';
import { fmtDate } from '../utils/format';
import { Panel, StatTile } from './ui';

const num = (n, places = 2) => (n == null ? '—' : Number(n).toLocaleString('en-IN', { maximumFractionDigits: places }));
const rupees = (n, places = 2) => (n == null ? '—'
  : `${Number(n) < 0 ? '−' : ''}₹${Math.abs(Number(n)).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: places })}`);
const pct = (n) => (n == null ? '—' : `${num(n)}%`);

const Note = ({ children }) => (children ? <span className="muted small" style={{ display: 'block' }}>{children}</span> : null);

/** One table of figures: a row per figure, a "To date" column and, when a period is picked, a "Period" one. */
function Figures({ label, rows, data, detail }) {
  const columns = [['To date', data.to_date], ...(data.period ? [['Period', data.period]] : [])];
  return (
    <div className="table-wrapper">
      <table className="data-table cards-on-phone" aria-label={label}>
        <thead><tr><th>Figure</th>{columns.map(([name]) => <th key={name} className="r">{name}</th>)}</tr></thead>
        <tbody>
          {rows.filter(Boolean).map(row => (
            <Fragment key={row.label}>
              <tr className={row.strong ? 'row-total' : ''}>
                <td className="cell-main cell-wide">
                  {row.onOpen
                    ? <button type="button" className="link-btn cell-title" style={{ margin: 0 }} aria-expanded={row.open} onClick={row.onOpen}>{row.label}</button>
                    : <span className="cell-title">{row.label}</span>}
                  <Note>{row.note}</Note>
                </td>
                {columns.map(([name, col]) => (
                  <td key={name} data-label={name} className={`r num ${row.tone?.(col) || ''}`}>
                    <span>{row.value(col)}{row.sub && <Note>{row.sub(col)}</Note>}</span>
                  </td>
                ))}
              </tr>
              {row.open && detail && <tr><td className="cell-wide" colSpan={columns.length + 1}>{detail}</td></tr>}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** The entries behind one cost or income line, to the report date. */
function LineEntries({ load, showFlock }) {
  const [state, setState] = useState({ rows: null, error: '' });
  useLoader((isCurrent) => {
    load()
      .then(r => { if (isCurrent()) setState({ rows: r.data, error: '' }); })
      .catch(err => { if (isCurrent()) setState({ rows: [], error: getErrorMessage(err) }); });
  }, []);
  if (state.error) return <p className="text-danger small">{state.error}</p>;
  if (!state.rows) return <p className="muted small">Loading…</p>;
  if (!state.rows.length) return <p className="muted small">No entries.</p>;
  return (
    <table className="data-table" aria-label="Entries">
      <thead><tr><th>Date</th><th>Details</th><th className="r">Amount</th></tr></thead>
      <tbody>
        {state.rows.map((e, i) => (
          <tr key={i}>
            <td>{fmtDate(e.date)}</td>
            <td>{showFlock ? `${e.flock}: ` : ''}{e.narration || e.account}</td>
            <td className="r num">{rupees(e.amount)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function payback(p, closed) {
  if (p.status === 'paid') return p.week != null ? `Paid back in week ${p.week}` : `Paid back on ${fmtDate(p.date)}`;
  if (p.status === 'weeks') return `${p.weeks} weeks to go`;
  if (p.status === 'not') return closed ? 'Did not pay back' : 'Not paying back now';
  return 'No costs yet';
}

/**
 * The flock report: one flock (`flockId`), or a whole farm when no flock is given. Figures run to the
 * report date; picking a period adds a second column. `refreshKey` reloads it after an entry is saved.
 */
export default function FlockReport({ flockId, refreshKey }) {
  const [asOf, setAsOf] = useState(todayISO());
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [farm, setFarm] = useState('');
  const [farms, setFarms] = useState([]);
  const [state, setState] = useState({ report: null, error: '' });
  const [open, setOpen] = useState('');
  const farmMode = !flockId;

  const params = { as_of: asOf, ...(from ? { from, ...(to ? { to } : {}) } : {}), ...(farmMode && farm ? { farm } : {}) };
  const query = JSON.stringify(params);

  useLoader((isCurrent) => {
    if (farmMode) layerAPI.farms().then(r => { if (isCurrent()) setFarms(r.data); }).catch(() => {});
  }, [farmMode]);
  useLoader((isCurrent) => {
    (farmMode ? layerAPI.farmReport(params) : layerAPI.flockReport(flockId, params))
      .then(r => { if (isCurrent()) setState({ report: r.data, error: '' }); })
      .catch(err => { if (isCurrent()) setState(s => ({ report: s.report, error: getErrorMessage(err) })); });
  }, [flockId, query, refreshKey]);

  const title = farmMode ? 'Farm report' : 'Flock report';
  const { report: r, error } = state;

  const entriesFor = (line) => (
    <LineEntries key={`${line}-${asOf}-${farm}-${refreshKey}`} showFlock={farmMode}
                 load={() => (farmMode ? layerAPI.farmReportEntries({ line, as_of: asOf, ...(farm ? { farm } : {}) })
                   : layerAPI.flockReportEntries(flockId, { line, as_of: asOf }))} />
  );
  const opener = (line) => ({ open: open === line, onOpen: () => setOpen(open === line ? '' : line) });

  const controls = (
    <div className="filter-row no-print">
      {farmMode && (
        <label className="date-inline">Farm <select value={farm} onChange={e => { setFarm(e.target.value); setOpen(''); }}>
          <option value="">All farms</option>
          {farms.map(f => <option key={f.id} value={f.id}>{f.name}</option>)}
        </select></label>
      )}
      <label className="date-inline">Report date <input type="date" value={asOf} max={todayISO()} onChange={e => setAsOf(e.target.value || todayISO())} /></label>
      <label className="date-inline">Period from <input type="date" value={from} max={to || asOf} onChange={e => setFrom(e.target.value)} /></label>
      <label className="date-inline">Period to <input type="date" value={to} min={from} max={asOf} disabled={!from} onChange={e => setTo(e.target.value)} /></label>
    </div>
  );

  return (
    <Panel title={title} className="flock-report"
           actions={<button type="button" className="btn btn-secondary btn-sm" onClick={() => window.print()}>Print</button>}>
      <div className="panel-body">
        {controls}
        {error && <div className="error-msg" role="alert">{error}</div>}
        {!r ? (!error && <p className="muted">Loading…</p>) : <Body r={r} opener={opener} entriesFor={entriesFor} open={open} />}
      </div>
    </Panel>
  );
}

function Body({ r, opener, entriesFor, open }) {
  const farmMode = r.scope === 'farm';
  const now = r.to_date;
  const closed = r.flock?.status === 'CLOSED';
  const detail = open ? entriesFor(open) : null;
  const tone = (get) => (col) => (Number(get(col)) < 0 ? 'tone-danger' : '');

  const birdRows = [
    { label: 'Birds placed', value: c => num(c.birds.placed) },
    { label: 'Died', value: c => num(c.birds.died) },
    { label: 'Mortality', value: c => pct(c.birds.mortality_pct), note: 'No breed standard set up yet, so nothing to compare with.' },
    { label: 'Culled', value: c => num(c.birds.culled) },
    { label: 'Sold', value: c => num(c.birds.sold) },
    { label: 'Alive', value: c => num(c.birds.alive), strong: true },
  ];

  const grades = now.eggs.by_grade;
  const productionRows = [
    { label: 'Eggs laid', value: c => num(c.eggs.laid) },
    ...grades.map(g => ({ label: `— ${g.name}`, value: c => num(c.eggs.by_grade.find(x => x.grade === g.grade)?.eggs || 0) })),
    { label: 'Hen-day %', value: c => pct(c.eggs.hen_day_pct), note: 'Counted from the day laying began.' },
    { label: 'Eggs per hen housed', value: c => num(c.eggs.per_hen_housed, 1), note: 'No breed standard set up yet, so nothing to compare with.' },
    { label: 'Eggs sold', value: c => num(c.eggs.sold) },
    { label: 'Eggs used on the farm', value: () => '—', note: 'Not recorded yet; eggs used on the farm are still counted in stock.' },
    { label: 'Eggs broken', value: c => num(c.eggs.broken) },
    { label: 'Eggs in stock', value: c => num(c.eggs.in_stock) },
    { label: 'Feed eaten', value: c => `${num(c.feed.kg)} kg` },
    { label: 'Feed per bird per day', value: c => (c.feed.per_bird_day_g == null ? '—' : `${num(c.feed.per_bird_day_g, 1)} g`) },
    { label: 'Feed per dozen eggs', value: c => (c.feed.per_dozen_kg == null ? '—' : `${num(c.feed.per_dozen_kg, 3)} kg`) },
  ];

  const perHeadAndEgg = (key) => (c) => (Number(c.costs[key].total)
    ? `${rupees(c.costs[key].per_bird)} a bird · ${rupees(c.costs[key].per_egg)} an egg` : null);
  const costRows = [
    ...r.cost_lines.map(l => ({
      label: l.name, value: c => rupees(c.costs[l.key].total), sub: perHeadAndEgg(l.key), ...opener(l.key),
      note: l.key === 'shed_share' && `This flock's part of the farm's shared expenses, split when entered or by the month-end rules (shared labour is on the labour line).${Number(r.unshared) > 0 ? ` ${rupees(r.unshared)} of costs from earlier months is still waiting to be shared.` : ''}`,
    })),
    { label: 'Total costs', value: c => rupees(c.costs.total.total), sub: perHeadAndEgg('total'), strong: true },
  ];

  const incomeRows = [
    ...r.income_lines.filter(l => l.key !== 'other_income' || Number(now.income.other_income))
      .map(l => ({ label: l.name, value: c => rupees(c.income[l.key]), ...opener(l.key) })),
    { label: 'Average egg rate, per tray', value: c => rupees(c.income.egg_rate_per_tray),
      note: "The daily NECC rate isn't recorded yet, so there is no comparison." },
    { label: 'Billed in all', value: c => rupees(c.income.billed), strong: true },
    { label: 'Eggs in stock, at cost to produce', value: c => rupees(c.income.stock_value),
      note: "An estimate: the lower of the flock's cost per egg and the last four weeks' egg rate. It is not in the books." },
    { label: 'Total earned', value: c => rupees(c.income.earned), strong: true },
    { label: 'Money received', value: c => rupees(c.income.received) },
  ];

  const standingRows = [
    { label: 'Profit or loss (as in the books)', value: c => rupees(c.standing.profit), tone: tone(c => c.standing.profit), strong: true },
    { label: 'Profit counting eggs in stock', value: c => rupees(c.standing.profit_with_stock), tone: tone(c => c.standing.profit_with_stock) },
    { label: 'Money still tied up (cost − received)', value: c => rupees(c.standing.tied_up) },
    { label: 'Cost per egg', value: c => rupees(c.standing.cost_per_egg, 4) },
    { label: 'Average sale rate per egg', value: c => rupees(c.standing.sale_rate_per_egg, 4) },
    { label: 'Break-even egg rate, per egg', value: c => rupees(c.standing.break_even_per_egg, 4),
      sub: c => (c.standing.break_even_per_tray == null ? null : `${rupees(c.standing.break_even_per_tray)} a tray`),
      note: 'The rate the eggs laid need to fetch to cover costs, after other income.' },
  ];

  return (
    <>
      {r.flock ? (
        <p className="farm-meta" aria-label="Flock card">
          <strong>{r.flock.name}</strong> · {r.flock.farm_name}{r.flock.sheds.length ? ` · ${r.flock.sheds.join(', ')}` : ''} · placed {fmtDate(r.flock.placement_date)} · age {r.flock.age_weeks} weeks {r.flock.age_days_over} days
          {' '}· {closed ? `closed ${fmtDate(r.flock.closed_on)}` : r.flock.phase}<Note>Breed not recorded yet.</Note>
        </p>
      ) : (
        <p className="farm-meta">{r.farm.name} · {r.flocks.length} flock{r.flocks.length === 1 ? '' : 's'}
          <Note>Costs not charged to any flock are under Shared in Reports → By flock.</Note></p>
      )}

      <div className="stats-grid tiles">
        <StatTile label="Profit to date" value={rupees(now.standing.profit)} tone={Number(now.standing.profit) >= 0 ? 'ok' : 'danger'} />
        <StatTile label="Cost per egg" value={rupees(now.standing.cost_per_egg)} />
        <StatTile label="Break-even per egg" value={rupees(now.standing.break_even_per_egg)} />
        <StatTile label="Money tied up" value={rupees(now.standing.tied_up)} />
        <StatTile label="Payback" value={payback(r.payback, closed)} />
      </div>

      {farmMode && (
        <Panel title="Flocks on this report">
          <div className="table-wrapper">
            <table className="data-table cards-on-phone" aria-label="Flocks on this report">
              <thead><tr><th>Flock</th><th className="r">Alive</th><th className="r">Eggs</th><th className="r">Costs</th><th className="r">Income</th><th className="r">Profit</th></tr></thead>
              <tbody>
                {r.flocks.map(f => (
                  <tr key={f.flock_id}>
                    <td className="cell-main"><span className="cell-title">{f.name}</span></td>
                    <td data-label="Alive" className="r num">{num(f.alive)}</td>
                    <td data-label="Eggs" className="r num">{num(f.eggs)}</td>
                    <td data-label="Costs" className="r num">{rupees(f.cost)}</td>
                    <td data-label="Income" className="r num">{rupees(f.income)}</td>
                    <td data-label="Profit" className={`r num ${Number(f.profit) < 0 ? 'tone-danger' : ''}`}>{rupees(f.profit)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}

      {r.period_dates && <p className="muted small">Period: {fmtDate(r.period_dates.from)} to {fmtDate(r.period_dates.to)}. Birds alive and eggs in stock are as at the end of it.</p>}

      <Panel title="Birds"><Figures label="Birds" rows={birdRows} data={r} /></Panel>
      <Panel title="Production"><Figures label="Production" rows={productionRows} data={r} /></Panel>
      <Panel title="Costs" actions={<span className="muted small">Pick a line to see its entries</span>}>
        <Figures label="Costs" rows={costRows} data={r} detail={detail} />
      </Panel>
      <Panel title="Income"><Figures label="Income" rows={incomeRows} data={r} detail={detail} /></Panel>

      <Panel title="Still due">
        {r.due.length ? (
          <div className="table-wrapper">
            <table className="data-table cards-on-phone" aria-label="Still due">
              <thead><tr><th>Customer</th><th className="r">0–30 days</th><th className="r">31–60 days</th><th className="r">Over 60 days</th><th className="r">Total</th></tr></thead>
              <tbody>
                {r.due.map(d => (
                  <tr key={d.party_id}>
                    <td className="cell-main"><span className="cell-title">{d.name}</span></td>
                    <td data-label="0–30 days" className="r num">{rupees(d['0_30'])}</td>
                    <td data-label="31–60 days" className="r num">{rupees(d['31_60'])}</td>
                    <td data-label="Over 60 days" className="r num">{rupees(d['61_plus'])}</td>
                    <td data-label="Total" className="r num"><strong>{rupees(d.total)}</strong></td>
                  </tr>
                ))}
              </tbody>
              <tfoot><tr className="row-total"><td>Total due</td><td /><td /><td /><td className="r num">{rupees(r.due_total)}</td></tr></tfoot>
            </table>
          </div>
        ) : <p className="panel-body muted">Nothing is due for these sales.</p>}
      </Panel>

      <Panel title="Where it stands"><Figures label="Where it stands" rows={standingRows} data={r} /></Panel>

      {r.sheds.length > 0 && (
        <Panel title="By shed" actions={<span className="muted small">Money isn't split by shed yet; it comes with fixed assets.</span>}>
          <div className="table-wrapper">
            <table className="data-table cards-on-phone" aria-label="By shed">
              <thead><tr><th>Shed</th><th className="r">Alive</th><th className="r">Eggs</th><th className="r">Hen-day %</th><th className="r">Feed kg</th>{r.period_dates && <th className="r">Eggs in period</th>}</tr></thead>
              <tbody>
                {r.sheds.map(s => (
                  <tr key={s.shed}>
                    <td className="cell-main"><span className="cell-title">{s.name}</span></td>
                    <td data-label="Alive" className="r num">{num(s.alive)}</td>
                    <td data-label="Eggs" className="r num">{num(s.to_date.eggs)}</td>
                    <td data-label="Hen-day %" className="r num">{pct(s.to_date.hen_day_pct)}</td>
                    <td data-label="Feed kg" className="r num">{num(s.to_date.feed_kg)}</td>
                    {r.period_dates && <td data-label="Eggs in period" className="r num">{num(s.period.eggs)}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </>
  );
}
