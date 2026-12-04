import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { invoicingAPI, getErrorMessage } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { Chip } from '../components/ui';
import ConfirmModal from '../components/ConfirmModal';
import { fmtDate, fmtNum } from '../utils/format';

const STATUS = { unpaid: ['danger', 'Unpaid'], part: ['warn', 'Part paid'], paid: ['ok', 'Paid'], cancelled: [undefined, 'Cancelled'] };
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

  useEffect(() => { invoicingAPI.get(id).then(r => setInv(r.data)).catch(e => setError(getErrorMessage(e))); }, [id]);

  const send = async () => {
    setError('');
    try { setSent((await invoicingAPI.send(id)).data); } catch (e) { setError(getErrorMessage(e)); }
  };
  const cancel = async () => {
    setConfirm(false); setError('');
    try { setInv((await invoicingAPI.cancel(id)).data); } catch (e) { setError(e.response?.data?.error || getErrorMessage(e)); }
  };

  if (!inv) return <div className="page">{error ? <p className="error-msg" role="alert">{error}</p> : <p className="muted">Loading…</p>}</div>;
  const from = inv.business_info;
  const sale = inv.kind === 'SALE';
  const waLink = (s) => `https://wa.me/91${(s.phone || '').replace(/\D/g, '').slice(-10)}?text=${encodeURIComponent(s.text)}`;

  return (
    <div className="page bill-page">
      <div className="bill-no-print">
        <div className="page-header">
          <button type="button" className="back-link" onClick={() => navigate(back)}>&larr; Invoices</button>
          <span className="head-spacer" />
          <button type="button" className="btn btn-secondary" onClick={() => window.print()}>Print</button>
          {sale && !inv.cancelled && <button type="button" className="btn btn-secondary" onClick={send}>Send on WhatsApp</button>}
          {isAdmin && !inv.cancelled && <button type="button" className="btn btn-secondary btn-danger-text" onClick={() => setConfirm(true)}>Cancel {sale ? 'invoice' : 'bill'}</button>}
        </div>
        {error && <p className="error-msg" role="alert">{error}</p>}
        {sent && (
          <div className="wa-preview" role="status" aria-label="Message">
            <p className="muted small">{sent.status === 'sent' ? 'Sent on WhatsApp.' : sent.status === 'no_phone' ? 'No phone number for this party.' : 'WhatsApp isn\'t connected yet — open it in WhatsApp to send.'}</p>
            <pre>{sent.text}</pre>
            {sent.status !== 'sent' && sent.phone && <a className="btn btn-primary btn-sm" href={waLink(sent)} target="_blank" rel="noreferrer">Open in WhatsApp</a>}
          </div>
        )}
      </div>

      <article className="bill-a4 invoice" aria-label={`${sale ? 'Invoice' : 'Bill'} ${inv.number}`}>
        <div className="bill-top">
          <div className="bill-company">
            <h2>{from.name}</h2>
            {from.legal_name && <p>{from.legal_name}</p>}
            {from.address && <p className="pre-line">{from.address}{from.state ? `, ${from.state}` : ''}</p>}
            {(from.phone || from.gstin) && <p>{[from.phone && `Phone ${from.phone}`, from.gstin && `GSTIN ${from.gstin}`].filter(Boolean).join(' · ')}</p>}
            <p>{sale ? (from.gst_registered ? 'Tax invoice' : 'Invoice') : 'Supplier bill (purchase)'}</p>
          </div>
          <div className="bill-top-right">
            <strong>{inv.number}</strong>
            <span className="bill-date">{fmtDate(inv.date)}</span>
            {inv.cancelled ? <Chip>Cancelled</Chip> : <Chip tone={STATUS[inv.status][0]}>{STATUS[inv.status][1]}</Chip>}
          </div>
        </div>
        <div className="bill-info-row">
          <span><strong>{sale ? 'Bill to' : 'From'}:</strong> {inv.party_name}</span>
          {inv.party_phone && <span>{inv.party_phone}</span>}
          {inv.party_address && <span>{inv.party_address}</span>}
          {inv.party_gst && <span>GSTIN {inv.party_gst}</span>}
          {inv.ref_no && <span>Their bill no. {inv.ref_no}</span>}
          {inv.due_date && <span><strong>Due by</strong> {fmtDate(inv.due_date)}</span>}
        </div>
        <table className="data-table inv-print" aria-label="Lines">
          <thead><tr><th>#</th><th>Description</th><th className="r">Qty</th><th className="r">Rate</th><th className="r">Discount</th><th className="r">Amount</th></tr></thead>
          <tbody>
            {inv.lines.map((l, i) => (
              <tr key={l.id}>
                <td>{i + 1}</td><td>{l.description}</td>
                <td className="r num">{fmtNum(l.qty, Number(l.qty) % 1 ? 2 : 0)} {l.unit_label}</td>
                <td className="r num">{money(l.rate)}</td>
                <td className="r num">{Number(l.discount) ? money(l.discount) : '—'}</td>
                <td className="r num">{money(l.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="bill-final-compact">
          {Number(inv.discount) > 0 && <>
            <div className="bill-final-line"><span>Subtotal</span><span>{money(inv.subtotal)}</span></div>
            <div className="bill-final-line bill-final-deduct"><span>Discount</span><span>− {money(inv.discount)}</span></div>
          </>}
          <div className="bill-final-line bill-final-net"><span>Total</span><span>{money(inv.total)}</span></div>
          {!inv.cancelled && Number(inv.due) !== Number(inv.total) && <div className="bill-final-line"><span>Still due</span><span>{money(inv.due)}</span></div>}
        </div>
        {inv.note && <p className="muted small" style={{ marginTop: '0.75rem' }}>{inv.note}</p>}
      </article>

      <ConfirmModal open={confirm} title={`Cancel ${inv.number}?`} message="The money and stock are reversed. The number stays, marked cancelled."
        confirmText="Cancel it" danger onConfirm={cancel} onCancel={() => setConfirm(false)} />
    </div>
  );
}
