import { useState } from 'react';

import { getErrorMessage, invoicingAPI } from '../api/client';
import { Panel, StatTile } from '../components/ui';
import { todayISO } from '../utils/dates';
import useLoader from '../utils/useLoader';

const rupees = (n) => `₹${Number(n ?? 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const monthName = (ym) => new Date(`${ym}-01T00:00:00`).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' });
const yearStart = () => `${todayISO().slice(0, 4)}-01-01`;

/** Owner: GST for one business. "GST paid" shows what was paid on purchases and whether it was claimed
 *  or went into cost. (The GSTR-1, GSTR-3B and set-off tabs arrive with the next piece of work.) */
export default function GstReports({ business }) {
  const [from, setFrom] = useState(yearStart());
  const [to, setTo] = useState(todayISO());
  const [got, setGot] = useState({ data: null, error: '' });

  useLoader((isCurrent) => {
    setGot({ data: null, error: '' });
    invoicingAPI.gstPurchases({ business, from, to })
      .then(r => { if (isCurrent()) setGot({ data: r.data, error: '' }); })
      .catch(err => { if (isCurrent()) setGot({ data: null, error: getErrorMessage(err) }); });
  }, [business, from, to]);

  const { data, error } = got;
  return (
    <div className="page">
      <h1>GST</h1>
      <Panel title="GST paid on purchases" actions={
        <span className="form-row">
          <label>From <input type="date" aria-label="From" value={from} onChange={e => setFrom(e.target.value)} /></label>
          <label>To <input type="date" aria-label="To" value={to} onChange={e => setTo(e.target.value)} /></label>
        </span>}>
        {error && <p className="error-msg" role="alert">{error}</p>}
        {!data && !error && <p className="muted">Loading…</p>}
        {data && <>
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
          ) : <p className="muted">No GST on purchases in these dates.</p>}
        </>}
      </Panel>
    </div>
  );
}
