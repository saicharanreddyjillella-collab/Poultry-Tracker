import { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { layerAPI, changeRequestAPI } from '../api/client';
import PendingChanges from '../components/PendingChanges';
import brand from '../config/brand';
import { Chip, Panel, StatTile } from '../components/ui';
import { fmtDate, fmtNum } from '../utils/format';

const rupees = (n) => `₹${fmtNum(n)}`;

/** Layer farm today: eggs and laying %, which flocks still need today's entry, and each flock's money. */
export default function LayerDashboard() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [pending, setPending] = useState([]);

  const loadPending = () => changeRequestAPI.list({ app: 'layer', status: 'pending' }).then(r => setPending(r.data)).catch(() => setPending([]));
  useEffect(() => {
    layerAPI.dashboard().then(r => { setData(r.data); setLoading(false); }).catch(() => setLoading(false));
    loadPending();
  }, []);

  if (loading) return <p className="muted page">Loading…</p>;
  if (!data) return <div className="empty-state">Could not load the farm. Check the connection and refresh.</div>;

  const entries = data.entries_today || { done: 0, due: 0 };
  const left = Math.max(entries.due - entries.done, 0);
  const trend = data.trend_eggs || [];
  const eggs14 = trend.reduce((a, b) => a + b, 0);
  const active = data.flocks.filter(f => f.status === 'ACTIVE');
  const closed = data.flocks.filter(f => f.status !== 'ACTIVE');

  return (
    <div className="page dashboard">
      <div className="page-header">
        <div>
          <h1>{brand.layerName}</h1>
          <p className="farm-meta">
            {new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}
            {entries.due > 0 && <> · {entries.done} of {entries.due} daily entries done</>}
          </p>
        </div>
        <div className="header-actions">
          <Link to="/layer/new" className="btn btn-secondary">Sales &amp; purchases</Link>
          <Link to="/layer/entry" className="btn btn-primary">Daily entry</Link>
        </div>
      </div>

      {data.alerts?.length > 0 && (
        <Panel title="Needs a look" actions={<span className="muted small">against each flock's last 7 days · margins in Settings</span>}>
          <ul className="alert-list" aria-label="Alerts">
            {data.alerts.map((a, i) => (
              <li key={i} className={`alert-item alert-${a.level}`}>
                <Chip tone={a.level}>{{ laying: 'Laying drop', deaths: 'Deaths', feed: 'Feed intake', stock: 'Low stock' }[a.kind]}</Chip>
                <span className="alert-text">{a.message}</span>
                <Link to={a.flock_id ? `/layer/flocks/${a.flock_id}` : '/layer/stock'} className="panel-link">Open →</Link>
              </li>
            ))}
          </ul>
        </Panel>
      )}

      <PendingChanges rows={pending} app="layer" showFarm title="Waiting for the owner's approval" onDecided={loadPending} />

      <div className="stats-grid tiles">
        <StatTile label="Eggs today" value={fmtNum(data.eggs_today)}
                  note={`${fmtNum(eggs14)} in the last 14 days`} trend={trend} />
        <StatTile label="Laying today" value={data.laying_pct_today ?? '—'} unit={data.laying_pct_today != null ? '%' : undefined}
                  note={`${fmtNum(data.active_birds)} live birds`} />
        <StatTile label="Daily entries" value={entries.done} unit={`of ${entries.due}`}
                  note={left ? `${left} still to enter` : 'All entered'} tone={left ? 'warn' : 'ok'} />
        <StatTile label="Eggs in stock" value={fmtNum(data.egg_stock)} note={`${fmtNum(Math.floor((data.egg_stock || 0) / 30))} trays`} />
      </div>
      {data.egg_grading && data.egg_stock_by_grade?.length > 0 && (
        <Panel title="Eggs in stock by grade">
          <div className="panel-body stock-grades">
            {data.egg_stock_by_grade.map(g => (
              <Chip key={g.grade ?? 'none'}>{g.name}: {fmtNum(g.eggs)} ({fmtNum(Math.floor(g.eggs / 30))} trays)</Chip>
            ))}
          </div>
        </Panel>
      )}
      <div className="stats-grid tiles">
        <StatTile label="Cost so far" value={rupees(data.total_cost)} note="all flocks" />
        <StatTile label="Egg sales" value={rupees(data.total_revenue)} />
        <StatTile label="Net position" value={rupees(data.net_position)} tone={data.net_position >= 0 ? 'ok' : 'danger'} />
      </div>

      <Panel title="Flocks" actions={<Link to="/layer/flocks" className="panel-link">All flocks →</Link>}>
        {active.length === 0 ? (
          <div className="panel-body empty-inline">
            <p>No active flocks.</p>
            <Link to="/layer/flocks" className="btn btn-secondary">Add a flock</Link>
          </div>
        ) : (
          <div className="table-wrapper">
            <table className="data-table cards-on-phone">
              <thead>
                <tr><th>Flock</th><th className="r">Age</th><th className="r">Live birds</th><th className="r">Eggs today</th>
                  <th className="r">Laying %</th><th className="r">In stock</th><th className="r">Net</th><th>Today</th></tr>
              </thead>
              <tbody>
                {active.map(f => (
                  <tr key={f.flock_id}>
                    <td className="cell-main"><Link to={`/layer/flocks/${f.flock_id}`} className="cell-title">{f.flock_name}</Link> <span className="muted">{f.farm_name}</span></td>
                    <td data-label="Age" className="r num">{f.age_weeks} wk</td>
                    <td data-label="Live birds" className="r num">{fmtNum(f.live_birds)}</td>
                    <td data-label="Eggs today" className="r num">{f.eggs_today != null ? fmtNum(f.eggs_today) : '—'}</td>
                    <td data-label="Laying %" className="r num">{f.laying_pct_today ?? '—'}</td>
                    <td data-label="In stock" className="r num">{fmtNum(f.egg_stock)}</td>
                    <td data-label="Net" className={`r num ${f.net_position >= 0 ? 'tone-ok' : 'tone-danger'}`}>{rupees(f.net_position)}</td>
                    <td className="cell-action">
                      {f.entry_today ? <Chip tone="ok">Done{f.last_entry_by ? ` · ${f.last_entry_by}` : ''}</Chip>
                        : <Link to="/layer/entry" className="action-link"><Chip tone="warn">{f.sheds?.length && f.entries_today?.done ? `${f.entries_today.done} of ${f.entries_today.due} sheds` : 'Enter today'}</Chip></Link>}
                      {!f.entry_today && f.last_entry && <div className="cell-sub">last {fmtDate(f.last_entry, true)}</div>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {closed.length > 0 && (
          <p className="panel-foot">Closed: {closed.map((f, i) => (
            <span key={f.flock_id}>{i > 0 && ', '}<Link to={`/layer/flocks/${f.flock_id}`}>{f.flock_name}</Link></span>
          ))}</p>
        )}
      </Panel>
    </div>
  );
}
