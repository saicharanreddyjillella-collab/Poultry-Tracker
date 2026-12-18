import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { accountingAPI, invoicingAPI, getErrorMessage } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { Chip, Panel } from '../components/ui';
import { todayISO } from '../utils/dates';
import { fmtDate, fmtNum } from '../utils/format';

const BIZ = 'layer';
const KINDS = [['SALE', 'Sales invoices'], ['BILL', 'Supplier bills'], ['CRN', 'Credit notes'], ['DBN', 'Debit notes']];
const STATUS = { unpaid: ['danger', 'Unpaid'], part: ['warn', 'Part paid'], paid: ['ok', 'Paid'], cancelled: [undefined, 'Cancelled'], note: [undefined, 'Note'] };
// What a free-form invoice can be for: egg sales and purchases have their own forms.
const SALE_HEADS = [['CULLSALES', 'Cull / spent hens'], ['MANURESALES', 'Manure'], ['EGGSALES', 'Eggs (other)']];
const BILL_HEADS = [['MEDPUR', 'Medicine'], ['VACCINEPUR', 'Vaccine'], ['PREMIXPUR', 'Premix'], ['RAWPUR', 'Raw material'],
  ['TRANSPORT', 'Transport'], ['ELECTRICITY', 'Electricity'], ['MISC', 'Other']];
const blankLine = (kind) => ({ description: '', qty: '', unit_label: '', rate: '', discount: '', gst: '0', account: kind === 'SALE' ? 'CULLSALES' : 'MEDPUR' });
const raw = (v) => String(v ?? '').replace(/,/g, '').trim();      // "1,500" → "1500"
const lineAmount = (l) => Math.max((Number(raw(l.qty)) || 0) * (Number(raw(l.rate)) || 0) - (Number(raw(l.discount)) || 0), 0);

/** Sales invoices and supplier bills (shared core C8): the list with paid status, and a form for
 *  sales and bills that have no form of their own (spent hens, manure, transport…). */
