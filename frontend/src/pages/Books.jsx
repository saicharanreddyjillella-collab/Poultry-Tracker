import { useState } from 'react';
import { Link } from 'react-router-dom';

import { booksAPI, getErrorMessage } from '../api/client';
import { Panel, StatTile } from '../components/ui';
import { todayISO } from '../utils/dates';
import useLoader from '../utils/useLoader';

const rupees = (n) => `₹${Number(n ?? 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const money0 = (n) => (Number(n) === 0 ? '—' : rupees(n));
const drcr = (n) => (Number(n) === 0 ? '—' : `${rupees(Math.abs(n))} ${Number(n) > 0 ? 'Dr' : 'Cr'}`);
const errText = (err) => err.response?.data?.error || err.response?.data?.detail || getErrorMessage(err);
const dayName = (d) => new Date(`${d}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
const fyStart = () => {
  const [y, m] = todayISO().split('-').map(Number);
  return `${m >= 4 ? y : y - 1}-04-01`;
};
const TABS = ['Trial balance', 'Balance sheet', 'Profit & loss', 'Day book', 'Cash & bank', 'Outstandings', 'Stock summary'];
const SLUG = { 'Trial balance': 'trial-balance', 'Balance sheet': 'balance-sheet', 'Profit & loss': 'pnl', 'Day book': 'day-book',
  'Cash & bank': 'bank-books', Outstandings: 'outstandings' };

/** Groups and ledgers as a table: a group folds open to its ledgers, a ledger opens to its entries. */
function Tree({ nodes, cols, fmt, onLedger, onLink, label }) {
  const [closed, setClosed] = useState({});
  const rows = [];
  const walk = (list, depth) => list.forEach((n, i) => {
    const key = `${depth}-${n.group ?? n.account ?? n.name}-${i}`;
    rows.push(
      <tr key={key} className={n.kind === 'group' ? 'row-toggle' : ''}>
        <td data-label="Name" style={{ paddingLeft: `${0.75 + depth * 1.25}rem` }}>
          {n.kind === 'group'
            ? <button type="button" className="link-btn" aria-expanded={!closed[key]} onClick={() => setClosed(c => ({ ...c, [key]: !c[key] }))}>
              {closed[key] ? '▸' : '▾'} <strong>{n.name}</strong></button>
            : n.account ? <button type="button" className="link-btn" onClick={() => onLedger(n.account, n.name)}>{n.name}</button>
              : n.link ? <button type="button" className="link-btn" onClick={() => onLink(n.link)}>{n.name}</button> : n.name}
        </td>
        {cols.map(([k, head, f]) => <td key={k} data-label={head} className="r num">{(f || fmt)(n[k])}</td>)}
      </tr>);
    if (n.kind === 'group' && !closed[key]) walk(n.children, depth + 1);
  });
  walk(nodes, 0);
  return (
    <div className="table-wrapper">
      <table className="data-table cards-on-phone" aria-label={label}>
        <thead><tr><th>Name</th>{cols.map(([k, head]) => <th key={k} className="r">{head}</th>)}</tr></thead>
        <tbody>{rows}</tbody>
      </table>
    </div>
  );
}

function VoucherPanel({ id, business, base, onClose }) {
  const [got, setGot] = useState({ id: null, v: null, error: '' });
  useLoader((isCurrent) => {
    booksAPI.voucher(id, { business })
      .then(r => { if (isCurrent()) setGot({ id, v: r.data, error: '' }); })
      .catch(err => { if (isCurrent()) setGot({ id, v: null, error: errText(err) }); });
  }, [id, business]);
  const v = got.id === id ? got.v : null;
  return (
    <Panel title="Entry" actions={<button type="button" className="btn btn-secondary btn-sm" onClick={onClose}>Close</button>}>
      {got.error && <p className="error-msg" role="alert">{got.error}</p>}
      {v && <div aria-label="Voucher">
        <p><strong>{v.type}</strong> · {dayName(v.date)} · {v.narration || 'no note'}{v.reversed && ' · reversed'}</p>
        <table className="data-table" aria-label="Voucher entries">
          <thead><tr><th>Ledger</th><th>Party</th><th className="r">Debit</th><th className="r">Credit</th></tr></thead>
          <tbody>{v.entries.map((e, i) => <tr key={i}><td>{e.account_name}</td><td>{e.party || ''}</td>
            <td className="r num">{Number(e.debit) ? rupees(e.debit) : ''}</td><td className="r num">{Number(e.credit) ? rupees(e.credit) : ''}</td></tr>)}</tbody>
        </table>
        {v.source && <p>Came from: {v.source.kind === 'invoice' && base
          ? <Link to={`${base}/invoices/${v.source.id}`}>{v.source.label}</Link> : v.source.label}</p>}
      </div>}
    </Panel>
  );
}

