import { useState, useEffect } from 'react';
import { reportAPI } from '../api/client';
import { Panel, StatTile } from '../components/ui';

export default function BreakEven() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    reportAPI.breakEven()
      .then(r => setData(r.data))
      .catch(() => setError('Could not load the break-even projection.'))
      .finally(() => setLoading(false));
  }, []);

  const fmt = (n) => (n == null ? '—' : Number(n).toLocaleString('en-IN'));

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Break-even Projection</h1>
          <p className="farm-meta">Each live flock run to day {data?.finish_age ?? 42} at today's feed rate
            (₹{data ? fmt(data.feed_rate_per_kg) : '—'}/kg): what it will cost and the selling price it breaks even at.</p>
        </div>
      </div>

      {error && <div className="alert-banner alert-banner-danger">{error}</div>}
      {loading ? <p className="muted">Loading…</p> : data && (
        <>
          <div className="stats-grid tiles">
            <StatTile label="Blended break-even" value={`₹${fmt(data.overall.blended_break_even_per_kg)}`} unit="/kg" note="all live flocks together" />
            <StatTile label="Average of flocks" value={`₹${fmt(data.avg_break_even_per_kg)}`} unit="/kg" />
            <StatTile label="Active flocks" value={data.active_flocks} note={`${fmt(data.overall.total_projected_birds)} birds projected`} />
            <StatTile label="Feed rate" value={`₹${fmt(data.rates.feed_cost_per_kg)}`} unit="/kg" />
          </div>
          <div className="stats-grid tiles">
            <StatTile label="Total projected cost" value={`₹${fmt(data.overall.total_cost)}`} />
            <StatTile label="Total projected weight" value={fmt(data.overall.total_projected_weight_kg)} unit="kg" />
            <StatTile label="Feed to finish" value={fmt(data.overall.total_feed_to_finish_bags)} unit="bags" />
          </div>

          <Panel title="By flock">
            {data.flocks.length === 0 ? <p className="panel-body muted">No active flocks to project.</p> : (
              <div className="table-wrapper">
                <table className="data-table cards-on-phone">
                  <thead>
                    <tr>
                      <th>Farm</th><th className="r">Age</th><th className="r">Chicks</th><th className="r">Proj. live</th>
                      <th className="r">Feed (bags)</th><th className="r">Proj. wt (kg)</th><th className="r">Total cost</th>
                      <th className="r">Cost/kg</th><th className="r">Break-even ₹/kg</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.flocks.map(f => (
                      <tr key={f.flock_id}>
                        <td className="cell-main"><span className="cell-title">{f.farm_name}</span> <span className="muted">{f.farm_code}</span></td>
                        <td data-label="Age" className="r num">{f.age_days}d</td>
                        <td data-label="Chicks" className="r num">{fmt(f.chicks_placed)}</td>
                        <td data-label="Proj. live" className="r num">{fmt(f.projected_live_at_finish)}</td>
                        <td data-label="Feed (bags)" className="r num">{fmt(f.feed_consumed_bags)} → {fmt(f.feed_to_finish_bags)}</td>
                        <td data-label="Proj. wt (kg)" className="r num">{fmt(f.projected_weight_kg)}</td>
                        <td data-label="Total cost" className="r num">₹{fmt(f.total_cost)}</td>
                        <td data-label="Cost/kg" className="r num">₹{fmt(f.cost_per_kg)}</td>
                        <td data-label="Break-even ₹/kg" className="r num"><strong>₹{fmt(f.break_even_price_per_kg)}</strong></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </>
      )}
    </div>
  );
}
