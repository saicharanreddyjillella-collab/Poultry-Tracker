import { useState, useEffect } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { layerAPI, getErrorMessage } from '../api/client';
import { todayISO } from '../utils/dates';
import { Panel, StatTile } from '../components/ui';
import { fmtDate } from '../utils/format';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend } from 'recharts';

export default function LayerFlockDetail() {
  const { id } = useParams();
  const [summary, setSummary] = useState(null);
  const [costs, setCosts] = useState([]);
  const [entries, setEntries] = useState([]);
  const [showDaily, setShowDaily] = useState(false);
  const [daily, setDaily] = useState({ date: todayISO(), eggs: '', broken: '', feed_kg: '', mortality: '', culls: '' });
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();

  const [prod, setProd] = useState(null);
  const load = () => {
    Promise.all([layerAPI.flockSummary(id), layerAPI.flockCosts(id), layerAPI.dailyEntries({ flock: id }), layerAPI.flockProduction(id)])
      .then(([s, c, e, p]) => { setSummary(s.data); setCosts(c.data); setEntries(e.data); setProd(p.data); setLoading(false); })
      .catch(() => setLoading(false));
  };
  useEffect(load, [id]);

  const fmt = (n) => n != null ? Number(n).toLocaleString('en-IN', { maximumFractionDigits: 2 }) : '0';

  const submitDaily = async (e) => {
    e.preventDefault(); setError('');
    try {
      await layerAPI.createDailyEntry({
        flock: id, date: daily.date,
        eggs: parseInt(daily.eggs) || 0, broken: parseInt(daily.broken) || 0,
        feed_kg: parseFloat(daily.feed_kg) || 0,
        mortality: parseInt(daily.mortality) || 0, culls: parseInt(daily.culls) || 0,
      });
      setShowDaily(false);
      setDaily({ date: todayISO(), eggs: '', broken: '', feed_kg: '', mortality: '', culls: '' });
      load();
    } catch (err) { setError(getErrorMessage(err)); }
  };

  if (loading) return <p className="muted page">Loading…</p>;
  if (!summary) return <div className="empty-state"><p>Flock not found.</p></div>;

  const s = summary;
  const profit = s.net_position >= 0;

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <button className="back-link" onClick={() => navigate('/layer/flocks')}>&larr; Flocks</button>
          <h1>{s.flock_name}</h1>
          <p className="farm-meta">{s.farm_name} · placed {fmtDate(s.placement_date)} · week {Math.floor(s.age_days / 7)} (day {s.age_days}) · {fmt(s.bird_count)} birds placed
            {s.status !== 'ACTIVE' && ' · closed'}</p>
        </div>
        {s.status === 'ACTIVE' && <button className="btn btn-primary" onClick={() => setShowDaily(!showDaily)}>+ Daily Entry</button>}
      </div>

      {error && <div className="error-msg" role="alert">{error}</div>}

      {showDaily && (
        <Panel title="Daily entry">
          <form onSubmit={submitDaily} className="panel-body">
            <div className="form-row">
              <div className="form-group"><label>Date *</label><input type="date" value={daily.date} max={todayISO()} onChange={e => setDaily({ ...daily, date: e.target.value })} required /></div>
              <div className="form-group"><label>Eggs laid</label><input type="text" inputMode="numeric" value={daily.eggs} onChange={e => setDaily({ ...daily, eggs: e.target.value })} /></div>
              <div className="form-group"><label>Broken</label><input type="text" inputMode="numeric" value={daily.broken} onChange={e => setDaily({ ...daily, broken: e.target.value })} /></div>
            </div>
            <div className="form-row">
              <div className="form-group"><label>Feed (kg)</label><input type="text" inputMode="decimal" value={daily.feed_kg} onChange={e => setDaily({ ...daily, feed_kg: e.target.value })} /></div>
              <div className="form-group"><label>Mortality</label><input type="text" inputMode="numeric" value={daily.mortality} onChange={e => setDaily({ ...daily, mortality: e.target.value })} /></div>
              <div className="form-group"><label>Culls</label><input type="text" inputMode="numeric" value={daily.culls} onChange={e => setDaily({ ...daily, culls: e.target.value })} /></div>
            </div>
            <div className="form-actions">
              <button type="button" className="btn btn-secondary" onClick={() => setShowDaily(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Save Entry</button>
            </div>
          </form>
        </Panel>
      )}

      <div className="stats-grid tiles">
        <StatTile label="Live birds" value={fmt(s.live_birds)} note={`${fmt(s.total_mortality)} dead · ${fmt(s.total_culls)} culled`} />
        <StatTile label="Total eggs" value={fmt(s.total_eggs)} note={`${fmt(s.eggs_sold)} sold`} />
        <StatTile label="Eggs in stock" value={fmt(s.egg_stock)} note={`${fmt(Math.floor(s.egg_stock / 30))} trays`} />
        <StatTile label="Cost per egg" value={s.cost_per_egg != null ? `₹${fmt(s.cost_per_egg)}` : '—'} />
      </div>
      <div className="stats-grid tiles">
        <StatTile label="Total cost" value={`₹${fmt(s.total_cost)}`} />
        <StatTile label="Egg sales" value={`₹${fmt(s.egg_revenue)}`} />
        <StatTile label="Net position" value={`₹${fmt(s.net_position)}`} tone={profit ? 'ok' : 'danger'} />
      </div>

      <Panel title="Production">
        {prod && prod.rows.length ? (
          <>
            <div className="panel-body">
              <div className="stats-grid tiles">
                <StatTile label="Average laying" value={prod.avg_laying_pct} unit="%" />
                <StatTile label="Peak laying" value={prod.peak_laying_pct} unit="%" />
                <StatTile label="Feed per egg" value={prod.feed_per_egg_g != null ? prod.feed_per_egg_g : '—'} unit={prod.feed_per_egg_g != null ? 'g' : undefined} />
                <StatTile label="Total feed" value={fmt(prod.total_feed_kg)} unit="kg" />
              </div>
              {prod.rows.length > 1 && (
                <ResponsiveContainer width="100%" height={260}>
                  <LineChart data={prod.rows}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E4EAF0" vertical={false} />
                    <XAxis dataKey="day" label={{ value: 'Day', position: 'insideBottom', offset: -2 }} />
                    <YAxis yAxisId="pct" domain={[0, 100]} unit="%" width={44} />
                    <YAxis yAxisId="g" orientation="right" unit=" g" width={52} />
                    <Tooltip />
                    <Legend />
                    <Line yAxisId="pct" type="monotone" dataKey="laying_pct" name="Laying %" stroke="#0E7C66" strokeWidth={2} dot={false} />
                    <Line yAxisId="g" type="monotone" dataKey="feed_per_egg_g" name="Feed per egg (g)" stroke="#C2410C" strokeWidth={1.5} strokeDasharray="4 4" dot={false} connectNulls />
                  </LineChart>
                </ResponsiveContainer>
              )}
            </div>
            <div className="table-wrapper">
              <table className="data-table cards-on-phone">
                <thead><tr><th>Date</th><th className="r">Eggs</th><th className="r">Laying %</th><th className="r">Feed/egg</th><th className="r">Broken</th><th className="r">Feed kg</th><th className="r">Mort.</th><th className="r">Culls</th><th className="r">Live</th><th className="r">Total eggs</th></tr></thead>
                <tbody>
                  {prod.rows.slice().reverse().map((r, i) => (
                    <tr key={i}>
                      <td className="cell-main"><span className="cell-title">{fmtDate(r.date)}</span> <span className="muted">day {r.day}</span></td>
                      <td data-label="Eggs" className="r num">{fmt(r.eggs)}</td>
                      <td data-label="Laying %" className="r num">{r.laying_pct}%</td>
                      <td data-label="Feed/egg" className="r num">{r.feed_per_egg_g != null ? `${r.feed_per_egg_g} g` : '—'}</td>
                      <td data-label="Broken" className="r num">{r.broken}</td>
                      <td data-label="Feed kg" className="r num">{fmt(r.feed_kg)}</td>
                      <td data-label="Mort." className={`r num ${r.mortality ? 'tone-warn' : ''}`}>{r.mortality}</td>
                      <td data-label="Culls" className="r num">{r.culls}</td>
                      <td data-label="Live" className="r num">{fmt(r.live_birds)}</td>
                      <td data-label="Total eggs" className="r num">{fmt(r.cumulative_eggs)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : <p className="panel-body muted">No daily entries yet. Add one to track laying % and feed per egg.</p>}
      </Panel>

      <Panel title="Cost breakdown">
        {s.cost_lines?.length ? (
          <div className="table-wrapper">
            <table className="data-table">
              <thead><tr><th>Category</th><th className="r">Amount</th><th className="r">Share</th></tr></thead>
              <tbody>
                {s.cost_lines.map((l, i) => (
                  <tr key={i}><td>{l.category}</td><td className="r num">₹{fmt(l.amount)}</td>
                    <td className="r num muted">{Number(s.total_cost) ? Math.round(Number(l.amount) / Number(s.total_cost) * 100) : 0}%</td></tr>
                ))}
              </tbody>
              <tfoot><tr className="row-total"><td>Total</td><td className="r num">₹{fmt(s.total_cost)}</td><td /></tr></tfoot>
            </table>
          </div>
        ) : <p className="panel-body muted">No costs charged yet.</p>}
      </Panel>
    </div>
  );
}