function LedgerView({ id, name, business, from, to, base, onBack }) {
  const [got, setGot] = useState({ key: '', data: null, error: '' });
  const [voucher, setVoucher] = useState(null);
  const key = `${id}|${from}|${to}`;
  useLoader((isCurrent) => {
    booksAPI.ledger(id, { business, from, to })
      .then(r => { if (isCurrent()) setGot({ key, data: r.data, error: '' }); })
      .catch(err => { if (isCurrent()) setGot({ key, data: null, error: errText(err) }); });
  }, [key, business]);
  const d = got.key === key ? got.data : null;
  return (
    <>
      <Panel title={`${name} — ${dayName(from)} to ${dayName(to)}`} actions={<span>
        <button type="button" className="btn btn-secondary btn-sm" onClick={onBack}>← Back</button>{' '}
        <DownloadButton url={`/accounting/books/ledger/${id}/`} params={{ business, from, to }} name={`${name}.xlsx`} /></span>}>
        {got.error && <p className="error-msg" role="alert">{got.error}</p>}
        {d && <>
          <div className="stat-row"><StatTile label="Opening" value={drcr(d.opening)} /><StatTile label="Closing" value={drcr(d.closing)} /></div>
          <div className="table-wrapper">
            <table className="data-table cards-on-phone" aria-label="Ledger entries">
              <thead><tr><th>Date</th><th>Type</th><th>Party</th><th>Narration</th><th className="r">Debit</th><th className="r">Credit</th><th className="r">Balance</th></tr></thead>
              <tbody>{d.rows.map((r, i) => (
                <tr key={i}><td data-label="Date">{dayName(r.date)}</td><td data-label="Type">{r.type}</td><td data-label="Party">{r.party || ''}</td>
                  <td data-label="Narration"><button type="button" className="link-btn" onClick={() => setVoucher(r.voucher)}>{r.narration || 'Open entry'}</button></td>
                  <td data-label="Debit" className="r num">{Number(r.debit) ? rupees(r.debit) : ''}</td>
                  <td data-label="Credit" className="r num">{Number(r.credit) ? rupees(r.credit) : ''}</td>
                  <td data-label="Balance" className="r num">{drcr(r.balance)}</td></tr>))}
                {!d.rows.length && <tr><td colSpan={7} className="muted">No entries in these dates.</td></tr>}</tbody>
            </table>
          </div>
        </>}
      </Panel>
      {voucher && <VoucherPanel id={voucher} business={business} base={base} onClose={() => setVoucher(null)} />}
    </>
  );
}

function DownloadButton({ url, params, name }) {
  const [error, setError] = useState('');
  const go = async () => {
    try {
      const r = await booksAPI.download(url, params);
      const href = URL.createObjectURL(r.data);
      const a = document.createElement('a'); a.href = href; a.download = name; a.click(); URL.revokeObjectURL(href);
    } catch (err) { setError(errText(err)); }
  };
  return <>
    <button type="button" className="btn btn-secondary btn-sm" onClick={go}>Excel</button>{' '}
    <button type="button" className="btn btn-secondary btn-sm" onClick={() => window.print()}>PDF / Print</button>
    {error && <span className="error-msg" role="alert"> {error}</span>}
  </>;
}

/** The core reports, Tally-style, for one business: every figure opens to its ledgers, entries and the record behind them.
 *  PDF is the browser's print of the same screen. */
