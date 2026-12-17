import { useState } from 'react';
import { Link } from 'react-router-dom';

import { layerAPI, getErrorMessage } from '../api/client';
import ConfirmModal from '../components/ConfirmModal';
import { Panel } from '../components/ui';
import { todayISO } from '../utils/dates';
import useLoader from '../utils/useLoader';
import useLayerRules from '../utils/useLayerRules';

const METHODS = [['BIRD_DAYS', 'Bird-days (birds kept each day)'], ['EGGS', 'Eggs laid'], ['FEED_KG', 'Feed eaten (kg)']];
const BASE_HEAD = { BIRD_DAYS: 'Bird-days', EGGS: 'Eggs laid', FEED_KG: 'Feed kg' };
const rupees = (n) => `₹${Number(n).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const monthName = (ym) => new Date(`${ym.slice(0, 7)}-01T00:00:00`).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' });
const lastMonth = () => {
  const [y, m] = todayISO().split('-').map(Number);
  return m === 1 ? `${y - 1}-12` : `${y}-${String(m - 1).padStart(2, '0')}`;
};
const errText = (err) => {
  const d = err.response?.data;
  if (d?.error) return d.error;
  return d && typeof d === 'object' && !d.detail ? Object.values(d).flat().join(' ') : getErrorMessage(err);
};

/** Owner: share the farm's running costs (electricity, rent…) across the flocks at month end. */
export default function LayerOverheads() {
  const rules = useLayerRules();
  const [list, setList] = useState([]);
  const [heads, setHeads] = useState([]);
  const [runs, setRuns] = useState([]);
  const [month, setMonth] = useState(lastMonth());
  const [preview, setPreview] = useState({ data: null, error: '' });
  const [form, setForm] = useState({ account_code: '', method: 'BIRD_DAYS' });
  const [version, setVersion] = useState(0);
  const [error, setError] = useState('');
  const [msg, setMsg] = useState('');
  const [confirm, setConfirm] = useState({ open: false });

  useLoader((isCurrent) => {
    Promise.all([layerAPI.overheadRules(), layerAPI.overheadHeads(), layerAPI.overheadRuns()])
      .then(([r, h, done]) => { if (isCurrent()) { setList(r.data); setHeads(h.data); setRuns(done.data); } })
      .catch(err => { if (isCurrent()) setError(errText(err)); });
  }, [version]);
  useLoader((isCurrent) => {
    if (!month) return;
    setPreview({ data: null, error: '' });
    layerAPI.overheadPreview(month)
      .then(r => { if (isCurrent()) setPreview({ data: r.data, error: '' }); })
      .catch(err => { if (isCurrent()) setPreview({ data: null, error: errText(err) }); });
  }, [month, version]);

  const act = async (call, done) => {
    setError(''); setMsg(''); setConfirm({ open: false });
    try {
      const r = await call();
      setVersion(v => v + 1);
      setMsg(typeof done === 'function' ? done(r) : done);
    } catch (err) { setError(errText(err)); }
  };

  const addRule = (e) => {
    e.preventDefault();
    act(() => layerAPI.createOverheadRule(form), 'Rule saved.');
    setForm({ account_code: '', method: 'BIRD_DAYS' });
  };
  const share = () => setConfirm({
    open: true, title: `Share ${monthName(month)}`,
    message: `${rupees(preview.data.total)} will move onto the flocks as shown, dated the last day of ${monthName(month)}. Profit for the farm does not change. You can undo it.`,
    confirmText: 'Share',
    onConfirm: () => act(() => layerAPI.runOverheads(month), r => (r.data.runs.length ? `Shared for ${monthName(month)}.` : 'Nothing was waiting to be shared.')),
  });
  const undo = (run) => setConfirm({
    open: true, danger: true, title: 'Undo this share',
    message: `${run.name} for ${monthName(run.month)} (${rupees(run.amount)}) will come off the flocks and wait to be shared again.`,
    confirmText: 'Undo',
    onConfirm: () => act(() => layerAPI.reverse('overhead-run', run.id), 'Undone.'),
  });

  if (rules === null) return <p className="muted page">Loading…</p>;
  const free = heads.filter(h => !list.some(r => r.account_code === h.code));

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Share overheads</h1>
          <p className="farm-meta">Split the farm's running costs across the flocks at month end. The farm's profit stays the same; each flock's profit gets its share.</p>
        </div>
      </div>
      {!rules.layer_overhead_rules && (
        <div className="alert-banner" role="note">This is switched off. Turn on “Share overheads at month end” in <Link to="/layer/settings">Settings</Link> first.</div>
      )}
      {error && <div className="error-msg" role="alert">{error}</div>}
      {msg && <div className="alert-banner alert-banner-success" role="status">{msg}</div>}

      <Panel title="How each cost is shared">
        <div className="table-wrapper">
          <table className="data-table cards-on-phone" aria-label="Sharing rules">
            <thead><tr><th>Cost</th><th>Shared by</th><th /></tr></thead>
            <tbody>
              {list.map(r => (
                <tr key={r.id}>
                  <td className="cell-main"><span className="cell-title">{r.account_name}</span></td>
                  <td data-label="Shared by">
                    <select aria-label={`How ${r.account_name} is shared`} value={r.method}
                            onChange={e => act(() => layerAPI.updateOverheadRule(r.id, { method: e.target.value }), 'Rule saved.')}>
                      {METHODS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
                    </select>
                  </td>
                  <td className="r"><button type="button" className="btn btn-secondary btn-sm"
                        onClick={() => act(() => layerAPI.deleteOverheadRule(r.id), 'Rule removed. New expenses of this kind are split when they are entered.')}>Remove</button></td>
                </tr>
              ))}
              {!list.length && <tr><td colSpan={3} className="muted">No rules yet. Costs without a rule are split by live birds on the day they are entered.</td></tr>}
            </tbody>
          </table>
        </div>
        {free.length > 0 && (
          <form className="panel-body" onSubmit={addRule} aria-label="Add a sharing rule">
            <div className="form-row">
              <div className="form-group"><label htmlFor="oh-head">Cost</label>
                <select id="oh-head" required value={form.account_code} onChange={e => setForm({ ...form, account_code: e.target.value })}>
                  <option value="">Pick…</option>
                  {free.map(h => <option key={h.code} value={h.code}>{h.name}</option>)}
                </select></div>
              <div className="form-group"><label htmlFor="oh-method">Shared by</label>
                <select id="oh-method" value={form.method} onChange={e => setForm({ ...form, method: e.target.value })}>
                  {METHODS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
                </select></div>
            </div>
            <div className="form-actions"><button type="submit" className="btn btn-primary">Add rule</button></div>
          </form>
        )}
      </Panel>

      <Panel title="Share a month"
             actions={<label className="date-inline">Month <input type="month" value={month} onChange={e => setMonth(e.target.value)} /></label>}>
        {preview.error && <p className="panel-body muted">{preview.error}</p>}
        {!preview.error && !preview.data && <p className="panel-body muted">Loading…</p>}
        {preview.data && (
          <>
            {!preview.data.heads.length && <p className="panel-body muted">Add a rule above first.</p>}
            {preview.data.heads.map(h => (
              <section key={h.code} className="panel-body" aria-label={`${h.name} to share`}>
                <p><strong>{h.name}</strong> · {Number(h.waiting) > 0 ? `${rupees(h.waiting)} waiting` : Number(h.waiting) < 0 ? 'needs a look' : 'nothing waiting'}
                  {!h.can_share && Number(h.waiting) !== 0 && <span className="muted small" style={{ display: 'block' }}>{h.reason}</span>}</p>
                {h.can_share && (
                  <div className="table-wrapper">
                    <table className="data-table cards-on-phone" aria-label={`${h.name} shares`}>
                      <thead><tr><th>Flock</th><th className="r">{BASE_HEAD[h.method]}</th><th className="r">Share</th></tr></thead>
                      <tbody>
                        {h.rows.map(row => (
                          <tr key={row.flock}>
                            <td className="cell-main"><span className="cell-title">{row.name}</span></td>
                            <td data-label={BASE_HEAD[h.method]} className="r num">{Number(row.base).toLocaleString('en-IN')}</td>
                            <td data-label="Share" className="r num">{rupees(row.amount)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            ))}
            {Number(preview.data.total) > 0 && (
              <div className="panel-body"><button type="button" className="btn btn-primary" onClick={share}>Share {monthName(month)}</button></div>
            )}
          </>
        )}
      </Panel>

      <Panel title="Shared so far">
        {runs.length ? (
          <div className="table-wrapper">
            <table className="data-table cards-on-phone" aria-label="Shared so far">
              <thead><tr><th>Month</th><th>Cost</th><th>Split</th><th className="r">Amount</th><th /></tr></thead>
              <tbody>
                {runs.map(r => (
                  <tr key={r.id}>
                    <td className="cell-main">{monthName(r.month)}</td>
                    <td data-label="Cost">{r.name}</td>
                    <td data-label="Split">{r.detail.map(d => `${d.name} ${rupees(d.amount)}`).join(' · ')}</td>
                    <td data-label="Amount" className="r num">{rupees(r.amount)}</td>
                    <td className="r">{r.undone ? <span className="muted">Undone</span>
                      : <button type="button" className="btn btn-secondary btn-sm" onClick={() => undo(r)}>Undo</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="panel-body muted">Nothing has been shared yet.</p>}
      </Panel>

      <ConfirmModal {...confirm} onCancel={() => setConfirm({ open: false })} />
    </div>
  );
}
