import { Panel, StatTile } from './ui';
import { fmtDate } from '../utils/format';

const fmt = (n) => n != null ? Number(n).toLocaleString('en-IN', { maximumFractionDigits: 2, minimumFractionDigits: 0 }) : '—';
const rupees = (n) => n != null ? `₹${Number(n).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : '—';

/** A flock's whole-life report: how the birds and eggs did, and what it earned and cost. */
export default function FlockReport({ report: r, onPrint }) {
  const { flock, birds, eggs, feed, money } = r;
  const closed = flock.status === 'CLOSED';
  const profitTone = Number(money.profit) >= 0 ? 'ok' : 'danger';
  return (
    <Panel title="Flock report" className="flock-report"
           actions={<>{!closed && <span className="muted small">to date</span>}
             <button type="button" className="btn btn-secondary btn-sm" onClick={onPrint}>Print</button></>}>
      <div className="panel-body">
        <p className="farm-meta">{flock.farm_name} · placed {fmtDate(flock.placement_date)}
          {closed ? ` · closed ${fmtDate(flock.closed_on)}` : ''} · {flock.days_kept} days kept</p>
        <div className="stats-grid tiles">
          <StatTile label="Eggs per hen housed" value={fmt(eggs.eggs_per_hen_housed)} />
          <StatTile label="Livability" value={fmt(birds.livability_pct)} unit="%" />
          <StatTile label="Feed per dozen" value={fmt(feed.feed_per_dozen_kg)} unit={feed.feed_per_dozen_kg != null ? 'kg' : undefined} />
          <StatTile label="Cost per egg" value={money.cost_per_egg != null ? rupees(money.cost_per_egg) : '—'} />
          <StatTile label="Profit per egg" value={money.profit_per_egg != null ? rupees(money.profit_per_egg) : '—'} tone={profitTone} />
          <StatTile label="Profit per bird housed" value={rupees(money.profit_per_bird_housed)} tone={profitTone} />
        </div>

        <div className="bill-a4 pnl" style={{ maxWidth: 640 }} aria-label="Flock profit and loss">
          <h3 className="bill-section-title">Revenue</h3>
          <table className="bill-t"><tbody>
            {money.revenue_lines.length
              ? money.revenue_lines.map(l => <tr key={l.code}><td>{l.name}</td><td>{rupees(l.amount)}</td></tr>)
              : <tr><td>No sales</td><td>{rupees(0)}</td></tr>}
            <tr className="bill-t-total"><td>Revenue</td><td>{rupees(money.revenue)}</td></tr>
          </tbody></table>

          <h3 className="bill-section-title" style={{ marginTop: '1rem' }}>Costs</h3>
          <table className="bill-t"><tbody>
            {money.cost_lines.length
              ? money.cost_lines.map(l => <tr key={l.code}><td>{l.name}</td><td>{rupees(l.amount)}</td></tr>)
              : <tr><td>No costs</td><td>{rupees(0)}</td></tr>}
            <tr className="bill-t-total"><td>Costs</td><td>{rupees(money.cost)}</td></tr>
          </tbody></table>

          <div className="bill-final-compact" style={{ marginTop: '1rem' }}>
            <div className="bill-final-line bill-final-net"><span>Profit = revenue − costs</span>
              <span className={Number(money.profit) >= 0 ? '' : 'text-danger'}>{rupees(money.profit)}</span></div>
          </div>

          <h3 className="bill-section-title" style={{ marginTop: '1rem' }}>Birds</h3>
          <table className="bill-t"><tbody>
            <tr><td>Housed</td><td>{fmt(birds.housed)}</td></tr>
            <tr><td>Died</td><td>{fmt(birds.mortality)} ({fmt(birds.mortality_pct)}%)</td></tr>
            <tr><td>Culled</td><td>{fmt(birds.culls)}</td></tr>
            <tr><td>Sold as spent hens</td><td>{fmt(birds.sold)}</td></tr>
            <tr><td>Still in the flock</td><td>{fmt(birds.live)}</td></tr>
          </tbody></table>

          <h3 className="bill-section-title" style={{ marginTop: '1rem' }}>Eggs and feed</h3>
          <table className="bill-t"><tbody>
            <tr><td>Eggs laid</td><td>{fmt(eggs.total_eggs)} ({fmt(eggs.broken)} broken)</td></tr>
            <tr><td>Laying: average / peak</td><td>{fmt(eggs.avg_laying_pct)}% / {fmt(eggs.peak_laying_pct)}%{eggs.peak_week != null ? ` (week ${eggs.peak_week})` : ''}</td></tr>
            <tr><td>Feed used</td><td>{fmt(feed.total_feed_kg)} kg{feed.feed_per_egg_g != null ? ` (${fmt(feed.feed_per_egg_g)} g per egg)` : ''}</td></tr>
          </tbody></table>
          {eggs.eggs_in_stock > 0 && (
            <p className="farm-meta" style={{ marginTop: '0.5rem' }}>{fmt(eggs.eggs_in_stock)} eggs are still in stock — their sale is not in the revenue above yet.</p>
          )}
        </div>
      </div>
    </Panel>
  );
}
