import { useState } from 'react';

import { accountingAPI, getErrorMessage, invoicingAPI } from '../api/client';
import { Panel, StatTile } from '../components/ui';
import { todayISO } from '../utils/dates';
import useLoader from '../utils/useLoader';

const rupees = (n) => `₹${Number(n ?? 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const monthName = (ym) => new Date(`${String(ym).slice(0, 7)}-01T00:00:00`).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' });
const lastMonth = () => {
  const [y, m] = todayISO().split('-').map(Number);
  return m === 1 ? `${y - 1}-12` : `${y}-${String(m - 1).padStart(2, '0')}`;
};
const monthRange = (ym) => {
  const [y, m] = ym.split('-').map(Number);
  return { from: `${ym}-01`, to: `${ym}-${String(new Date(y, m, 0).getDate()).padStart(2, '0')}` };
};
const errText = (err) => err.response?.data?.error || getErrorMessage(err);
const TABS = ['GST paid', 'GSTR-1', 'GSTR-3B', 'Set-off'];
const HEAD = { cgst: 'CGST', sgst: 'SGST', igst: 'IGST' };

function Money({ label, row }) {
  return (
    <tr><td data-label="Item">{label}</td>
      <td data-label="Taxable" className="r num">{row.taxable !== undefined ? rupees(row.taxable) : '—'}</td>
      {['igst', 'cgst', 'sgst'].map(h => <td key={h} data-label={HEAD[h]} className="r num">{rupees(row[h])}</td>)}</tr>
  );
}

/** Owner: GST for one business — what was paid on purchases, the GSTR-1 and GSTR-3B summaries, and the month-end
 *  set-off of input tax against output tax, then paying what is left. */
export default function GstReports({ business }) {
  const [tab, setTab] = useState(TABS[0]);
  const [month, setMonth] = useState(lastMonth());
  const [version, setVersion] = useState(0);
  const [got, setGot] = useState({ key: '', data: null, error: '' });
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');
  const [payFrom, setPayFrom] = useState('');
  const { from, to } = monthRange(month);
  const key = `${tab}|${business}|${month}|${version}`;

  useLoader((isCurrent) => {
    const params = { business, from, to };
    const call = {
      'GST paid': () => invoicingAPI.gstPurchases(params),
      'GSTR-1': () => invoicingAPI.gstr1(params),
      'GSTR-3B': () => invoicingAPI.gstr3b(params),
      'Set-off': () => Promise.all([accountingAPI.gstSetoffPreview({ business, month }).catch(e => ({ data: { blocked: errText(e) } })),
        accountingAPI.gstSetoffs({ business }), accountingAPI.gstPayable({ business })])
        .then(([p, s, y]) => ({ data: { preview: p.data, runs: s.data, payable: y.data } })),
    }[tab];
    call().then(r => { if (isCurrent()) setGot({ key, data: r.data, error: '' }); })
      .catch(err => { if (isCurrent()) setGot({ key, data: null, error: errText(err) }); });
  }, [key]);

  const ready = got.key === key;
  const data = ready ? got.data : null;
  const act = async (call, done) => {
    setError(''); setMsg('');
    try { await call(); setMsg(done); setVersion(v => v + 1); } catch (err) { setError(errText(err)); }
  };
  const download = async (which, name) => {
    try {
      const r = await invoicingAPI.gstDownload(which, { business, from, to });
      const url = URL.createObjectURL(r.data);
      const a = document.createElement('a'); a.href = url; a.download = name; a.click(); URL.revokeObjectURL(url);
    } catch (err) { setError(errText(err)); }
  };

  return (
    <div className="page">
      <h1>GST</h1>
      <div className="filter-row">
        <span className="seg" role="group" aria-label="GST report">
          {TABS.map(t => <button key={t} type="button" className={`seg-btn ${tab === t ? 'on' : ''}`} aria-pressed={tab === t} onClick={() => setTab(t)}>{t}</button>)}
        </span>
        <label>Month <input type="month" aria-label="Month" value={month} onChange={e => e.target.value && setMonth(e.target.value)} /></label>
      </div>
      {got.error && ready && <p className="error-msg" role="alert">{got.error}</p>}
      {error && <p className="error-msg" role="alert">{error}</p>}
      {msg && <p className="tone-ok" role="status">{msg}</p>}
      {!data && !got.error && <p className="muted">Loading…</p>}

      {data && tab === 'GST paid' && (
        <Panel title={`GST paid on purchases — ${monthName(month)}`}>
          <div className="stat-row">
            <StatTile label="Tax paid" value={rupees(Number(data.totals.claimed) + Number(data.totals.in_cost))} />
            <StatTile label="Claimed back as input tax" value={rupees(data.totals.claimed)} />
            <StatTile label="Counted in the cost of goods" value={rupees(data.totals.in_cost)} />
          </div>
          {data.rows.length ? (
            <div className="table-wrapper">
              <table className="data-table cards-on-phone" aria-label="GST paid on purchases">
                <thead><tr><th>Month</th><th>Supplier</th><th className="r">Rate</th><th className="r">Taxable</th>
                  <th className="r">CGST</th><th className="r">SGST</th><th className="r">IGST</th><th className="r">Claimed</th><th className="r">In cost</th></tr></thead>
                <tbody>
                  {data.rows.map((r, i) => (
                    <tr key={i}>
                      <td data-label="Month">{monthName(r.month)}</td><td data-label="Supplier">{r.party_name}</td>
                      <td data-label="Rate" className="r">{Number(r.rate)}%</td><td data-label="Taxable" className="r num">{rupees(r.taxable)}</td>
                      <td data-label="CGST" className="r num">{rupees(r.cgst)}</td><td data-label="SGST" className="r num">{rupees(r.sgst)}</td>
                      <td data-label="IGST" className="r num">{rupees(r.igst)}</td><td data-label="Claimed" className="r num">{rupees(r.claimed)}</td>
                      <td data-label="In cost" className="r num">{rupees(r.in_cost)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <p className="muted">No GST on purchases in this month.</p>}
        </Panel>
      )}

      {data && tab === 'GSTR-1' && (
        <Panel title={`GSTR-1 summary — ${monthName(month)}`} actions={<button type="button" className="btn btn-secondary btn-sm" onClick={() => download('gstr1', `GSTR-1 ${month}.xlsx`)}>Download Excel</button>}>
          {data.missing_state.length > 0 && <p className="tone-warn" role="status">These invoices are to parties with no state, so they were treated as same-state: {data.missing_state.join(', ')}.</p>}
          <div className="table-wrapper">
            <table className="data-table cards-on-phone" aria-label="GSTR-1 sales by party with GSTIN">
              <caption>Sales to parties with a GSTIN (B2B)</caption>
              <thead><tr><th>Invoice</th><th>GSTIN</th><th>Party</th><th className="r">Rate</th><th className="r">Taxable</th><th className="r">CGST</th><th className="r">SGST</th><th className="r">IGST</th></tr></thead>
              <tbody>{data.b2b.map((r, i) => (
                <tr key={i}><td data-label="Invoice">{r.number}</td><td data-label="GSTIN">{r.gstin}</td><td data-label="Party">{r.party}</td><td data-label="Rate" className="r">{Number(r.rate)}%</td>
                  <td data-label="Taxable" className="r num">{rupees(r.taxable)}</td><td data-label="CGST" className="r num">{rupees(r.cgst)}</td><td data-label="SGST" className="r num">{rupees(r.sgst)}</td><td data-label="IGST" className="r num">{rupees(r.igst)}</td></tr>))}
                {!data.b2b.length && <tr><td colSpan={8} className="muted">None.</td></tr>}</tbody>
            </table>
          </div>
          <div className="table-wrapper">
            <table className="data-table cards-on-phone" aria-label="GSTR-1 other sales">
              <caption>Sales to others (B2C) by state and rate{data.b2c_large.length ? ` — ${data.b2c_large.length} large inter-state invoice(s) listed in the Excel` : ''}</caption>
              <thead><tr><th>State</th><th className="r">Rate</th><th className="r">Taxable</th><th className="r">CGST</th><th className="r">SGST</th><th className="r">IGST</th></tr></thead>
              <tbody>{data.b2c_small.map((r, i) => (
                <tr key={i}><td data-label="State">{r.place_of_supply || '—'}</td><td data-label="Rate" className="r">{Number(r.rate)}%</td>
                  <td data-label="Taxable" className="r num">{rupees(r.taxable)}</td><td data-label="CGST" className="r num">{rupees(r.cgst)}</td><td data-label="SGST" className="r num">{rupees(r.sgst)}</td><td data-label="IGST" className="r num">{rupees(r.igst)}</td></tr>))}
                {!data.b2c_small.length && <tr><td colSpan={6} className="muted">None.</td></tr>}</tbody>
            </table>
          </div>
          <div className="table-wrapper">
            <table className="data-table cards-on-phone" aria-label="GSTR-1 totals">
              <thead><tr><th>Item</th><th className="r">Taxable</th><th className="r">IGST</th><th className="r">CGST</th><th className="r">SGST</th></tr></thead>
              <tbody>
                <Money label="Credit notes (taken off)" row={data.credit_notes.reduce((t, r) => ({ taxable: t.taxable + Number(r.taxable), cgst: t.cgst + Number(r.cgst), sgst: t.sgst + Number(r.sgst), igst: t.igst + Number(r.igst) }), { taxable: 0, cgst: 0, sgst: 0, igst: 0 })} />
                <Money label="Exempt" row={{ taxable: data.exempt.taxable, cgst: 0, sgst: 0, igst: 0 }} />
                <Money label="Nil rated (0%)" row={{ taxable: data.nil_rated.taxable, cgst: 0, sgst: 0, igst: 0 }} />
                <Money label="Net tax on sales" row={data.totals} />
              </tbody>
            </table>
          </div>
          {data.hsn.length > 0 && (
            <div className="table-wrapper">
              <table className="data-table cards-on-phone" aria-label="HSN summary">
                <caption>HSN summary</caption>
                <thead><tr><th>HSN</th><th className="r">Rate</th><th className="r">Quantity</th><th className="r">Taxable</th><th className="r">CGST</th><th className="r">SGST</th><th className="r">IGST</th></tr></thead>
                <tbody>{data.hsn.map((r, i) => (
                  <tr key={i}><td data-label="HSN">{r.hsn || '—'}</td><td data-label="Rate" className="r">{Number(r.rate)}%</td><td data-label="Quantity" className="r num">{Number(r.qty)}</td>
                    <td data-label="Taxable" className="r num">{rupees(r.taxable)}</td><td data-label="CGST" className="r num">{rupees(r.cgst)}</td><td data-label="SGST" className="r num">{rupees(r.sgst)}</td><td data-label="IGST" className="r num">{rupees(r.igst)}</td></tr>))}</tbody>
              </table>
            </div>
          )}
        </Panel>
      )}

      {data && tab === 'GSTR-3B' && (
        <Panel title={`GSTR-3B summary — ${monthName(month)}`} actions={<button type="button" className="btn btn-secondary btn-sm" onClick={() => download('gstr3b', `GSTR-3B ${month}.xlsx`)}>Download Excel</button>}>
          <div className="table-wrapper">
            <table className="data-table cards-on-phone" aria-label="GSTR-3B">
              <thead><tr><th>Item</th><th className="r">Taxable</th><th className="r">IGST</th><th className="r">CGST</th><th className="r">SGST</th></tr></thead>
              <tbody>
                <Money label="3.1(a) Outward supplies with tax" row={data.outward_taxable} />
                <Money label="3.1(c) Outward, nil-rated or exempt" row={{ taxable: data.outward_exempt_nil.taxable, cgst: 0, sgst: 0, igst: 0 }} />
                <Money label="4 Input tax credit (claimed)" row={data.itc} />
                <Money label="Owed from earlier months" row={{ cgst: data.opening_owed.cgst, sgst: data.opening_owed.sgst, igst: data.opening_owed.igst }} />
                <Money label="Credit carried in" row={{ cgst: data.opening_credit.cgst, sgst: data.opening_credit.sgst, igst: data.opening_credit.igst }} />
                <Money label="6.1 Tax payable after set-off" row={data.tax_payable} />
                <Money label="Credit carried forward" row={data.credit_carried_forward} />
              </tbody>
            </table>
          </div>
          <p className="muted small">Set-off uses the order the law gives: IGST credit first against IGST, CGST, then SGST; CGST and SGST credit against their own tax, then IGST.</p>
        </Panel>
      )}

      {data && tab === 'Set-off' && (
        <>
          <Panel title={`Set off input tax — ${monthName(month)}`}>
            {data.preview.blocked && <p className="muted">{data.preview.blocked}</p>}
            {data.preview.moves?.length > 0 && (
              <div className="table-wrapper">
                <table className="data-table cards-on-phone" aria-label="Set-off">
                  <thead><tr><th>Input credit</th><th>Pays</th><th className="r">Amount</th></tr></thead>
                  <tbody>{data.preview.moves.map((m, i) => <tr key={i}><td data-label="Input credit">{HEAD[m.from]}</td><td data-label="Pays">{HEAD[m.to]}</td><td data-label="Amount" className="r num">{rupees(m.amount)}</td></tr>)}</tbody>
                </table>
              </div>
            )}
            <button type="button" className="btn btn-primary" disabled={!!data.preview.blocked}
              onClick={() => act(() => accountingAPI.gstSetoffRun({ business, month }), `GST set off for ${monthName(month)}.`)}>Set off {monthName(month)}</button>
          </Panel>
          <Panel title="Pay GST">
            <div className="stat-row">
              {['igst', 'cgst', 'sgst'].map(h => <StatTile key={h} label={`${HEAD[h]} owed`} value={rupees(data.payable.owed[h])} />)}
            </div>
            <div className="form-row">
              <label>Pay from <select aria-label="Pay from" value={payFrom} onChange={e => setPayFrom(e.target.value)}>
                <option value="">Select…</option>{data.payable.pay_from.map(l => <option key={l.id} value={l.id}>{l.name}</option>)}</select></label>
              <button type="button" className="btn btn-primary" disabled={!payFrom || Number(data.payable.total) <= 0}
                onClick={() => act(() => accountingAPI.gstPay({ business, paid_from: payFrom, date: todayISO() }), 'GST paid.')}>Pay {rupees(data.payable.total)}</button>
            </div>
          </Panel>
          {data.runs.length > 0 && (
            <Panel title="Earlier set-offs">
              <div className="table-wrapper">
                <table className="data-table cards-on-phone" aria-label="Earlier set-offs">
                  <thead><tr><th>Month</th><th className="r">Left to pay</th><th></th></tr></thead>
                  <tbody>{data.runs.map(r => (
                    <tr key={r.id}><td data-label="Month">{monthName(r.month)}</td>
                      <td data-label="Left to pay" className="r num">{rupees(['cgst', 'sgst', 'igst'].reduce((t, h) => t + Number(r.figures.to_pay?.[h] || 0), 0))}</td>
                      <td>{r.undone ? 'Undone' : <button type="button" className="btn btn-secondary btn-sm" onClick={() => act(() => accountingAPI.gstSetoffUndo(r.id), 'Set-off undone.')}>Undo</button>}</td></tr>))}</tbody>
                </table>
              </div>
            </Panel>
          )}
        </>
      )}
    </div>
  );
}
