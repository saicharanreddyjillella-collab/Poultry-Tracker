import { useState, useEffect } from 'react';

import { layerAPI, inventoryAPI, getErrorMessage } from '../api/client';
import { Panel } from '../components/ui';
import { fmtDate } from '../utils/format';
import { todayISO } from '../utils/dates';

const BIZ = { business: 'layer' };

export default function LayerFeedMill() {
  const [batches, setBatches] = useState([]);
  const [items, setItems] = useState([]);
  const [show, setShow] = useState(false);
  const [form, setForm] = useState({ date: todayISO(), feed_item: '', output_kg: '', overhead: '' });
  const [inputs, setInputs] = useState([{ item: '', qty_kg: '', cost: '' }]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [stock, setStock] = useState([]);
  const load = () => {
    Promise.all([layerAPI.feedBatches(), inventoryAPI.items(BIZ), layerAPI.feedStock()]).then(([b, it, s]) => {
      setBatches(b.data); setItems(it.data); setStock(s.data.rows); setLoading(false);
    }).catch(() => setLoading(false));
  };
  useEffect(load, []);

  const fmt = (n) => Number(n).toLocaleString('en-IN', { maximumFractionDigits: 2 });
  // Everything is a stock item — pick any item as a material or as output.
  const rawItems = items;
  const feedItems = items;

  const matCost = inputs.reduce((t, i) => t + (Number(i.cost) || 0), 0);
  const totalCost = matCost + (Number(form.overhead) || 0);
  const perKg = Number(form.output_kg) > 0 ? (totalCost / Number(form.output_kg)) : 0;

  const submit = async (e) => {
    e.preventDefault(); setError('');
    if (saving) return;
    const num = (v) => String(v ?? '').replace(/,/g, '').trim();
    // A row with some fields filled but not all would be dropped silently: say which one instead.
    const partial = inputs.findIndex(i => [i.item, i.qty_kg, i.cost].some(Boolean) && ![i.item, i.qty_kg, i.cost].every(Boolean));
    if (partial >= 0) { setError(`Material row ${partial + 1} is incomplete — pick the material and enter its kg and cost, or remove the row.`); return; }
    const validInputs = inputs.filter(i => i.item && i.qty_kg && i.cost);
    if (!validInputs.length) { setError('Add at least one material.'); return; }
    setSaving(true);
    try {
      await layerAPI.createFeedBatch({
        date: form.date, feed_item: form.feed_item, output_kg: num(form.output_kg),
        overhead: num(form.overhead) || 0,
        inputs: validInputs.map(i => ({ item: i.item, qty_kg: num(i.qty_kg), cost: num(i.cost) })),
      });
      setShow(false);
      setForm({ date: todayISO(), feed_item: '', output_kg: '', overhead: '' });
      setInputs([{ item: '', qty_kg: '', cost: '' }]);
      load();
    } catch (err) { setError(getErrorMessage(err)); }
    setSaving(false);
  };

  if (loading) return <p className="muted page">Loading…</p>;

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Feed Mill</h1>
          <p className="farm-meta">Turn raw materials into feed — each batch's cost per kg carries to the flocks it feeds.</p>
        </div>
        <button className="btn btn-primary" onClick={() => setShow(!show)}>+ New Batch</button>
      </div>

      {error && <div className="error-msg" role="alert">{error}</div>}

      {show && (
        <Panel title="Production batch">
        <form onSubmit={submit} className="panel-body" style={{ maxWidth: 680 }}>
          <div className="form-row">
            <div className="form-group"><label>Date *</label><input type="date" value={form.date} max={todayISO()} onChange={e => setForm({ ...form, date: e.target.value })} required /></div>
            <div className="form-group">
              <label>Feed produced *</label>
              <select value={form.feed_item} onChange={e => setForm({ ...form, feed_item: e.target.value })} required>
                <option value="">Select feed item…</option>
                {feedItems.map(i => <option key={i.id} value={i.id}>{i.name}</option>)}
              </select>
            </div>
            <div className="form-group"><label>Output (kg) *</label><input type="text" inputMode="decimal" value={form.output_kg} onChange={e => setForm({ ...form, output_kg: e.target.value })} required /></div>
          </div>

          <label className="bill-flag-title">Materials consumed</label>
          <div className="pending-panel">
            {inputs.map((ln, i) => (
              <div className="form-row" key={i} style={{ alignItems: 'flex-end' }}>
                <div className="form-group" style={{ flex: 2 }}>
                  <label>Material</label>
                  <select value={ln.item} onChange={e => { const c = [...inputs]; c[i] = { ...c[i], item: e.target.value }; setInputs(c); }}>
                    <option value="">Select…</option>
                    {rawItems.map(it => <option key={it.id} value={it.id}>{it.name}</option>)}
                  </select>
                </div>
                <div className="form-group"><label>kg</label><input type="text" inputMode="decimal" value={ln.qty_kg} onChange={e => { const c = [...inputs]; c[i] = { ...c[i], qty_kg: e.target.value }; setInputs(c); }} /></div>
                <div className="form-group"><label>Cost ₹</label><input type="text" inputMode="decimal" value={ln.cost} onChange={e => { const c = [...inputs]; c[i] = { ...c[i], cost: e.target.value }; setInputs(c); }} /></div>
                <div className="form-group" style={{ flex: '0 0 auto' }}>
                  <label>&nbsp;</label>
                  <button type="button" className="btn-action btn-action-cancel" onClick={() => setInputs(inputs.length > 1 ? inputs.filter((_, j) => j !== i) : inputs)}>✕</button>
                </div>
              </div>
            ))}
            <button type="button" className="btn btn-secondary" onClick={() => setInputs([...inputs, { item: '', qty_kg: '', cost: '' }])} style={{ marginTop: '0.4rem' }}>+ Add material</button>
          </div>

          <div className="form-group" style={{ marginTop: '0.75rem' }}>
            <label>Overhead / milling cost (₹)</label>
            <input type="text" inputMode="decimal" value={form.overhead} onChange={e => setForm({ ...form, overhead: e.target.value })} placeholder="optional" />
          </div>

          <p className="farm-meta">
            Materials ₹{fmt(matCost)} + Overhead ₹{fmt(Number(form.overhead) || 0)} = <strong>₹{fmt(totalCost)}</strong>
            {Number(form.output_kg) > 0 && <> → <strong>₹{fmt(perKg)}/kg</strong></>}
          </p>

          <div className="form-actions">
            <button type="button" className="btn btn-secondary" onClick={() => setShow(false)}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>Save Batch</button>
          </div>
        </form>
        </Panel>
      )}

      {stock.length > 0 && (
        <Panel title="Feed in stock">
          <div className="table-wrapper">
            <table className="data-table cards-on-phone">
              <thead><tr><th>Feed</th><th className="r">Produced</th><th className="r">Sent to flocks</th><th className="r">On hand</th></tr></thead>
              <tbody>
                {stock.map(s => (
                  <tr key={s.item_id}>
                    <td className="cell-main"><span className="cell-title">{s.name}</span></td>
                    <td data-label="Produced" className="r num">{fmt(s.produced_kg)} kg</td>
                    <td data-label="Sent to flocks" className="r num">{fmt(s.sent_kg)} kg</td>
                    <td data-label="On hand" className={`r num ${s.on_hand_kg < 0 ? 'tone-danger' : ''}`}><strong>{fmt(s.on_hand_kg)} kg</strong></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}

      <Panel title="Batches">
        {batches.length ? (
          <div className="table-wrapper">
            <table className="data-table cards-on-phone">
              <thead><tr><th>Feed</th><th>Date</th><th className="r">Output</th><th className="r">Materials</th><th className="r">Overhead</th><th className="r">Total</th><th className="r">Cost/kg</th></tr></thead>
              <tbody>
                {batches.map(b => (
                  <tr key={b.id} className={b.is_reversed ? 'row-reversed' : ''}>
                    <td className="cell-main"><span className="cell-title">{b.feed_name}</span>{b.is_reversed && <span className="muted"> · reversed</span>}</td>
                    <td data-label="Date">{fmtDate(b.date)}</td>
                    <td data-label="Output" className="r num">{fmt(b.output_kg)} kg</td>
                    <td data-label="Materials" className="r num">₹{fmt(b.materials_cost)}</td>
                    <td data-label="Overhead" className="r num">₹{fmt(b.overhead_cost)}</td>
                    <td data-label="Total" className="r num">₹{fmt(b.total_cost)}</td>
                    <td data-label="Cost/kg" className="r num"><strong>₹{fmt(b.cost_per_kg)}</strong></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="panel-body muted">No feed batches yet. Add stock items (materials and feed) under Masters first.</p>}
      </Panel>
    </div>
  );
}