export default function LayerInvoices() {
  const { isAdmin } = useAuth();
  const navigate = useNavigate();
  const [kind, setKind] = useState('SALE');
  const [status, setStatus] = useState('');
  const [got, setGot] = useState({ key: '', rows: null });
  const [parties, setParties] = useState([]);
  const [centres, setCentres] = useState([]);
  const [biz, setBiz] = useState(null);
  const [show, setShow] = useState(false);
  const [form, setForm] = useState({ party: '', date: todayISO(), ref_no: '', note: '', cost_centre: '', lines: [blankLine('SALE')] });
  const [overLimit, setOverLimit] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const ticket = useRef(0);
  const key = `${kind}-${status}`;

  const load = () => {
    const t = ++ticket.current;
    const k = key;
    invoicingAPI.list({ business: BIZ, kind, ...(status ? { status } : {}) })
      .then(r => { if (t === ticket.current) setGot({ key: k, rows: r.data }); })
      .catch(e => { if (t === ticket.current) { setError(getErrorMessage(e)); setGot({ key: k, rows: [] }); } });
  };
  useEffect(load, [key]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    accountingAPI.parties({ business: BIZ }).then(r => setParties(r.data)).catch(() => {});
    accountingAPI.businesses({ business: BIZ }).then(r => setBiz(r.data[0] || null)).catch(() => {});
    accountingAPI.costCentres({ business: BIZ }).then(r => setCentres(r.data.filter(c => c.active))).catch(() => {});
  }, []);
  const rows = got.key === key ? got.rows : null;
  // Purchase tax is always worth recording (it goes into cost); sales only carry tax once the business is registered.
  const showGst = kind === 'BILL' || !!biz?.gst_registered;

  const startForm = () => {
    setShow(true); setError(''); setOverLimit(false); setSaving(false);
    setForm({ party: '', date: todayISO(), ref_no: '', note: '', cost_centre: '', lines: [blankLine(kind)] });
  };
  const setLine = (i, k, v) => setForm(f => ({ ...f, lines: f.lines.map((l, j) => (j === i ? { ...l, [k]: v } : l)) }));
  const total = form.lines.reduce((t, l) => t + lineAmount(l), 0);
  const who = parties.filter(p => (kind === 'SALE' ? p.party_type !== 'SUPPLIER' : p.party_type !== 'CUSTOMER'));

  const submit = async (e) => {
    e.preventDefault(); setError('');
    if (saving) return;
    setSaving(true);
    try {
      const r = await invoicingAPI.create({
        kind, business: BIZ, party: form.party, date: form.date, ref_no: form.ref_no, note: form.note,
        cost_centre: form.cost_centre || null,
        lines: form.lines.filter(l => l.description || l.qty).map(({ gst, ...l }) => ({ ...l, ...(gst === 'exempt' ? { exempt: true } : { gst_rate: gst }), qty: raw(l.qty), rate: raw(l.rate), discount: raw(l.discount) || 0 })),
        ...(overLimit ? { allow_over_limit: true } : {}),
      });
      navigate(`/layer/invoices/${r.data.id}`);
    } catch (err) { setError(err.response?.data?.error || getErrorMessage(err)); setSaving(false); }
  };

  const heads = kind === 'SALE' ? SALE_HEADS : BILL_HEADS;

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Invoices &amp; bills</h1>
          <p className="farm-meta">Every egg sale makes a numbered invoice, every purchase a bill. Other sales and bills (spent hens, manure, transport) are made here.</p>
        </div>
        {!show && (kind === 'SALE' || kind === 'BILL') && <button type="button" className="btn btn-primary" onClick={startForm}>{kind === 'SALE' ? '+ Other sale' : '+ Other bill'}</button>}
      </div>

      <div className="filter-row">
        <span className="seg" role="group" aria-label="Kind">
          {KINDS.map(([k, label]) => (
            <button key={k} type="button" className={`seg-btn ${kind === k ? 'on' : ''}`} aria-pressed={kind === k}
              onClick={() => { setKind(k); setShow(false); }}>{label}</button>
          ))}
        </span>
        <select className="filter-select" aria-label="Status" value={status} onChange={e => setStatus(e.target.value)}>
          <option value="">All</option><option value="unpaid">Unpaid</option><option value="part">Part paid</option><option value="paid">Paid</option>
        </select>
      </div>

      {error && <p className="error-msg" role="alert">{error}</p>}

      {show && (
        <Panel title={kind === 'SALE' ? 'Other sale' : 'Other bill'}>
          <form className="panel-body" onSubmit={submit} aria-label="New invoice">
            <div className="form-row">
              <div className="form-group"><label htmlFor="inv-party">{kind === 'SALE' ? 'Customer' : 'Supplier'} *</label>
                <select id="inv-party" value={form.party} required onChange={e => setForm({ ...form, party: e.target.value })}>
                  <option value="">Select…</option>
                  {who.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select></div>
              <div className="form-group"><label htmlFor="inv-date">Date *</label>
                <input id="inv-date" type="date" value={form.date} max={todayISO()} required onChange={e => setForm({ ...form, date: e.target.value })} /></div>
              <div className="form-group"><label htmlFor="inv-cc">Flock / cost centre</label>
                <select id="inv-cc" value={form.cost_centre} onChange={e => setForm({ ...form, cost_centre: e.target.value })}>
                  <option value="">None (shared)</option>
                  {centres.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select></div>
              {kind === 'BILL' && <div className="form-group"><label htmlFor="inv-ref">Supplier's bill no.</label>
                <input id="inv-ref" value={form.ref_no} onChange={e => setForm({ ...form, ref_no: e.target.value })} /></div>}
            </div>
            <div className="table-wrapper">
              <table className="data-table inv-lines" aria-label="Lines">
                <thead><tr><th>For</th><th>Description</th><th className="r">Qty</th><th>Unit</th><th className="r">Rate</th><th className="r">Discount</th>{showGst && <th>GST</th>}<th className="r">Amount</th><th></th></tr></thead>
                <tbody>
                  {form.lines.map((l, i) => (
                    <tr key={i}>
                      <td><select aria-label={`Line ${i + 1} for`} value={l.account} onChange={e => setLine(i, 'account', e.target.value)}>
                        {heads.map(([c, n]) => <option key={c} value={c}>{n}</option>)}</select></td>
                      <td><input aria-label={`Line ${i + 1} description`} value={l.description} required onChange={e => setLine(i, 'description', e.target.value)} /></td>
                      <td><input aria-label={`Line ${i + 1} qty`} inputMode="decimal" className="r" value={l.qty} required onChange={e => setLine(i, 'qty', e.target.value)} /></td>
                      <td><input aria-label={`Line ${i + 1} unit`} placeholder="birds, kg…" value={l.unit_label} onChange={e => setLine(i, 'unit_label', e.target.value)} /></td>
                      <td><input aria-label={`Line ${i + 1} rate`} inputMode="decimal" className="r" value={l.rate} required onChange={e => setLine(i, 'rate', e.target.value)} /></td>
                      <td><input aria-label={`Line ${i + 1} discount`} inputMode="decimal" className="r" placeholder="0" value={l.discount} onChange={e => setLine(i, 'discount', e.target.value)} /></td>
                      {showGst && <td><select aria-label={`Line ${i + 1} GST`} value={l.gst} onChange={e => setLine(i, 'gst', e.target.value)}>
                        {['0', '5', '12', '18', '28'].map(r => <option key={r} value={r}>{r}%</option>)}<option value="exempt">Exempt</option></select></td>}
                      <td className="r num">₹{fmtNum(lineAmount(l), 2)}</td>
                      <td>{form.lines.length > 1 && <button type="button" className="btn btn-secondary btn-sm" aria-label={`Remove line ${i + 1}`}
                        onClick={() => setForm(f => ({ ...f, lines: f.lines.filter((_, j) => j !== i) }))}>×</button>}</td>
                    </tr>
                  ))}
                </tbody>
                <tfoot><tr className="row-total"><td colSpan={6}>Total</td><td className="r num">₹{fmtNum(total, 2)}</td><td /></tr></tfoot>
              </table>
            </div>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => setForm(f => ({ ...f, lines: [...f.lines, blankLine(kind)] }))}>+ Line</button>
            <div className="form-group" style={{ marginTop: '0.75rem' }}><label htmlFor="inv-note">Note</label>
              <input id="inv-note" value={form.note} onChange={e => setForm({ ...form, note: e.target.value })} /></div>
            {isAdmin && /credit limit/.test(error) && (
              <label className="toggle-label"><input type="checkbox" checked={overLimit} onChange={e => setOverLimit(e.target.checked)} /> Allow this sale over the credit limit</label>
            )}
            <div className="form-actions">
              <button type="button" className="btn btn-secondary" onClick={() => setShow(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary" disabled={saving}>{kind === 'SALE' ? 'Make invoice' : 'Save bill'}</button>
            </div>
          </form>
        </Panel>
      )}

      <Panel title={KINDS.find(([k]) => k === kind)[1]}>
        {!rows ? <p className="panel-body muted">Loading…</p> : rows.length === 0 ? <p className="panel-body muted">None yet.</p> : (
          <div className="table-wrapper">
            <table className="data-table cards-on-phone" aria-label="Invoices">
              <thead><tr><th>Number</th><th>Date</th><th>{kind === 'SALE' || kind === 'CRN' ? 'Customer' : 'Supplier'}</th><th className="r">Total</th><th className="r">{kind === 'CRN' || kind === 'DBN' ? 'Against' : 'Due'}</th><th>Status</th></tr></thead>
              <tbody>
                {rows.map(r => (
                  <tr key={r.id}>
                    <td className="cell-main"><Link className="cell-title" to={`/layer/invoices/${r.id}`}>{r.number}</Link>{r.ref_no && <span className="muted small"> · {r.ref_no}</span>}</td>
                    <td data-label="Date">{fmtDate(r.date)}</td>
                    <td data-label={kind === 'SALE' || kind === 'CRN' ? 'Customer' : 'Supplier'}>{r.party_name}</td>
                    <td data-label="Total" className="r num">₹{fmtNum(r.total)}</td>
                    <td data-label={r.against ? 'Against' : 'Due'} className="r num">{r.against_number || (Number(r.due) ? `₹${fmtNum(r.due)}` : '—')}</td>
                    <td className="cell-action"><Chip tone={STATUS[r.status][0]}>{STATUS[r.status][1]}</Chip></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
