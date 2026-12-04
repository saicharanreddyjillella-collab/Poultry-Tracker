import { Fragment, useEffect, useRef, useState } from 'react';
import { inventoryAPI, getErrorMessage } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { Chip, Panel, StatTile } from '../components/ui';
import { todayISO } from '../utils/dates';
import { fmtDate, fmtNum } from '../utils/format';

const BIZ = 'layer';
const qtyFmt = (n) => fmtNum(n, Number(n) % 1 ? 2 : 0);

/** Stock on hand at average cost (shared core C11): value per item, reorder levels (owner), and a
 *  physical count — each difference moves stock at average cost. */
export default function LayerStock() {
  const { isAdmin } = useAuth();
  const [data, setData] = useState(null);
  const [counts, setCounts] = useState([]);
  const [counting, setCounting] = useState(false);
  const [counted, setCounted] = useState({});           // item id: qty
  const [countDate, setCountDate] = useState(todayISO());
  const [note, setNote] = useState('');
  const [levels, setLevels] = useState({});             // item id: reorder level being edited
  const [openCount, setOpenCount] = useState(null);
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');
  const ticket = useRef(0);

  const load = () => {
    const t = ++ticket.current;
    Promise.all([inventoryAPI.stockValue({ business: BIZ }), inventoryAPI.counts({ business: BIZ })])
      .then(([v, c]) => { if (t === ticket.current) { setData(v.data); setCounts(c.data); } })
      .catch(e => { if (t === ticket.current) setError(getErrorMessage(e)); });
  };
  useEffect(load, []);    

  const saveCount = async (e) => {
    e.preventDefault(); setError(''); setMsg('');
    try {
      const r = await inventoryAPI.postCount({ business: BIZ, date: countDate, note,
        counts: Object.entries(counted).filter(([, v]) => v !== '').map(([item, v]) => ({ item: Number(item), counted: String(v).replace(/,/g, '').trim() })) });
      const dv = Number(r.data.difference_value);
      setMsg(dv ? `Count saved. Difference ₹${fmtNum(Math.abs(dv), 2)} ${dv < 0 ? 'short' : 'over'} at average cost.` : 'Count saved. Everything matched.');
      setCounting(false); setCounted({}); setNote('');
      load();
    } catch (err) { setError(err.response?.data?.error || getErrorMessage(err)); }
  };

  const saveLevel = async (row) => {
    setError(''); setMsg('');
    const v = levels[row.item_id];
    try {
      await inventoryAPI.patchItem(row.item_id, { reorder_level: v === '' ? null : String(v).replace(/,/g, '').trim() });
      setLevels(l => { const n = { ...l }; delete n[row.item_id]; return n; });
      setMsg(`Reorder level saved for ${row.name}.`);
      load();
    } catch (err) {
      const d = err.response?.data;
      setError(d && typeof d === 'object' && !d.detail ? Object.values(d).flat().join(' ') : getErrorMessage(err));
    }
  };

  const rows = data?.rows || [];
  const low = rows.filter(r => r.low);

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Stock</h1>
          <p className="farm-meta">Feed, raw materials and medicine on hand, valued at weighted-average cost. The value goes into the P&amp;L and balance sheet.</p>
        </div>
        {!counting && <button type="button" className="btn btn-primary" onClick={() => { setCounting(true); setMsg(''); }}>Count stock</button>}
      </div>

      {msg && <div className="alert-banner alert-banner-success" role="status">{msg}</div>}
      {error && <p className="error-msg" role="alert">{error}</p>}

      <div className="stats-grid tiles">
        <StatTile label="Stock value" value={`₹${fmtNum(data?.total ?? 0)}`} note="at average cost" />
        <StatTile label="Items" value={rows.length} />
        <StatTile label="Low on stock" value={low.length} tone={low.length ? 'warn' : 'ok'} note={low.map(r => r.name).join(', ') || 'none'} />
      </div>

      <Panel title={counting ? 'Count stock' : 'On hand'}>
        {!data ? <p className="panel-body muted">Loading…</p> : rows.length === 0 ? <p className="panel-body muted">No stock items yet.</p> : (
          <form onSubmit={saveCount} aria-label="Stock">
            {counting && (
              <div className="inline-form">
                <div className="form-group"><label htmlFor="cnt-date">Counted on</label>
                  <input id="cnt-date" type="date" value={countDate} max={todayISO()} onChange={e => setCountDate(e.target.value)} /></div>
                <div className="form-group"><label htmlFor="cnt-note">Note</label>
                  <input id="cnt-note" value={note} placeholder="optional" onChange={e => setNote(e.target.value)} /></div>
                <span className="muted small">Fill in what you counted; leave an item blank to skip it.</span>
              </div>
            )}
            <div className="table-wrapper">
              <table className="data-table cards-on-phone" aria-label="Stock on hand">
                <thead><tr><th>Item</th><th className="r">On hand</th><th className="r">Avg cost</th><th className="r">Value</th>
                  {counting ? <th className="r">Counted</th> : <th className="r">Reorder at</th>}</tr></thead>
                <tbody>
                  {rows.map(r => {
                    const diff = counted[r.item_id] !== undefined && counted[r.item_id] !== '' ? Number(counted[r.item_id]) - Number(r.qty) : null;
                    return (
                      <tr key={r.item_id}>
                        <td className="cell-main"><span className="cell-title">{r.name}</span> {r.low && <Chip tone="warn">Low</Chip>}</td>
                        <td data-label="On hand" className="r num">{qtyFmt(r.qty)} {r.unit}</td>
                        <td data-label="Avg cost" className="r num">₹{fmtNum(r.avg_cost, 2)}/{r.unit}</td>
                        <td data-label="Value" className="r num">₹{fmtNum(r.value)}</td>
                        {counting ? (
                          <td data-label="Counted" className="r">
                            <input aria-label={`Counted ${r.name}`} inputMode="decimal" className="r count-input" placeholder={qtyFmt(r.qty)}
                              value={counted[r.item_id] ?? ''} onChange={e => setCounted({ ...counted, [r.item_id]: e.target.value })} />
                            {diff ? <span className={`small ${diff < 0 ? 'tone-danger' : 'tone-ok'}`}> {diff > 0 ? '+' : ''}{qtyFmt(diff)}</span> : null}
                          </td>
                        ) : (
                          <td data-label="Reorder at" className="r">
                            {isAdmin ? (
                              <span className="reorder-edit">
                                <input aria-label={`Reorder level ${r.name}`} inputMode="decimal" className="r count-input" placeholder="—"
                                  value={levels[r.item_id] ?? (r.reorder_level != null ? String(Number(r.reorder_level)) : '')}
                                  onChange={e => setLevels({ ...levels, [r.item_id]: e.target.value })} />
                                {levels[r.item_id] !== undefined && <button type="button" className="btn btn-secondary btn-sm" onClick={() => saveLevel(r)}>Save</button>}
                              </span>
                            ) : (r.reorder_level != null ? `${qtyFmt(r.reorder_level)} ${r.unit}` : '—')}
                          </td>
                        )}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {counting && (
              <div className="form-actions" style={{ padding: '0 1rem 1rem' }}>
                <button type="button" className="btn btn-secondary" onClick={() => { setCounting(false); setCounted({}); }}>Cancel</button>
                <button type="submit" className="btn btn-primary">Save count</button>
              </div>
            )}
          </form>
        )}
      </Panel>

      {counts.length > 0 && (
        <Panel title="Past counts">
          <div className="table-wrapper">
            <table className="data-table cards-on-phone" aria-label="Past counts">
              <thead><tr><th>Date</th><th>By</th><th className="r">Difference</th></tr></thead>
              <tbody>
                {counts.map(c => (
                  <Fragment key={c.id}>
                    <tr className="row-toggle" aria-expanded={openCount === c.id} onClick={() => setOpenCount(openCount === c.id ? null : c.id)}>
                      <td className="cell-main"><span className="cell-title">{fmtDate(c.date)}</span> <span className="toggle-hint">{openCount === c.id ? '▾' : '▸'} {c.lines.length} items</span>{c.note && <span className="muted small"> · {c.note}</span>}</td>
                      <td data-label="By">{c.by}</td>
                      <td data-label="Difference" className={`r num ${Number(c.difference_value) < 0 ? 'tone-danger' : ''}`}>₹{fmtNum(c.difference_value, 2)}</td>
                    </tr>
                    {openCount === c.id && (
                      <tr><td colSpan={3} className="cell-detail">
                        <table className="data-table"><tbody>
                          {c.lines.map((l, i) => (
                            <tr key={i}><td>{l.item}</td><td className="r num">books {qtyFmt(l.book_qty)} {l.unit}</td><td className="r num">counted {qtyFmt(l.counted_qty)}</td>
                              <td className={`r num ${Number(l.difference) < 0 ? 'tone-danger' : ''}`}>{Number(l.difference) > 0 ? '+' : ''}{qtyFmt(l.difference)} · ₹{fmtNum(l.value, 2)}</td></tr>
                          ))}
                        </tbody></table>
                      </td></tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </div>
  );
}
