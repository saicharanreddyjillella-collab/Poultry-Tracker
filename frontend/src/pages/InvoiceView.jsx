import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { invoicingAPI, getErrorMessage } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { Chip } from '../components/ui';
import ConfirmModal from '../components/ConfirmModal';
import { fmtDate, fmtNum } from '../utils/format';
import { todayISO } from '../utils/dates';

const STATUS = { unpaid: ['danger', 'Unpaid'], part: ['warn', 'Part paid'], paid: ['ok', 'Paid'], cancelled: [undefined, 'Cancelled'], note: [undefined, 'Note'] };
const NOUN = { SALE: 'invoice', BILL: 'bill', CRN: 'credit note', DBN: 'debit note' };
const money = (n) => `₹${fmtNum(n, 2)}`;

/** One invoice or bill, laid out for A4: print it, send it on WhatsApp, or (owner) cancel it. */
export default function InvoiceView({ back = '/layer/invoices' }) {
  const { id } = useParams();
  const navigate = useNavigate();
  const { isAdmin } = useAuth();
  const [inv, setInv] = useState(null);
  const [sent, setSent] = useState(null);
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState('');
  const [noting, setNoting] = useState(null);       // the credit/debit note being made: {date, note, lines: {lineId: {qty, stock}}}

  useEffect(() => { invoicingAPI.get(id).then(r => setInv(r.data)).catch(e => setError(getErrorMessage(e))); }, [id]);

  const send = async () => {
    setError('');
    try { setSent((await invoicingAPI.send(id)).data); } catch (e) { setError(getErrorMessage(e)); }
  };
  const cancel = async () => {
    setConfirm(false); setError('');
    try { setInv((await invoicingAPI.cancel(id)).data); } catch (e) { setError(e.response?.data?.error || getErrorMessage(e)); }
  };

  const makeNote = async (e) => {
    e.preventDefault(); setError('');
    const lines = Object.entries(noting.lines).filter(([, v]) => Number(v.qty) > 0)
      .map(([id, v]) => ({ against_line: Number(id), qty: v.qty, stock: !v.moneyOnly }));
    if (!lines.length) { setError('Enter how much of at least one line is taken back.'); return; }
    try {
      const r = await invoicingAPI.note({ business: inv.business, kind: inv.kind === 'SALE' ? 'CRN' : 'DBN', against: inv.id, date: noting.date, note: noting.note, lines });
      navigate(`${back}/${r.data.id}`);
    } catch (err) { setError(err.response?.data?.error || getErrorMessage(err)); }
  };

  if (!inv) return <div className="page">{error ? <p className="error-msg" role="alert">{error}</p> : <p className="muted">Loading…</p>}</div>;
  const from = inv.business_info;
  const sale = inv.kind === 'SALE' || inv.kind === 'CRN';
  const taxed = Number(inv.tax_total) > 0;
  const sumTax = (h) => inv.lines.reduce((t, l) => t + Number(l[h] || 0), 0);
  const canNote = (inv.kind === 'SALE' || inv.kind === 'BILL') && !inv.cancelled;
  const waLink = (s) => `https://wa.me/91${(s.phone || '').replace(/\D/g, '').slice(-10)}?text=${encodeURIComponent(s.text)}`;

  return (
    <div className="page bill-page">
      <div className="bill-no-print">
        <div className="page-header">
          <button type="button" className="back-link" onClick={() => navigate(back)}>&larr; Invoices</button>
          <span className="head-spacer" />
          <button type="button" className="btn btn-secondary" onClick={() => window.print()}>Print</button>
          {sale && !inv.cancelled && <button type="button" className="btn btn-secondary" onClick={send}>Send on WhatsApp</button>}
          {canNote && !noting && <button type="button" className="btn btn-secondary" onClick={() => setNoting({ date: todayISO(), note: '', lines: {} })}>{inv.kind === 'SALE' ? 'Credit note' : 'Debit note'}</button>}
          {isAdmin && !inv.cancelled && <button type="button" className="btn btn-secondary btn-danger-text" onClick={() => setConfirm(true)}>Cancel {NOUN[inv.kind]}</button>}
        </div>
        {noting && (
          <form className="panel panel-body" aria-label={inv.kind === 'SALE' ? 'Credit note' : 'Debit note'} onSubmit={makeNote}>
            <h3>{inv.kind === 'SALE' ? 'Credit note' : 'Debit note'} against {inv.number}</h3>
            <p className="muted small">{inv.kind === 'SALE' ? 'What the customer sends back, or an allowance on the price.' : 'What goes back to the supplier, or a claim on the bill.'} Enter how much of each line is taken back.</p>
            <table className="data-table" aria-label="Lines to take back">
              <thead><tr><th>Line</th><th className="r">Billed</th><th className="r">Take back</th><th>Money only</th></tr></thead>
              <tbody>
                {inv.lines.map(l => (
                  <tr key={l.id}>
                    <td>{l.description}</td>
                    <td className="r num">{fmtNum(l.qty, Number(l.qty) % 1 ? 2 : 0)} {l.unit_label}</td>
                    <td><input aria-label={`Take back from ${l.description}`} inputMode="decimal" className="r" value={noting.lines[l.id]?.qty || ''}
                      onChange={e => setNoting(n => ({ ...n, lines: { ...n.lines, [l.id]: { ...n.lines[l.id], qty: e.target.value } } }))} /></td>
                    <td>{l.item ? <input type="checkbox" aria-label={`Money only for ${l.description}`} checked={!!noting.lines[l.id]?.moneyOnly}
                      onChange={e => setNoting(n => ({ ...n, lines: { ...n.lines, [l.id]: { ...n.lines[l.id], moneyOnly: e.target.checked } } }))} /> : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="form-row">
              <div className="form-group"><label htmlFor="note-date">Date</label>
                <input id="note-date" type="date" required min={inv.date} max={todayISO()} value={noting.date} onChange={e => setNoting({ ...noting, date: e.target.value })} /></div>
              <div className="form-group"><label htmlFor="note-why">Reason</label>
                <input id="note-why" value={noting.note} onChange={e => setNoting({ ...noting, note: e.target.value })} /></div>
            </div>
            <div className="form-actions">
              <button type="button" className="btn btn-secondary" onClick={() => setNoting(null)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Make {inv.kind === 'SALE' ? 'credit note' : 'debit note'}</button>
            </div>
          </form>
        )}
        {error && <p className="error-msg" role="alert">{error}</p>}
        {sent && (
          <div className="wa-preview" role="status" aria-label="Message">
            <p className="muted small">{sent.status === 'sent' ? 'Sent on WhatsApp.' : sent.status === 'no_phone' ? 'No phone number for this party.' : 'WhatsApp isn\'t connected yet — open it in WhatsApp to send.'}</p>
            <pre>{sent.text}</pre>
            {sent.status !== 'sent' && sent.phone && <a className="btn btn-primary btn-sm" href={waLink(sent)} target="_blank" rel="noreferrer">Open in WhatsApp</a>}
          </div>
        )}
      </div>

      <article className="bill-a4 invoice" aria-label={`${NOUN[inv.kind][0].toUpperCase()}${NOUN[inv.kind].slice(1)} ${inv.number}`}>
        <div className="bill-top">
          <div className="bill-company">
            <h2>{from.name}</h2>
            {from.legal_name && <p>{from.legal_name}</p>}
            {from.address && <p className="pre-line">{from.address}{from.state ? `, ${from.state}` : ''}</p>}
            {(from.phone || from.gstin) && <p>{[from.phone && `Phone ${from.phone}`, from.gstin && `GSTIN ${from.gstin}`].filter(Boolean).join(' · ')}</p>}
            <p>{{ SALE: inv.supply === 'TAX_INVOICE' ? 'Tax invoice' : 'Bill of Supply', BILL: 'Supplier bill (purchase)', CRN: 'Credit note', DBN: 'Debit note' }[inv.kind]}</p>
          </div>
          <div className="bill-top-right">
            <strong>{inv.number}</strong>
            <span className="bill-date">{fmtDate(inv.date)}</span>
            {inv.cancelled ? <Chip>Cancelled</Chip> : <Chip tone={STATUS[inv.status][0]}>{STATUS[inv.status][1]}</Chip>}
          </div>
        </div>
        <div className="bill-info-row">
          <span><strong>{sale ? 'Customer' : 'Supplier'}:</strong> {inv.party_name}</span>
          {inv.party_phone && <span>{inv.party_phone}</span>}
          {inv.party_address && <span>{inv.party_address}</span>}
          {inv.party_gst && <span>GSTIN {inv.party_gst}</span>}
          {taxed && inv.place_of_supply && <span>Place of supply: state {inv.place_of_supply}</span>}
          {inv.ref_no && <span>Their bill no. {inv.ref_no}</span>}
          {inv.against_number && <span><strong>Against</strong> {inv.against_number}</span>}
          {inv.due_date && <span><strong>Due by</strong> {fmtDate(inv.due_date)}</span>}
        </div>
        <table className="data-table inv-print" aria-label="Lines">
          <thead><tr><th>#</th><th>Description</th><th className="r">Qty</th><th className="r">Rate</th><th className="r">Discount</th><th className="r">Amount</th>{taxed && <><th>HSN</th><th className="r">GST</th></>}</tr></thead>
          <tbody>
            {inv.lines.map((l, i) => (
              <tr key={l.id}>
                <td>{i + 1}</td><td>{l.description}</td>
                <td className="r num">{fmtNum(l.qty, Number(l.qty) % 1 ? 2 : 0)} {l.unit_label}</td>
                <td className="r num">{money(l.rate)}</td>
                <td className="r num">{Number(l.discount) ? money(l.discount) : '—'}</td>
                <td className="r num">{money(l.amount)}</td>
                {taxed && <><td>{l.hsn || '—'}</td><td className="r num">{l.exempt ? 'Exempt' : `${Number(l.gst_rate)}%`}</td></>}
              </tr>
            ))}
          </tbody>
        </table>
        <div className="bill-final-compact">
          {Number(inv.discount) > 0 && <>
            <div className="bill-final-line"><span>Subtotal</span><span>{money(inv.subtotal)}</span></div>
            <div className="bill-final-line bill-final-deduct"><span>Discount</span><span>− {money(inv.discount)}</span></div>
          </>}
          {Number(inv.tax_total) > 0 && <>
            <div className="bill-final-line"><span>Taxable value</span><span>{money(inv.subtotal - inv.discount)}</span></div>
            {inv.intra_state
              ? <><div className="bill-final-line"><span>CGST</span><span>{money(sumTax('cgst'))}</span></div><div className="bill-final-line"><span>SGST</span><span>{money(sumTax('sgst'))}</span></div></>
              : <div className="bill-final-line"><span>IGST</span><span>{money(sumTax('igst'))}</span></div>}
          </>}
          {Number(inv.round_off) !== 0 && <div className="bill-final-line"><span>Round off</span><span>{money(inv.round_off)}</span></div>}
          <div className="bill-final-line bill-final-net"><span>Total</span><span>{money(inv.total)}</span></div>
          {Number(inv.credited) > 0 && <div className="bill-final-line bill-final-deduct"><span>Credit / debit notes</span><span>− {money(inv.credited)}</span></div>}
          {!inv.cancelled && (inv.kind === 'SALE' || inv.kind === 'BILL') && Number(inv.due) !== Number(inv.total) && <div className="bill-final-line"><span>Still due</span><span>{money(inv.due)}</span></div>}
        </div>
        {inv.note && <p className="muted small" style={{ marginTop: '0.75rem' }}>{inv.note}</p>}
      </article>

      <ConfirmModal open={confirm} title={`Cancel ${inv.number}?`} message="The money and stock are reversed. The number stays, marked cancelled."
        confirmText="Cancel it" danger onConfirm={cancel} onCancel={() => setConfirm(false)} />
    </div>
  );
}