export default function Books({ business, invoiceBase = '' }) {
  const [tab, setTab] = useState(TABS[0]);
  const [from, setFrom] = useState(fyStart());
  const [to, setTo] = useState(todayISO());
  const [type, setType] = useState('');
  const [ledger, setLedger] = useState(null);
  const [voucher, setVoucher] = useState(null);
  const [got, setGot] = useState({ key: '', data: null, error: '' });
  const params = { business, from, to, as_of: to, upto: to, ...(type && tab === 'Day book' ? { type } : {}) };
  const key = `${tab}|${business}|${from}|${to}|${type}`;

  useLoader((isCurrent) => {
    const call = tab === 'Stock summary' ? booksAPI.stock(params) : booksAPI.report(SLUG[tab], params);
    call.then(r => { if (isCurrent()) setGot({ key, data: r.data, error: '' }); })
      .catch(err => { if (isCurrent()) setGot({ key, data: null, error: errText(err) }); });
  }, [key]);

  const d = got.key === key ? got.data : null;
  const open = (id, name) => setLedger({ id, name });
  const download = tab === 'Stock summary' ? { url: '/inventory/stock-value/', p: { business, upto: to } }
    : { url: `/accounting/books/${SLUG[tab]}/`, p: params };
  const goTab = (link) => setTab(link === 'pnl' ? 'Profit & loss' : 'Stock summary');
  const ledgerTree = (nodes, label, cols, fmt = rupees) => <Tree nodes={nodes} cols={cols} fmt={fmt} onLedger={open} onLink={goTab} label={label} />;

  return (
    <div className="page">
      <h1>Books</h1>
      <div className="filter-row">
        <span className="seg" role="group" aria-label="Report">
          {TABS.map(t => <button key={t} type="button" className={`seg-btn ${tab === t ? 'on' : ''}`} aria-pressed={tab === t}
            onClick={() => { setTab(t); setLedger(null); setVoucher(null); }}>{t}</button>)}
        </span>
        <label>From <input type="date" aria-label="From" value={from} onChange={e => e.target.value && setFrom(e.target.value)} /></label>
        <label>To <input type="date" aria-label="To" value={to} onChange={e => e.target.value && setTo(e.target.value)} /></label>
      </div>

      {ledger && <LedgerView id={ledger.id} name={ledger.name} business={business} from={from} to={to} base={invoiceBase} onBack={() => setLedger(null)} />}
      {!ledger && got.error && got.key === key && <p className="error-msg" role="alert">{got.error}</p>}
      {!ledger && !d && !got.error && <p className="muted">Loading…</p>}

      {!ledger && d && (
        <Panel title={`${tab} — ${tab === 'Trial balance' || tab === 'Profit & loss' || tab === 'Day book' || tab === 'Cash & bank' ? `${dayName(from)} to ${dayName(to)}` : `as of ${dayName(to)}`}`}
          actions={<DownloadButton url={download.url} params={download.p} name={`${tab}.xlsx`} />}>
          {tab === 'Trial balance' && <>
            <p className={d.balanced ? 'tone-ok' : 'error-msg'} role="status">{d.balanced ? 'Debits and credits agree.' : 'Debits and credits do not agree.'}</p>
            {ledgerTree(d.nodes, 'Trial balance', [['open', 'Opening', drcr], ['dr', 'Debit', money0], ['cr', 'Credit', money0], ['close', 'Closing', drcr]])}
            <p><strong>Total</strong> — debit {rupees(d.total.dr)}, credit {rupees(d.total.cr)}</p>
          </>}

          {tab === 'Balance sheet' && <>
            <p className={d.balanced ? 'tone-ok' : 'error-msg'} role="status">{d.balanced ? 'The balance sheet balances.' : 'The balance sheet does not balance.'}</p>
            <h3>Liabilities and capital</h3>{ledgerTree(d.liabilities, 'Liabilities', [['amount', 'Amount']])}
            <p><strong>Total {rupees(d.total_liabilities)}</strong></p>
            <h3>Assets</h3>{ledgerTree(d.assets, 'Assets', [['amount', 'Amount']])}
            <p><strong>Total {rupees(d.total_assets)}</strong></p>
          </>}

          {tab === 'Profit & loss' && <>
            <h3>Trading — sales less the cost of what was sold</h3>
            {ledgerTree(d.trading.revenue, 'Sales and income', [['amount', 'Amount']])}
            <div className="stat-row">
              <StatTile label="Sales" value={rupees(d.trading.revenue_total)} />
              <StatTile label="Opening stock" value={rupees(d.trading.opening_stock)} />
              <StatTile label="Purchases" value={rupees(d.trading.purchases_total)} />
              <StatTile label="Closing stock" value={rupees(d.trading.closing_stock)} />
              <StatTile label="Gross profit" value={rupees(d.trading.gross_profit)} tone={Number(d.trading.gross_profit) < 0 ? 'bad' : undefined} />
            </div>
            {ledgerTree(d.trading.purchases, 'Purchases', [['amount', 'Amount']])}
            <h3>Expenses and other income</h3>
            {ledgerTree(d.below.expenses, 'Expenses', [['amount', 'Amount']])}
            {ledgerTree(d.below.other_income, 'Other income', [['amount', 'Amount']])}
            <p><strong>Net profit {rupees(d.net_profit)}</strong></p>
          </>}

          {tab === 'Day book' && <>
            <label>Type <select aria-label="Voucher type" value={type} onChange={e => setType(e.target.value)}>
              <option value="">All</option>{d.types.map(t => <option key={t.code} value={t.code}>{t.name}</option>)}</select></label>
            <div className="table-wrapper">
              <table className="data-table cards-on-phone" aria-label="Day book">
                <thead><tr><th>Date</th><th>Type</th><th>Narration</th><th>Ledgers</th><th className="r">Amount</th></tr></thead>
                <tbody>{d.rows.map(v => (
                  <tr key={v.id}><td data-label="Date">{dayName(v.date)}</td><td data-label="Type">{v.type}{v.reversed ? ' (reversed)' : ''}</td>
                    <td data-label="Narration"><button type="button" className="link-btn" onClick={() => setVoucher(v.id)}>{v.narration || 'Open entry'}</button></td>
                    <td data-label="Ledgers">{v.entries.map(e => e.account_name).join(', ')}</td><td data-label="Amount" className="r num">{rupees(v.amount)}</td></tr>))}
                  {!d.rows.length && <tr><td colSpan={5} className="muted">No entries in these dates.</td></tr>}</tbody>
              </table>
            </div>
            {d.total > d.shown && <p className="muted">Showing the first {d.shown} of {d.total}. Narrow the dates, or download the Excel for all of them.</p>}
          </>}

          {tab === 'Cash & bank' && (d.books.length ? d.books.map(b => (
            <div key={b.account}>
              <h3><button type="button" className="link-btn" onClick={() => open(b.account, b.name)}>{b.name}</button></h3>
              <div className="stat-row"><StatTile label="Opening" value={drcr(b.opening)} /><StatTile label="Money in" value={rupees(b.debit)} />
                <StatTile label="Money out" value={rupees(b.credit)} /><StatTile label="Closing" value={drcr(b.closing)} /></div>
              <div className="table-wrapper">
                <table className="data-table cards-on-phone" aria-label={`${b.name} book`}>
                  <thead><tr><th>Date</th><th>Party</th><th>Narration</th><th className="r">In</th><th className="r">Out</th><th className="r">Balance</th></tr></thead>
                  <tbody>{b.rows.map((r, i) => (
                    <tr key={i}><td data-label="Date">{dayName(r.date)}</td><td data-label="Party">{r.party || ''}</td>
                      <td data-label="Narration"><button type="button" className="link-btn" onClick={() => setVoucher(r.voucher)}>{r.narration || r.type}</button></td>
                      <td data-label="In" className="r num">{Number(r.debit) ? rupees(r.debit) : ''}</td><td data-label="Out" className="r num">{Number(r.credit) ? rupees(r.credit) : ''}</td>
                      <td data-label="Balance" className="r num">{drcr(r.balance)}</td></tr>))}</tbody>
                </table>
              </div>
            </div>)) : <p className="muted">No cash or bank entries in these dates.</p>)}

          {tab === 'Outstandings' && ['receivable', 'payable'].map(side => (
            <div key={side}>
              <h3>{side === 'receivable' ? 'To receive' : 'To pay'}</h3>
              {d[side].rows.length ? (
                <div className="table-wrapper">
                  <table className="data-table cards-on-phone" aria-label={side === 'receivable' ? 'To receive' : 'To pay'}>
                    <thead><tr><th>Party</th><th className="r">0–30 days</th><th className="r">31–60</th><th className="r">61+</th><th className="r">Total</th></tr></thead>
                    <tbody>{d[side].rows.map((r, i) => (
                      <tr key={i}><td data-label="Party">{r.name || r.party_name}</td>
                        {['0_30', '31_60', '61_plus'].map((k, j) => <td key={k} data-label={['0–30 days', '31–60', '61+'][j]} className="r num">{rupees(r[k])}</td>)}
                        <td data-label="Total" className="r num">{rupees(r.total)}</td></tr>))}</tbody>
                  </table>
                </div>) : <p className="muted">Nothing outstanding.</p>}
            </div>))}

          {tab === 'Stock summary' && <div className="table-wrapper">
            <table className="data-table cards-on-phone" aria-label="Stock summary">
              <thead><tr><th>Item</th><th>Unit</th><th className="r">Quantity</th><th className="r">Average cost</th><th className="r">Value</th></tr></thead>
              <tbody>{d.rows.map(r => <tr key={r.item_id}><td data-label="Item">{r.name}</td><td data-label="Unit">{r.unit}</td>
                <td data-label="Quantity" className="r num">{Number(r.qty)}</td><td data-label="Average cost" className="r num">{rupees(r.avg_cost)}</td>
                <td data-label="Value" className="r num">{rupees(r.value)}</td></tr>)}</tbody>
              <tfoot><tr><td colSpan={4}>Total</td><td className="r num">{rupees(d.total)}</td></tr></tfoot>
            </table>
          </div>}
        </Panel>
      )}
      {voucher && !ledger && <VoucherPanel id={voucher} business={business} base={invoiceBase} onClose={() => setVoucher(null)} />}
    </div>
  );
}
