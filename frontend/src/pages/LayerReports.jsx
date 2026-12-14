import { useState, useRef } from 'react';

import { accountingAPI } from '../api/client';
import { Panel } from '../components/ui';
import { todayISO, monthStartISO } from '../utils/dates';
import useLoader from '../utils/useLoader';
import FlockReport from '../components/FlockReport';

const BIZ = 'layer';
const TABS = ['P&L', 'By flock', 'Farm report', 'Balance Sheet', 'Cash Book', 'Trial Balance'];
const KIND = { FLOCK: 'Flock', SHED: 'Shed', BATCH: 'Batch', VEHICLE: 'Vehicle', OTHER: 'Other' };


export default function LayerReports() {
  const [tab, setTab] = useState('P&L');
  const [from, setFrom] = useState(monthStartISO());
  const [to, setTo] = useState(todayISO());
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const ticket = useRef(0);          // only the latest request may fill the page (a slow earlier tab can't overwrite it)

  const fmt = (n) => n != null ? Number(n).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '0.00';

  useLoader(() => {
    if (tab === 'Farm report') { ++ticket.current; return; }   // it loads itself, with its own dates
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
        {tab !== 'Farm report' && (
          <>
            <label className="date-inline">From <input type="date" value={from} max={to} onChange={e => setFrom(e.target.value)} /></label>
            <label className="date-inline">To <input type="date" value={to} max={todayISO()} onChange={e => setTo(e.target.value)} /></label>
          </>
        )}
      </div>

      {tab === 'Farm report' ? <FlockReport /> : loading ? <p className="muted">Loading…</p> : !data ? <Panel label="Report"><p className="panel-body muted">No data.</p></Panel> : (
        <>
          {tab === 'P&L' && (() => {
            const pct = (n) => (Number(data.revenue) ? ` (${(Number(n) / Number(data.revenue) * 100).toFixed(1)}%)` : '');
            const line = (r, i, sign = '') => <tr key={i}><td>{sign}{r.name}</td><td>₹{fmt(r.amount)}</td></tr>;
            return (
              <div className="bill-a4 pnl" style={{ maxWidth: 640 }} aria-label="Profit and loss">
                <h3 className="bill-section-title">Revenue</h3>
                <table className="bill-t"><tbody>
                  {data.revenue_lines?.length ? data.revenue_lines.map((r, i) => line(r, i)) : <tr><td>No sales</td><td>₹0.00</td></tr>}
                  <tr className="bill-t-total"><td>Revenue</td><td>₹{fmt(data.revenue)}</td></tr>
                </tbody></table>

                <h3 className="bill-section-title" style={{ marginTop: '1rem' }}>Cost of goods sold</h3>
                <table className="bill-t"><tbody>
                  <tr><td>Opening stock</td><td>₹{fmt(data.opening_stock)}</td></tr>
                  {data.purchase_lines?.map((r, i) => line(r, i, '+ '))}
                  <tr><td>− Closing stock (at average cost)</td><td>₹{fmt(data.closing_stock)}</td></tr>
                  <tr className="bill-t-total"><td>Cost of goods sold</td><td>₹{fmt(data.cogs)}</td></tr>
                </tbody></table>
                <div className="bill-final-compact" style={{ marginTop: '0.5rem' }}>
                  <div className="bill-final-line"><span><strong>Gross profit</strong> = revenue − cost of goods sold</span>
                    <span className={Number(data.gross_profit) >= 0 ? '' : 'text-danger'}>₹{fmt(data.gross_profit)}{pct(data.gross_profit)}</span></div>
                </div>

                <h3 className="bill-section-title" style={{ marginTop: '1rem' }}>Operating expenses</h3>
                <table className="bill-t"><tbody>
                  {data.opex_lines?.length ? data.opex_lines.map((r, i) => line(r, i)) : <tr><td>None</td><td>₹0.00</td></tr>}
                  <tr className="bill-t-total"><td>Operating expenses</td><td>₹{fmt(data.operating_expenses)}</td></tr>
                </tbody></table>
                {Number(data.other_income || 0) !== 0 && (
                  <>
                    <h3 className="bill-section-title" style={{ marginTop: '1rem' }}>Other income</h3>
                    <table className="bill-t"><tbody>
                      {data.other_income_lines?.map((r, i) => line(r, i))}
                      <tr className="bill-t-total"><td>Other income</td><td>₹{fmt(data.other_income)}</td></tr>
                    </tbody></table>
                  </>
                )}
                <div className="bill-final-compact" style={{ marginTop: '1rem' }}>
                  <div className="bill-final-line bill-final-net"><span>Net profit = gross profit − operating expenses{Number(data.other_income || 0) !== 0 ? ' + other income' : ''}</span>
                    <span className={Number(data.net_profit) >= 0 ? '' : 'text-danger'}>₹{fmt(data.net_profit)}{pct(data.net_profit)}</span></div>
                </div>
              </div>
            );
          })()}

          {tab === 'By flock' && (
            <Panel title="Profit by flock and cost centre" actions={<span className="muted small">profit = egg sales − (chicks + feed and medicine used + its share of expenses)</span>}>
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
                        <td className="cell-main"><span className="cell-title">Shared</span> <span className="muted small">costs not charged to a flock, stock differences</span></td>
                        <td data-label="Income" className="r num">₹{fmt(data.untagged.income)}</td>
                        <td data-label="Costs" className="r num">₹{fmt(data.untagged.cost)}</td>
                        <td data-label="Profit" className="r num">₹{fmt(data.untagged.profit)}</td>
                      </tr>
                    ) : null}
                  </tbody>
                  <tfoot><tr className="row-total"><td>Net profit</td><td /><td />
                    <td className="r num">₹{fmt((data.rows || []).filter(r => r.parent == null).reduce((t, r) => t + Number(r.profit), Number(data.untagged?.profit || 0)))}</td></tr></tfoot>
                </table>
              </div>
            </Panel>
          )}

          {tab === 'Balance Sheet' && (
            <Panel title="Balance sheet" actions={<span className={`small ${data.balanced ? 'tone-ok' : 'tone-danger'}`}>{data.balanced ? 'Balanced' : 'Not balanced'}</span>}>
              <div className="table-wrapper">
                <table className="data-table" aria-label="Balance sheet">
                  <tbody>
                    <tr><th colSpan={2}>Assets</th></tr>
                    {data.assets?.length ? data.assets.map((r, i) => <tr key={`a${i}`}><td>{r.name}</td><td className="r num">₹{fmt(r.amount)}</td></tr>) : <tr><td className="muted">None</td><td className="r num">₹0.00</td></tr>}
                    <tr className="row-total"><td>Total assets</td><td className="r num">₹{fmt(data.total_assets)}</td></tr>
                    <tr><th colSpan={2}>Liabilities</th></tr>
                    {data.liabilities?.length ? data.liabilities.map((r, i) => <tr key={`l${i}`}><td>{r.name}</td><td className="r num">₹{fmt(r.amount)}</td></tr>) : <tr><td className="muted">None</td><td className="r num">₹0.00</td></tr>}
                    <tr className="row-total"><td>Total liabilities</td><td className="r num">₹{fmt(data.total_liabilities)}</td></tr>
                    <tr><th colSpan={2}>Equity</th></tr>
                    {data.equity?.length ? data.equity.map((r, i) => <tr key={`e${i}`}><td>{r.name}</td><td className="r num">₹{fmt(r.amount)}</td></tr>) : <tr><td className="muted">None</td><td className="r num">₹0.00</td></tr>}
                    <tr className="row-total"><td>Total equity</td><td className="r num">₹{fmt(data.total_equity)}</td></tr>
                  </tbody>
                  <tfoot>
                    <tr className="row-total"><td>Liabilities + equity</td><td className="r num">₹{fmt(data.total_liab_equity)}</td></tr>
                  </tfoot>
                </table>
              </div>
            </Panel>
          )}

          {tab === 'Cash Book' && (
            <div aria-label="Cash book">
              {Object.entries(data).length === 0 ? <Panel label="Cash book"><p className="panel-body muted">No cash or bank accounts.</p></Panel> : null}
              {Object.entries(data).map(([code, cb]) => (
                <Panel key={code} title={cb.account} actions={<span className="muted small">{code}</span>}>
                  <div className="table-wrapper">
                    <table className="data-table" aria-label={`Cash book ${cb.account}`}>
                      <thead><tr><th>Opening</th><th className="r">Received</th><th className="r">Paid</th><th className="r">Closing</th></tr></thead>
                      <tbody><tr>
                        <td className="num">₹{fmt(cb.opening)}</td>
                        <td className="r num tone-ok">₹{fmt(cb.receipts)}</td>
                        <td className="r num">₹{fmt(cb.payments)}</td>
                        <td className="r num"><strong>₹{fmt(cb.closing)}</strong></td>
                      </tr></tbody>
                    </table>
                  </div>
                </Panel>
              ))}
            </div>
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
