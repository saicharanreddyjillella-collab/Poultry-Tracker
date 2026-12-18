import { useState } from 'react';
import { accountingAPI, getErrorMessage } from '../api/client';
import useLoader from '../utils/useLoader';
import ConfirmModal from './ConfirmModal';
import { Panel } from './ui';

const DETAILS = [
  ['name', 'Business name', { required: true, maxLength: 120 }],
  ['legal_name', 'Legal name', { maxLength: 160 }],
  ['address', 'Address', { area: true }],
  ['state', 'State', { maxLength: 60 }],
  ['state_code', 'State code', { maxLength: 2 }],
  ['phone', 'Phone', { maxLength: 20 }],
  ['pan', 'PAN', { maxLength: 10 }],
  ['gstin', 'GSTIN', { maxLength: 15 }],
  ['whatsapp_name', 'Name on WhatsApp messages', { maxLength: 120 }],
  ['invoice_prefix', 'Invoice number starts with', { required: true, maxLength: 16 }],
  ['bill_prefix', 'Supplier bill number starts with', { required: true, maxLength: 18 }],
];
const BOOKS = ['stock_method', 'gst_registered'];

const changes = (form, saved, keys) =>
  Object.fromEntries(keys.filter(k => form[k] !== saved[k]).map(k => [k, form[k]]));

function BusinessForm({ initial, title }) {
  const [saved, setSaved] = useState(initial);
  const [form, setForm] = useState(initial);
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');
  const [warning, setWarning] = useState('');
  const [busy, setBusy] = useState(false);
  const id = (k) => `biz-${initial.code}-${k}`;
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));

  // `keys` are saved on their own, so saving the address never carries a half-made change to the books.
  const save = async (keys, confirm = false) => {
    const body = changes(form, saved, keys);
    setMsg(''); setError(''); setWarning('');
    if (!Object.keys(body).length) { setMsg('Nothing changed.'); return; }
    setBusy(true);
    try {
      const r = await accountingAPI.updateBusiness(saved.code, confirm ? { ...body, confirm: true } : body);
      setSaved(r.data);
      setForm(f => ({ ...f, ...Object.fromEntries(keys.map(k => [k, r.data[k]])) }));
      setMsg('Saved.');
    } catch (err) {
      const d = err.response?.data;
      if (d?.confirm && !confirm) setWarning([].concat(d.confirm).join(' '));
      else {
        const label = (k) => DETAILS.find(x => x[0] === k)?.[1];
        setError(d && typeof d === 'object' && !d.detail
          ? Object.entries(d).map(([k, v]) => `${label(k) ? `${label(k)}: ` : ''}${[].concat(v).join(' ')}`).join(' ')
          : getErrorMessage(err));
      }
    }
    setBusy(false);
  };

  const submit = (keys) => (e) => { e.preventDefault(); if (!busy) save(keys); };

  return (
    <Panel title={title}>
      <form className="inline-form" onSubmit={submit(DETAILS.map(d => d[0]))} aria-label={`${title} form`}>
        {DETAILS.map(([k, label, { area, ...props }]) => (
          <div className="form-group" key={k}>
            <label htmlFor={id(k)}>{label}</label>
            {area
              ? <textarea id={id(k)} rows={2} value={form[k]} onChange={e => set(k, e.target.value)} />
              : <input id={id(k)} value={form[k]} onChange={e => set(k, e.target.value)} {...props} />}
          </div>
        ))}
        <button type="submit" className="btn btn-primary" disabled={busy}>Save details</button>
      </form>
      <p className="form-hint" style={{ margin: '0 1rem' }}>
        Next numbers look like {saved.invoice_prefix}/{saved.financial_year}/0001 (invoices) and {saved.bill_prefix}/{saved.financial_year}/0001 (supplier bills). The count carries on when you change the start.
      </p>
      <form className="inline-form" onSubmit={submit(BOOKS)} aria-label={`${title}: how the books are read`}>
        <div className="form-group">
          <label htmlFor={id('stock_method')}>How stock is treated</label>
          <select id={id('stock_method')} value={form.stock_method} onChange={e => set('stock_method', e.target.value)}>
            <option value="PERIODIC">Purchases are expensed; stock on hand is counted back</option>
            <option value="PERPETUAL">Stock is booked as it moves</option>
          </select>
        </div>
        {form.gst_registered && <p className="muted small">GST applies to documents dated from {saved.gst_registered_from || 'the day you save this'}.</p>}
        <label className="check-inline">
          <input type="checkbox" checked={form.gst_registered} onChange={e => set('gst_registered', e.target.checked)} />
          Registered for GST
        </label>
        <button type="submit" className="btn btn-secondary" disabled={busy}>Change how books are read</button>
      </form>
      {error && <p className="error-msg" role="alert" style={{ margin: '0.75rem 1rem' }}>{error}</p>}
      {msg && <p className="tone-ok" role="status" style={{ margin: '0.75rem 1rem' }}>{msg}</p>}
      <ConfirmModal open={!!warning} title="Change how the books are read?" message={warning} danger
        confirmText="Yes, change it" onConfirm={() => save(BOOKS, true)}
        onCancel={() => { setWarning(''); setForm(f => ({ ...f, ...Object.fromEntries(BOOKS.map(k => [k, saved[k]])) })); }} />
    </Panel>
  );
}

/** Settings → Business details: each business's name, address, numbering and how its books are read. */
export default function BusinessSection({ codes }) {
  const [rows, setRows] = useState([]);
  const [error, setError] = useState('');
  useLoader((isCurrent) => {
    accountingAPI.businesses()
      .then(r => { if (isCurrent()) setRows(r.data); })
      .catch(err => { if (isCurrent()) setError(getErrorMessage(err)); });
  }, []);

  if (error) return <p className="error-msg" role="alert">{error}</p>;
  const mine = rows.filter(r => codes.includes(r.code));
  return mine.map(b => (
    <BusinessForm key={b.code} initial={b} title={codes.length > 1 ? `Business details: ${b.name}` : 'Business details'} />
  ));
}
