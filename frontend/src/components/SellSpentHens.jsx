import { useState } from 'react';
import { accountingAPI, layerAPI, getErrorMessage } from '../api/client';
import { Panel } from './ui';
import { useAuth } from '../context/AuthContext';
import { todayISO } from '../utils/dates';
import useLoader from '../utils/useLoader';

/**
 * Sell a flock's spent hens to a trader. The sale is a numbered invoice tagged to the flock, and
 * the birds leave its count. A flock split across sheds sells from one shed at a time.
 */
export default function SellSpentHens({ flockId, sheds = [], onCancel, onDone }) {
  const { isAdmin } = useAuth();
  const [traders, setTraders] = useState([]);
  const blank = { party: '', date: todayISO(), shed: '', birds: '', rate_basis: 'PER_KG', weight_kg: '', rate: '', note: '' };
  const [form, setForm] = useState(blank);
  const [overLimit, setOverLimit] = useState(false);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));

  // Layer parties that aren't suppliers (a trader buys; a supplier sells to us).
  useLoader((isCurrent) => {
    accountingAPI.parties({ business: 'layer' })
      .then(r => { if (isCurrent()) setTraders(r.data.filter(p => p.party_type !== 'SUPPLIER')); })
      .catch(() => {});
  }, []);

  const perKg = form.rate_basis === 'PER_KG';
  const amount = (perKg ? Number(form.weight_kg) : Number(form.birds)) * Number(form.rate);
  const split = sheds.length > 1;

  const submit = async (e) => {
    e.preventDefault(); setError(''); setSaving(true);
    try {
      const { data } = await layerAPI.createBirdSale({
        flock: flockId, party: form.party, date: form.date, birds: parseInt(form.birds) || 0,
        rate_basis: form.rate_basis, rate: form.rate, note: form.note,
        ...(form.weight_kg ? { weight_kg: form.weight_kg } : {}),
        ...(split && form.shed ? { shed: Number(form.shed) } : sheds.length === 1 ? { shed: sheds[0].shed } : {}),
        ...(overLimit ? { allow_over_limit: true } : {}),
      });
      onDone(`Sold ${data.birds} spent hens — ${data.invoice_number}.`);
    } catch (err) {
      const d = err.response?.data;
      setError(typeof d?.error === 'string' ? d.error : getErrorMessage(err));
    } finally { setSaving(false); }
  };

  return (
    <Panel title="Sell spent hens">
      <form onSubmit={submit} className="panel-body" aria-label="Sell spent hens">
        {error && <div className="error-msg" role="alert">{error}</div>}
        <div className="form-row">
          <div className="form-group"><label htmlFor="sh-trader">Trader *</label>
            <select id="sh-trader" value={form.party} required onChange={e => set('party', e.target.value)}>
              <option value="">Select trader…</option>
              {traders.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select></div>
          <div className="form-group"><label htmlFor="sh-date">Date *</label>
            <input id="sh-date" type="date" value={form.date} max={todayISO()} required onChange={e => set('date', e.target.value)} /></div>
          {split && (
            <div className="form-group"><label htmlFor="sh-shed">Shed *</label>
              <select id="sh-shed" value={form.shed} required onChange={e => set('shed', e.target.value)}>
                <option value="">Pick…</option>
                {sheds.filter(x => x.live_birds > 0).map(x => <option key={x.shed} value={x.shed}>{x.name} ({x.live_birds.toLocaleString('en-IN')})</option>)}
              </select></div>
          )}
        </div>
        <div className="form-row">
          <div className="form-group"><label htmlFor="sh-birds">Birds *</label>
            <input id="sh-birds" type="text" inputMode="numeric" value={form.birds} required onChange={e => set('birds', e.target.value)} /></div>
          <div className="form-group"><label htmlFor="sh-basis">Sold by</label>
            <select id="sh-basis" value={form.rate_basis} onChange={e => set('rate_basis', e.target.value)}>
              <option value="PER_KG">Per kg</option>
              <option value="PER_BIRD">Per bird</option>
            </select></div>
          <div className="form-group"><label htmlFor="sh-weight">{perKg ? 'Weight (kg) *' : 'Weight (kg)'}</label>
            <input id="sh-weight" type="text" inputMode="decimal" value={form.weight_kg} required={perKg}
                   placeholder={perKg ? '' : 'optional'} onChange={e => set('weight_kg', e.target.value)} /></div>
          <div className="form-group"><label htmlFor="sh-rate">{perKg ? 'Rate (₹ per kg) *' : 'Rate (₹ per bird) *'}</label>
            <input id="sh-rate" type="text" inputMode="decimal" value={form.rate} required onChange={e => set('rate', e.target.value)} /></div>
        </div>
        <div className="form-group"><label htmlFor="sh-note">Note</label>
          <input id="sh-note" type="text" value={form.note} maxLength={200} onChange={e => set('note', e.target.value)} /></div>
        {Number.isFinite(amount) && amount > 0 && (
          <p className="farm-meta" aria-label="Amount">Amount: <strong>₹{amount.toLocaleString('en-IN', { maximumFractionDigits: 2 })}</strong></p>
        )}
        {isAdmin && /credit limit/.test(error) && (
          <label className="toggle-label"><input type="checkbox" checked={overLimit} onChange={e => setOverLimit(e.target.checked)} /> Allow this sale over the credit limit</label>
        )}
        <div className="form-actions">
          <button type="button" className="btn btn-secondary" onClick={onCancel}>Cancel</button>
          <button type="submit" className="btn btn-primary" disabled={saving}>Save sale</button>
        </div>
      </form>
    </Panel>
  );
}
