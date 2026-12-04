import { useState, useEffect, useRef } from 'react';

import { accountingAPI } from '../api/client';
import { Panel, StatTile } from '../components/ui';
import { todayISO, monthStartISO } from '../utils/dates';

const BIZ = 'layer';
const TABS = ['P&L', 'By flock', 'Balance Sheet', 'Cash Book', 'Trial Balance'];
const KIND = { FLOCK: 'Flock', SHED: 'Shed', BATCH: 'Batch', VEHICLE: 'Vehicle', OTHER: 'Other' };


export default function LayerReports() {
  const [tab, setTab] = useState('P&L');
  const [from, setFrom] = useState(monthStartISO());
  const [to, setTo] = useState(todayISO());
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const ticket = useRef(0);          // only the latest request may fill the page (a slow earlier tab can't overwrite it)

  const fmt = (n) => n != null ? Number(n).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '0.00';

  useEffect(() => {
    setLoading(true);
    const p = { business: BIZ, from, to };
    const call =
      tab === 'P&L' ? accountingAPI.pnl({ ...p, detailed: 1 }) :
      tab === 'By flock' ? accountingAPI.costCentreReport(p) :
      tab === 'Cash Book' ? accountingAPI.cashBook(p) :
      tab === 'Balance Sheet' ? accountingAPI.balanceSheet({ business: BIZ, upto: to }) :
      accountingAPI.trialBalance({ business: BIZ, upto: to });
    const t = ++ticket.current;
    call.then(r => { if (t === ticket.current) { setData(r.data); setLoading(false); } })
      .catch(() => { if (t === ticket.current) { setData(null); setLoading(false); } });
  }, [tab, from, to]);

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Reports</h1>
          <p className="farm-meta">Profit &amp; loss, cash book, balance sheet and trial balance for the layer farm.</p>
        </div>
        <button className="btn btn-secondary" onClick={() => window.print()}>Print</button>
      </div>

      <div className="filter-row no-print">
        <span className="seg seg-wrap" role="group" aria-label="Report">
          {TABS.map(t => <button key={t} type="button" className={`seg-btn ${tab === t ? 'on' : ''}`} aria-pressed={tab === t} onClick={() => setTab(t)}>{t}</button>)}
        </span>
        <span className="head-spacer" />
        <label className="date-inline">From <input type="date" value={from} max={to} onChange={e => setFrom(e.target.value)} /></label>
        <label className="date-inline">To <input type="date" value={to} max={todayISO()} onChange={e => setTo(e.target.value)} /></label>
      </div>

      {loading ? <p className="muted">Loading…</p> : !data ? <Panel label="Report"><p className="panel-body muted">No data.</p></Panel> : (
        <>
          {tab === 'P&L' && (
            <div className="bill-a4" style={{ maxWidth: 640 }}>
              <h3 className="bill-section-title">Income</h3>
              <table className="bill-t"><tbody>
                {data.income_lines?.length ? data.income_lines.map((r, i) => <tr key={i}><td>{r.name}</td><td>₹{fmt(r.amount)}</td></tr>) : <tr><td>No income</td><td>₹0.00</td></tr>}
                <tr className="bill-t-total"><td>Total Income</td><td>₹{fmt(data.income)}</td></tr>
              </tbody></table>
              <h3 className="bill-section-title" style={{ marginTop: '1rem' }}>Expenses</h3>
              <table className="bill-t"><tbody>
                {data.expense_lines?.length ? data.expense_lines.map((r, i) => <tr key={i}><td>{r.name}</td><td>₹{fmt(r.amount)}</td></tr>) : <tr><td>No expenses</td><td>₹0.00</td></tr>}
                <tr className="bill-t-total"><td>Total Expenses</td><td>₹{fmt(data.expense)}</td></tr>
              </tbody></table>
              <div className="bill-final-compact" style={{ marginTop: '1rem' }}>
                <div className="bill-final-line bill-final-net"><span>Net Profit</span><span className={data.profit >= 0 ? '' : 'text-danger'}>₹{fmt(data.profit)}</span></div>
              </div>
            </div>
          )}

          {tab === 'Balance Sheet' && (
            <div className="bill-a4" style={{ maxWidth: 640 }}>
              <div className="bill-two-col">
                <div>
                  <h3 className="bill-section-title">Assets</h3>
                  <table className="bill-t"><tbody>
                    {data.assets?.map((r, i) => <tr key={i}><td>{r.name}</td><td>₹{fmt(r.amount)}</td></tr>)}
                    <tr className="bill-t-total"><td>Total Assets</td><td>₹{fmt(data.total_assets)}</td></tr>
                  </tbody></table>
                </div>
                <div>
                  <h3 className="bill-section-title">Liabilities</h3>
                  <table className="bill-t"><tbody>
                    {data.liabilities?.length ? data.liabilities.map((r, i) => <tr key={i}><td>{r.name}</td><td>₹{fmt(r.amount)}</td></tr>) : <tr><td>None</td><td>₹0.00</td></tr>}
                    <tr className="bill-t-total"><td>Total Liabilities</td><td>₹{fmt(data.total_liabilities)}</td></tr>
                  </tbody></table>
                  <h3 className="bill-section-title" style={{ marginTop: '0.75rem' }}>Equity</h3>
                  <table className="bill-t"><tbody>
                    {data.equity?.map((r, i) => <tr key={i}><td>{r.name}</td><td>₹{fmt(r.amount)}</td></tr>)}
                    <tr className="bill-t-total"><td>Total Equity</td><td>₹{fmt(data.total_equity)}</td></tr>
                  </tbody></table>
                </div>
              </div>
              <div className="bill-final-compact" style={{ marginTop: '1rem' }}>
                <div className="bill-final-line"><span>Total Assets</span><span>₹{fmt(data.total_assets)}</span></div>
                <div className="bill-final-line"><span>Liabilities + Equity</span><span>₹{fmt(data.total_liab_equity)}</span></div>
                <p className="farm-meta" style={{ marginTop: '0.5rem' }}>{data.balanced ? '✓ Balanced' : '⚠️ Not balanced'}</p>
              </div>
            </div>
          )}

          {tab === 'Cash Book' && Object.entries(data).map(([code, cb]) => (
            <Panel key={code} title={cb.account}>
              <div className="panel-body">
                <div className="stats-grid tiles">
                  <StatTile label="Opening" value={`₹${fmt(cb.opening)}`} />
                  <StatTile label="Received" value={`₹${fmt(cb.receipts)}`} tone="ok" />
                  <StatTile label="Paid" value={`₹${fmt(cb.payments)}`} />
                  <StatTile label="Closing" value={`₹${fmt(cb.closing)}`} />
                </div>
              </div>
            </Panel>
          ))}

          {tab === 'By flock' && (
            <Panel title="Profit by flock and cost centre" actions={<span className="muted small">costs include feed, medicine and chicks put into the flock</span>}>
              <div className="table-wrapper">
                <table className="data-table cards-on-phone" aria-label="By cost centre">
                  <thead><tr><th>Centre</th><th className="r">Income</th><th className="r">Costs</th><th className="r">Profit</th></tr></thead>
                  <tbody>
                    {data.rows?.map(r => (
                      <tr key={r.id}>
                        <td className="cell-main"><span className="cell-title">{r.name}</span> <span className="muted small">{KIND[r.kind]}{r.active ? '' : ' · closed'}</span></td>
                        <td data-label="Income" className="r num">₹{fmt(r.income)}</td>
                        <td data-label="Costs" className="r num">₹{fmt(r.cost)}</td>
                        <td data-label="Profit" className={`r num ${Number(r.profit) < 0 ? 'tone-danger' : ''}`}><strong>₹{fmt(r.profit)}</strong></td>
                      </tr>
                    ))}
                    {data.untagged && (Number(data.untagged.income) || Number(data.untagged.cost)) ? (
                      <tr className="muted">
                        <td className="cell-main"><span className="cell-title">Not tagged to a centre</span> <span className="muted small">purchases into stock, shared costs</span></td>
                        <td data-label="Income" className="r num">₹{fmt(data.untagged.income)}</td>
                        <td data-label="Costs" className="r num">₹{fmt(data.untagged.cost)}</td>
                        <td data-label="Profit" className="r num">₹{fmt(data.untagged.profit)}</td>
                      </tr>
                    ) : null}
                  </tbody>
                </table>
              </div>
            </Panel>
          )}

          {tab === 'Trial Balance' && (
            <Panel title="Trial balance" actions={<span className={`small ${data.balanced ? 'tone-ok' : 'tone-danger'}`}>{data.balanced ? 'Balanced' : 'Not balanced'}</span>}>
              <div className="table-wrapper">
                <table className="data-table">
                  <thead><tr><th>Code</th><th>Account</th><th>Type</th><th className="r">Debit</th><th className="r">Credit</th></tr></thead>
                  <tbody>
                    {data.rows?.map((r, i) => (
                      <tr key={i}><td className="muted">{r.code}</td><td>{r.name}</td><td>{r.type}</td><td className="r num">{r.debit > 0 ? `₹${fmt(r.debit)}` : '—'}</td><td className="r num">{r.credit > 0 ? `₹${fmt(r.credit)}` : '—'}</td></tr>
                    ))}
                  </tbody>
                  <tfoot><tr className="row-total"><td colSpan={3}>Total</td><td className="r num">₹{fmt(data.total_debit)}</td><td className="r num">₹{fmt(data.total_credit)}</td></tr></tfoot>
                </table>
              </div>
            </Panel>
          )}
        </>
      )}
    </div>
  );
}
