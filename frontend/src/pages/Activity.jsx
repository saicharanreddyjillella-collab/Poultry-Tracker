import { Fragment, useMemo, useState } from 'react';
import { auditAPI, getErrorMessage } from '../api/client';
import { Chip, Panel } from '../components/ui';
import { todayISO } from '../utils/dates';
import useLoader from '../utils/useLoader';

const ACTION = { create: ['Added', 'ok'], update: ['Changed', 'info'], delete: ['Deleted', 'danger'],
  restore: ['Restored', 'info'], reverse: ['Reversed', 'warn'] };
const HIDE = new Set(['id', 'created_by', 'updated_by', 'deleted_at', 'deleted_by', 'delete_batch']);
const show = (v) => (v === null || v === undefined || v === '' ? '—' : typeof v === 'boolean' ? (v ? 'yes' : 'no')
  : typeof v === 'object' ? JSON.stringify(v) : String(v));
const time = (ts) => new Date(ts).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
const daysBefore = (iso, n) => { const d = new Date(`${iso}T12:00:00`); d.setDate(d.getDate() - n); return d.toISOString().slice(0, 10); };

/** The owner's view of the shared audit trail for one app: who added, changed, deleted or reversed
 *  what, and when — with before → after for every change. */
export default function Activity({ app, title = 'Activity' }) {
  const [period, setPeriod] = useState('today');
  const [who, setWho] = useState('');
  const [kind, setKind] = useState('');
  const [rows, setRows] = useState(null);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(null);

  useLoader((isCurrent) => {
    const today = todayISO();
    const params = { app, limit: 500, date_to: today,
      date_from: period === 'today' ? today : period === 'week' ? daysBefore(today, 6) : daysBefore(today, 29) };
    setRows(null); setError('');
    auditAPI.list(params).then(r => { if (isCurrent()) setRows(r.data); })
      .catch(e => { if (isCurrent()) { setError(getErrorMessage(e)); setRows([]); } });
  }, [app, period]);

  const people = useMemo(() => [...new Set((rows || []).map(r => r.actor_name))].sort(), [rows]);
  const kinds = useMemo(() => [...new Set((rows || []).map(r => r.label))].sort(), [rows]);
  const shown = (rows || []).filter(r => (!who || r.actor_name === who) && (!kind || r.label === kind));

  const details = (r) => {
    const c = r.changes || {};
    const name = (k) => r.field_labels?.[k] || k.replace(/_/g, ' ');
    if (r.action === 'update' || r.action === 'restore') {
      return Object.entries(c).filter(([k]) => !HIDE.has(k)).map(([k, v]) => (
        <li key={k}><span className="muted">{name(k)}:</span> {show(Array.isArray(v) ? v[0] : v)} → <strong>{show(Array.isArray(v) ? v[1] : '')}</strong></li>));
    }
    return Object.entries(c).filter(([k, v]) => !HIDE.has(k) && v !== null && v !== '' && k !== '_soft').map(([k, v]) => (
      <li key={k}><span className="muted">{name(k)}:</span> {show(v)}</li>));
  };

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>{title}</h1>
          <p className="farm-meta">Who added, changed, deleted or reversed what. Records can't be edited or removed from here.</p>
        </div>
      </div>
      <div className="filter-row">
        <span className="seg" role="group" aria-label="Period">
          {[['today', 'Today'], ['week', 'Last 7 days'], ['month', 'Last 30 days']].map(([k, l]) => (
            <button key={k} type="button" className={`seg-btn ${period === k ? 'on' : ''}`} aria-pressed={period === k} onClick={() => setPeriod(k)}>{l}</button>
          ))}
        </span>
        <span className="head-spacer" />
        <select className="filter-select" aria-label="Person" value={who} onChange={e => setWho(e.target.value)}>
          <option value="">Everyone</option>
          {people.map(p => <option key={p} value={p}>{p}</option>)}
        </select>
        <select className="filter-select" aria-label="Kind" value={kind} onChange={e => setKind(e.target.value)}>
          <option value="">Everything</option>
          {kinds.map(k => <option key={k} value={k}>{k}</option>)}
        </select>
      </div>
      {error && <div className="error-msg" role="alert">{error}</div>}
      <Panel title="Changes" actions={rows && <span className="muted small">{shown.length}</span>}>
        {!rows ? <p className="panel-body muted">Loading…</p> : shown.length === 0 ? <p className="panel-body muted">Nothing recorded in this period.</p> : (
          <div className="table-wrapper">
            <table className="data-table cards-on-phone activity-table">
              <thead><tr><th>When</th><th>Who</th><th>What</th><th>Record</th></tr></thead>
              <tbody>
                {shown.map(r => {
                  const [verb, tone] = ACTION[r.action] || [r.action, undefined];
                  const isOpen = open === r.id;
                  return (
                    <Fragment key={r.id}>
                      <tr className="row-toggle" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : r.id)}>
                        <td className="cell-main nowrap"><span className="cell-title">{time(r.timestamp)}</span></td>
                        <td data-label="Who">{r.actor_name}</td>
                        <td data-label="What"><Chip tone={tone}>{verb}</Chip> {r.label}</td>
                        <td data-label="Record" className="cell-wide">{r.object_repr}
                          <div className="cell-sub toggle-hint">{isOpen ? '▾ hide' : r.action === 'update' ? `▸ ${Object.keys(r.changes || {}).length} change(s)` : '▸ details'}</div></td>
                      </tr>
                      {isOpen && <tr><td colSpan={4} className="cell-detail"><ul className="change-list">{details(r)}</ul></td></tr>}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
