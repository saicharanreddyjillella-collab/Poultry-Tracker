import { useState } from 'react';

import { accountingAPI, getErrorMessage } from '../api/client';
import ConfirmModal from '../components/ConfirmModal';
import { Panel, StatTile } from '../components/ui';
import { todayISO } from '../utils/dates';
import useLoader from '../utils/useLoader';

const rupees = (n) => `₹${Number(n ?? 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const monthName = (ym) => new Date(`${String(ym).slice(0, 7)}-01T00:00:00`).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' });
const dayName = (d) => new Date(`${d}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
const lastMonth = () => {
  const [y, m] = todayISO().split('-').map(Number);
  return m === 1 ? `${y - 1}-12` : `${y}-${String(m - 1).padStart(2, '0')}`;
};
const errText = (err) => err.response?.data?.error || getErrorMessage(err);
const BLANK = { name: '', asset_account: '', cost: '', in_use_from: todayISO(), method: 'WDV', rate: '', residual: '',
  cost_centre: '', paid_kind: 'account', pay_account: '', pay_party: '', opening_depreciation: '', charge_from: '' };

/** Owner: the fixed asset register, monthly depreciation and sales, for one business. */
export default function FixedAssets({ business }) {
  const [reg, setReg] = useState(null);
  const [opts, setOpts] = useState({ asset_ledgers: [], pay_ledgers: [] });
  const [centres, setCentres] = useState([]);
  const [parties, setParties] = useState([]);
  const [runs, setRuns] = useState([]);
  const [month, setMonth] = useState(lastMonth());
  const [preview, setPreview] = useState({ data: null, error: '' });
  const [form, setForm] = useState(BLANK);
  const [sale, setSale] = useState(null);
  const [version, setVersion] = useState(0);
  const [error, setError] = useState('');
  const [msg, setMsg] = useState('');
  const [confirm, setConfirm] = useState({ open: false });

  useLoader((isCurrent) => {
    const params = { business };
    Promise.all([accountingAPI.fixedAssets(params), accountingAPI.fixedAssetOptions(params), accountingAPI.costCentres(params),
      accountingAPI.parties(params), accountingAPI.depreciationRuns(params)])
      .then(([a, o, c, p, r]) => {
        if (!isCurrent()) return;
        setReg(a.data); setOpts(o.data); setCentres((c.data.results || c.data).filter(x => x.active));
        setParties(p.data.results || p.data); setRuns(r.data);
      })
      .catch(err => { if (isCurrent()) setError(errText(err)); });
  }, [business, version]);
  useLoader((isCurrent) => {
    if (!month) return;
    setPreview({ data: null, error: '' });
    accountingAPI.depreciationPreview({ business, month })
      .then(r => { if (isCurrent()) setPreview({ data: r.data, error: '' }); })
      .catch(err => { if (isCurrent()) setPreview({ data: null, error: errText(err) }); });
  }, [business, month, version]);

  const act = async (call, done) => {
    setError(''); setMsg(''); setConfirm({ open: false });
    try {
      const r = await call();
      setVersion(v => v + 1);
      setMsg(typeof done === 'function' ? done(r) : done);
      return true;
    } catch (err) { setError(errText(err)); return false; }
  };

  const add = async (e) => {
    e.preventDefault();
    const paid_from = form.paid_kind === 'account' ? { kind: 'account', account: form.pay_account }
      : form.paid_kind === 'party' ? { kind: 'party', party: form.pay_party } : { kind: form.paid_kind };
    const body = { business, name: form.name, asset_account: form.asset_account, cost: form.cost, in_use_from: form.in_use_from,
      method: form.method, rate: form.rate, residual: form.residual || 0, cost_centre: form.cost_centre || null, paid_from };
    if (form.paid_kind === 'opening' || form.paid_kind === 'existing') {
      body.opening_depreciation = form.opening_depreciation || 0;
      if (form.charge_from) body.charge_from = form.charge_from;
    }
    if (await act(() => accountingAPI.createFixedAsset(body), 'Asset added.')) setForm(BLANK);
  };
  const post = () => setConfirm({
    open: true, title: `Post depreciation for ${monthName(month)}`,
    message: `${rupees(preview.data.total)} will be written off as depreciation, dated the last day of ${monthName(month)}. You can undo it.`,
    confirmText: 'Post',
    onConfirm: () => act(() => accountingAPI.runDepreciation({ business, month }), `Depreciation posted for ${monthName(month)}.`),
  });
  const undo = (run) => setConfirm({
    open: true, danger: true, title: 'Undo this month', message: `${monthName(run.month)}'s depreciation (${rupees(run.amount)}) will be taken back.`,
    confirmText: 'Undo', onConfirm: () => act(() => accountingAPI.undoDepreciation(run.id), 'Undone.'),
  });
  const remove = (a) => setConfirm({
    open: true, danger: true, title: 'Remove asset', message: `${a.name} and its purchase entry will be taken out of the books.`,
    confirmText: 'Remove', onConfirm: () => act(() => accountingAPI.deleteFixedAsset(a.id), 'Asset removed.'),
  });

  const salePayload = () => ({ date: sale.date, price: sale.price || 0, ...(sale.party ? { party: sale.party } : { received_in: sale.received_in }) });
  const showSale = async (e) => {
    e.preventDefault(); setError('');
    try { setSale({ ...sale, result: (await accountingAPI.previewAssetSale(sale.asset.id, salePayload())).data }); }
    catch (err) { setError(errText(err)); }
  };
  const doSale = () => setConfirm({
    open: true, title: `Sell ${sale.asset.name}`,
    message: `Sold for ${rupees(sale.price || 0)}: ${sale.result.result >= 0 ? 'a gain' : 'a loss'} of ${rupees(Math.abs(sale.result.result))}. You can undo it later.`,
    confirmText: 'Sell',
    onConfirm: async () => { if (await act(() => accountingAPI.sellFixedAsset(sale.asset.id, salePayload()), 'Sale recorded.')) setSale(null); },
  });

  if (!reg) return <div className="page">{error ? <div className="error-msg" role="alert">{error}</div> : <p className="muted">Loading…</p>}</div>;
  const owned = form.paid_kind === 'opening' || form.paid_kind === 'existing';
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Fixed assets</h1>
          <p className="farm-meta">Sheds, cages, machines and vehicles. Each month part of the cost is written off as depreciation; selling one works out the gain or loss.</p>
        </div>
      </div>
      {error && <div className="error-msg" role="alert">{error}</div>}
      {msg && <div className="alert-banner alert-banner-success" role="status">{msg}</div>}

      <div className="stats-grid tiles">
        <StatTile label="Cost" value={rupees(reg.totals.cost)} />
        <StatTile label="Written off so far" value={rupees(reg.totals.written_off)} />
        <StatTile label="Book value" value={rupees(reg.totals.book_value)} />
        <StatTile label="This year's depreciation" value={rupees(reg.totals.this_year)} />
      </div>

      <Panel title="Register">
        <div className="table-wrapper">
          <table className="data-table cards-on-phone" aria-label="Fixed assets">
            <thead><tr><th>Asset</th><th>In use from</th><th>Depreciation</th><th className="r">Cost</th><th className="r">Written off</th><th className="r">Book value</th><th>Charged to</th><th /></tr></thead>
            <tbody>
              {reg.assets.map(a => (
                <tr key={a.id}>
                  <td className="cell-main"><span className="cell-title">{a.name}</span><span className="muted small"> {a.asset_account_name}</span></td>
                  <td data-label="In use from">{dayName(a.in_use_from)}</td>
                  <td data-label="Depreciation">{a.method === 'SL' ? 'Straight line' : 'Reducing balance'} {Number(a.rate)}%</td>
                  <td data-label="Cost" className="r num">{rupees(a.cost)}</td>
                  <td data-label="Written off" className="r num">{rupees(a.written_off)}</td>
                  <td data-label="Book value" className="r num">{a.sold ? `Sold ${dayName(a.sold_on)}` : rupees(a.book_value)}</td>
                  <td data-label="Charged to">{a.cost_centre_name || 'The business'}</td>
                  <td className="r">
                    {a.sold ? <button type="button" className="btn btn-secondary btn-sm" onClick={() => act(() => accountingAPI.undoAssetSale(a.id), 'Sale undone.')}>Undo sale</button>
                      : <>
                        <button type="button" className="btn btn-secondary btn-sm" onClick={() => setSale({ asset: a, date: todayISO(), price: '', received_in: opts.pay_ledgers[0]?.code || '', party: '' })}>Sell</button>
                        {a.can_remove && <button type="button" className="btn btn-secondary btn-sm" onClick={() => remove(a)}>Remove</button>}
                      </>}
                  </td>
                </tr>
              ))}
              {!reg.assets.length && <tr><td colSpan={8} className="muted">No assets yet. Add the first one below.</td></tr>}
            </tbody>
          </table>
        </div>
      </Panel>

      {sale && (
        <Panel title={`Sell ${sale.asset.name}`}>
          <form className="panel-body" onSubmit={showSale} aria-label="Sell an asset">
            <div className="form-row">
              <div className="form-group"><label htmlFor="sale-date">Sold on</label>
                <input id="sale-date" type="date" required value={sale.date} max={todayISO()} onChange={e => setSale({ ...sale, date: e.target.value, result: null })} /></div>
              <div className="form-group"><label htmlFor="sale-price">Price (₹, 0 if scrapped)</label>
                <input id="sale-price" type="number" min="0" step="0.01" value={sale.price} onChange={e => setSale({ ...sale, price: e.target.value, result: null })} /></div>
              <div className="form-group"><label htmlFor="sale-into">Money received in</label>
                <select id="sale-into" value={sale.party ? 'party' : sale.received_in} onChange={e => setSale({ ...sale, received_in: e.target.value === 'party' ? '' : e.target.value, party: e.target.value === 'party' ? (parties[0]?.id || '') : '', result: null })}>
                  {opts.pay_ledgers.map(l => <option key={l.code} value={l.code}>{l.name}</option>)}
                  {parties.length > 0 && <option value="party">Buyer owes it (on credit)</option>}
                </select></div>
              {sale.party !== '' && (
                <div className="form-group"><label htmlFor="sale-party">Buyer</label>
                  <select id="sale-party" value={sale.party} onChange={e => setSale({ ...sale, party: e.target.value, result: null })}>
                    {parties.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
                  </select></div>
              )}
            </div>
            {sale.result && (
              <p role="status">Depreciation up to the sale: {rupees(sale.result.written_off)} · Book value: {rupees(sale.result.book_value)} ·{' '}
                <strong>{sale.result.result >= 0 ? 'Gain' : 'Loss'} of {rupees(Math.abs(sale.result.result))}</strong></p>
            )}
            <div className="form-actions">
              <button type="submit" className="btn btn-secondary">Work out gain or loss</button>
              {sale.result && <button type="button" className="btn btn-primary" onClick={doSale}>Record the sale</button>}
              <button type="button" className="btn btn-secondary" onClick={() => setSale(null)}>Cancel</button>
            </div>
          </form>
        </Panel>
      )}

      <Panel title="Post a month's depreciation"
             actions={<label className="date-inline">Month <input type="month" value={month} onChange={e => setMonth(e.target.value)} /></label>}>
        {preview.error && <p className="panel-body muted">{preview.error}</p>}
        {!preview.error && !preview.data && <p className="panel-body muted">Loading…</p>}
        {preview.data?.blocked && <p className="panel-body muted">{preview.data.blocked}</p>}
        {preview.data && !preview.data.blocked && (
          <>
            <div className="table-wrapper">
              <table className="data-table cards-on-phone" aria-label="Depreciation for the month">
                <thead><tr><th>Asset</th><th className="r">Days</th><th>Charged to</th><th className="r">Depreciation</th></tr></thead>
                <tbody>
                  {preview.data.rows.map(r => (
                    <tr key={r.asset}>
                      <td className="cell-main"><span className="cell-title">{r.name}</span></td>
                      <td data-label="Days" className="r num">{r.days}</td>
                      <td data-label="Charged to">{r.centre || 'The business'}</td>
                      <td data-label="Depreciation" className="r num">{rupees(r.amount)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="panel-body"><button type="button" className="btn btn-primary" onClick={post}>Post {monthName(month)}</button></div>
          </>
        )}
        {runs.length > 0 && (
          <div className="table-wrapper">
            <table className="data-table cards-on-phone" aria-label="Depreciation posted">
              <thead><tr><th>Month</th><th className="r">Amount</th><th /></tr></thead>
              <tbody>
                {runs.map(r => (
                  <tr key={r.id}>
                    <td className="cell-main">{monthName(r.month)}</td>
                    <td data-label="Amount" className="r num">{rupees(r.amount)}</td>
                    <td className="r">{r.undone ? <span className="muted">Undone</span>
                      : <button type="button" className="btn btn-secondary btn-sm" onClick={() => undo(r)}>Undo</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <Panel title="Add an asset">
        <form className="panel-body" onSubmit={add} aria-label="Add an asset">
          <div className="form-row">
            <div className="form-group"><label htmlFor="fa-name">Name</label>
              <input id="fa-name" required value={form.name} onChange={set('name')} /></div>
            <div className="form-group"><label htmlFor="fa-ledger">Kept under (asset ledger)</label>
              <select id="fa-ledger" required value={form.asset_account} onChange={set('asset_account')}>
                <option value="">Pick…</option>
                {opts.asset_ledgers.map(l => <option key={l.code} value={l.code}>{l.name}</option>)}
              </select></div>
            <div className="form-group"><label htmlFor="fa-cost">Cost (₹)</label>
              <input id="fa-cost" type="number" min="0.01" step="0.01" required value={form.cost} onChange={set('cost')} /></div>
            <div className="form-group"><label htmlFor="fa-from">In use from</label>
              <input id="fa-from" type="date" required value={form.in_use_from} onChange={set('in_use_from')} /></div>
          </div>
          <div className="form-row">
            <div className="form-group"><label htmlFor="fa-method">Method</label>
              <select id="fa-method" value={form.method} onChange={set('method')}>
                <option value="WDV">Reducing balance (WDV)</option><option value="SL">Straight line</option>
              </select></div>
            <div className="form-group"><label htmlFor="fa-rate">Rate (% a year)</label>
              <input id="fa-rate" type="number" min="0" max="100" step="0.01" required value={form.rate} onChange={set('rate')} /></div>
            <div className="form-group"><label htmlFor="fa-residual">Value left at the end (₹)</label>
              <input id="fa-residual" type="number" min="0" step="0.01" value={form.residual} onChange={set('residual')} /></div>
            <div className="form-group"><label htmlFor="fa-centre">Charged to</label>
              <select id="fa-centre" value={form.cost_centre} onChange={set('cost_centre')}>
                <option value="">The business as a whole</option>
                {centres.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select></div>
          </div>
          <div className="form-row">
            <div className="form-group"><label htmlFor="fa-paid">How it was paid for</label>
              <select id="fa-paid" value={form.paid_kind} onChange={set('paid_kind')}>
                <option value="account">Paid from cash or bank</option>
                {parties.length > 0 && <option value="party">Bought on credit from a supplier</option>}
                <option value="opening">Owned before these books began</option>
                <option value="existing">Already entered in the books</option>
              </select></div>
            {form.paid_kind === 'account' && (
              <div className="form-group"><label htmlFor="fa-pay">Paid from</label>
                <select id="fa-pay" required value={form.pay_account} onChange={set('pay_account')}>
                  <option value="">Pick…</option>
                  {opts.pay_ledgers.map(l => <option key={l.code} value={l.code}>{l.name}</option>)}
                </select></div>
            )}
            {form.paid_kind === 'party' && (
              <div className="form-group"><label htmlFor="fa-party">Supplier</label>
                <select id="fa-party" required value={form.pay_party} onChange={set('pay_party')}>
                  <option value="">Pick…</option>
                  {parties.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select></div>
            )}
            {owned && (
              <>
                <div className="form-group"><label htmlFor="fa-open">Already written off (₹)</label>
                  <input id="fa-open" type="number" min="0" step="0.01" value={form.opening_depreciation} onChange={set('opening_depreciation')} /></div>
                <div className="form-group"><label htmlFor="fa-charge">Start charging from</label>
                  <input id="fa-charge" type="date" value={form.charge_from} onChange={set('charge_from')} /></div>
              </>
            )}
          </div>
          {form.paid_kind === 'existing' && <p className="muted small">Nothing is posted. The cost must already be entered on the asset ledger.</p>}
          <div className="form-actions"><button type="submit" className="btn btn-primary">Add asset</button></div>
        </form>
      </Panel>

      <ConfirmModal {...confirm} onCancel={() => setConfirm({ open: false })} />
    </div>
  );
}
