import { Fragment, useEffect, useRef, useState } from 'react';
import { accountingAPI, getErrorMessage } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { Chip, Panel, StatTile } from '../components/ui';
import { fmtDate, fmtNum } from '../utils/format';

const BIZ = 'layer';
const SIDES = [['receivable', 'Traders owe us'], ['payable', 'We owe suppliers']];
const rs = (n) => `₹${fmtNum(n)}`;

/** Who owes what and for how long (shared core C10): ageing per party, each party's open bills,
 *  statements and reminders on WhatsApp, and the owner's credit terms. */
export default function LayerReceivables() {
  const { isAdmin } = useAuth();
  const [side, setSide] = useState('receivable');
  const [got, setGot] = useState({ side: null, data: null });
  const [open, setOpen] = useState(null);           // party id
  const [items, setItems] = useState(null);
  const [terms, setTerms] = useState({ credit_limit: '', credit_days: '' });
  const [sent, setSent] = useState(null);           // {status, text, phone}
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');
  const ticket = useRef(0);
  const itemsTicket = useRef(0);      // only the party opened last may fill the bills list
  const [savingTerms, setSavingTerms] = useState(false);

  const load = () => {
    const t = ++ticket.current;
    const at = side;
    accountingAPI.ageing({ business: BIZ, side: at })
      .then(r => { if (t === ticket.current) setGot({ side: at, data: r.data }); })
      .catch(e => { if (t === ticket.current) { setError(getErrorMessage(e)); setGot({ side: at, data: { rows: [], totals: {} } }); } });
  };
  useEffect(load, [side]);    
  const data = got.side === side ? got.data : null;

  const toggle = (row) => {
    setSent(null); setMsg(''); setError('');
    const t = ++itemsTicket.current;
    if (open === row.party_id) { setOpen(null); return; }
    setOpen(row.party_id); setItems(null);
    setTerms({ credit_limit: row.credit_limit ?? '', credit_days: row.credit_days ?? '' });
    accountingAPI.openItems(row.party_id, side)
      .then(r => { if (t === itemsTicket.current) setItems(r.data); })
      .catch(e => { if (t === itemsTicket.current) setError(getErrorMessage(e)); });
  };

  const send = async (row, reminder) => {
    setError(''); setSent(null);
    try { setSent((await accountingAPI.sendStatement(row.party_id, reminder)).data); } catch (e) { setError(getErrorMessage(e)); }
  };

  const saveTerms = async (e, row) => {
    e.preventDefault(); setError(''); setMsg('');
    if (savingTerms) return;
    setSavingTerms(true);
    try {
      await accountingAPI.patchParty(row.party_id, {
        credit_limit: String(terms.credit_limit).trim() === '' ? null : String(terms.credit_limit).replace(/,/g, '').trim(),
        credit_days: terms.credit_days === '' ? null : parseInt(terms.credit_days, 10),
      });
      setMsg(`Credit terms saved for ${row.name}.`);
      load();
    } catch (err) {
      const d = err.response?.data;
      setError(d && typeof d === 'object' && !d.detail ? Object.values(d).flat().join(' ') : getErrorMessage(err));
    }
    setSavingTerms(false);
  };

  const t = data?.totals || {};
  const waLink = (s) => `https://wa.me/91${(s.phone || '').replace(/\D/g, '').slice(-10)}?text=${encodeURIComponent(s.text)}`;

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Who owes what</h1>
          <p className="farm-meta">Open bills by age. Payments go to the bills they were set against, the rest to the oldest bill first.</p>
        </div>
      </div>

      <div className="filter-row">
        <span className="seg" role="group" aria-label="Side">
          {SIDES.map(([k, label]) => (
            <button key={k} type="button" className={`seg-btn ${side === k ? 'on' : ''}`} aria-pressed={side === k}
              onClick={() => { itemsTicket.current++; setSide(k); setOpen(null); }}>{label}</button>
          ))}
        </span>
      </div>

      {msg && <div className="alert-banner alert-banner-success" role="status">{msg}</div>}
      {error && <p className="error-msg" role="alert">{error}</p>}

      <div className="stats-grid tiles">
        <StatTile label={side === 'receivable' ? 'Owed to us' : 'We owe'} value={rs(t.total)} />
        <StatTile label="0–30 days" value={rs(t['0_30'])} />
        <StatTile label="31–60 days" value={rs(t['31_60'])} tone={Number(t['31_60']) ? 'warn' : undefined} />
        <StatTile label="Over 60 days" value={rs(t['61_plus'])} tone={Number(t['61_plus']) ? 'danger' : undefined} />
      </div>

      <Panel title={side === 'receivable' ? 'Traders' : 'Suppliers'}>
        {!data ? <p className="panel-body muted">Loading…</p> : data.rows.length === 0 ? (
          <p className="panel-body muted">Nothing open — everyone is settled.</p>
        ) : (
          <div className="table-wrapper">
            <table className="data-table cards-on-phone" aria-label="Ageing">
              <thead><tr><th>Party</th><th className="r">0–30</th><th className="r">31–60</th><th className="r">60+</th><th className="r">Advance</th><th className="r">Total</th><th>Terms</th></tr></thead>
              <tbody>
                {data.rows.map(r => {
                  const isOpen = open === r.party_id;
                  return (
                    <Fragment key={r.party_id}>
                      <tr className="row-toggle" aria-expanded={isOpen} onClick={() => toggle(r)}>
                        <td className="cell-main"><span className="cell-title">{r.name}</span> <span className="toggle-hint">{isOpen ? '▾' : '▸'} bills</span></td>
                        <td data-label="0–30" className="r num">{fmtNum(r['0_30'])}</td>
                        <td data-label="31–60" className={`r num ${Number(r['31_60']) ? 'tone-warn' : ''}`}>{fmtNum(r['31_60'])}</td>
                        <td data-label="60+" className={`r num ${Number(r['61_plus']) ? 'tone-danger' : ''}`}>{fmtNum(r['61_plus'])}</td>
                        <td data-label="Advance" className="r num">{Number(r.advance) ? fmtNum(r.advance) : '—'}</td>
                        <td data-label="Total" className="r num"><strong>{rs(r.total)}</strong></td>
                        <td data-label="Terms" className="cell-action">
                          {r.over_limit && <Chip tone="danger">Over limit</Chip>}
                          {Number(r.overdue) > 0 && <Chip tone="warn">{rs(r.overdue)} overdue</Chip>}
                          {r.credit_limit == null && r.credit_days == null && !Number(r.overdue) && <span className="muted small">—</span>}
                        </td>
                      </tr>
                      {isOpen && (
                        <tr><td colSpan={7} className="cell-detail">
                          {!items ? <p className="muted">Loading…</p> : (
                            <div className="table-wrapper">
                              <table className="data-table" aria-label={`Open bills ${r.name}`}>
                                <thead><tr><th>Bill</th><th className="r">Amount</th><th className="r">Paid</th><th className="r">Due</th><th className="r">Age</th></tr></thead>
                                <tbody>
                                  {items.bills.map(b => (
                                    <tr key={b.voucher_id}>
                                      <td>{fmtDate(b.date)} <span className="muted small">{b.narration}</span></td>
                                      <td className="r num">{fmtNum(b.amount)}</td>
                                      <td className="r num">{Number(b.paid) ? fmtNum(b.paid) : '—'}</td>
                                      <td className="r num"><strong>{fmtNum(b.due)}</strong></td>
                                      <td className={`r num ${b.overdue_days ? 'tone-warn' : ''}`}>{b.age_days} d{b.overdue_days ? ` · ${b.overdue_days} d late` : ''}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          )}
                          {side === 'receivable' && (
                            <div className="row-actions" style={{ marginTop: '0.75rem' }}>
                              <button type="button" className="btn btn-secondary btn-sm" onClick={() => send(r, false)}>Send statement</button>
                              <button type="button" className="btn btn-secondary btn-sm" onClick={() => send(r, true)}>Send reminder</button>
                            </div>
                          )}
                          {sent && (
                            <div className="wa-preview" role="status" aria-label="Message">
                              <p className="muted small">{sent.status === 'sent' ? 'Sent on WhatsApp.' : sent.status === 'no_phone' ? 'No phone number for this party — copy the message or add a number in Masters.' : 'WhatsApp isn\'t connected yet — open it in WhatsApp to send.'}</p>
                              <pre>{sent.text}</pre>
                              {sent.status !== 'sent' && sent.phone && <a className="btn btn-primary btn-sm" href={waLink(sent)} target="_blank" rel="noreferrer">Open in WhatsApp</a>}
                            </div>
                          )}
                          {side === 'receivable' && isAdmin && (
                            <form className="inline-form" onSubmit={e => saveTerms(e, r)} aria-label={`Credit terms ${r.name}`}>
                              <div className="form-group"><label htmlFor={`cl-${r.party_id}`}>Credit limit (₹)</label>
                                <input id={`cl-${r.party_id}`} inputMode="decimal" placeholder="no limit" value={terms.credit_limit}
                                  onChange={e => setTerms({ ...terms, credit_limit: e.target.value })} /></div>
                              <div className="form-group"><label htmlFor={`cd-${r.party_id}`}>Credit days</label>
                                <input id={`cd-${r.party_id}`} inputMode="numeric" placeholder="none" value={terms.credit_days}
                                  onChange={e => setTerms({ ...terms, credit_days: e.target.value })} /></div>
                              <button type="submit" className="btn btn-secondary" disabled={savingTerms}>Save terms</button>
                            </form>
                          )}
                          {side === 'receivable' && !isAdmin && (r.credit_limit != null || r.credit_days != null) && (
                            <p className="muted small">Credit limit {r.credit_limit != null ? rs(r.credit_limit) : 'none'} · {r.credit_days != null ? `${r.credit_days} days to pay` : 'no set days'}</p>
                          )}
                        </td></tr>
                      )}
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
