import { useState, useEffect } from 'react';
import { reportAPI } from '../api/client';
import useFeedTypes from '../utils/useFeedTypes';
import { Panel, StatTile } from '../components/ui';
import { fmtDate } from '../utils/format';

export default function FeedForecast() {
  const [data, setData] = useState(null);
  const [weeks, setWeeks] = useState(4);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const feedTypes = useFeedTypes();

  const load = (w) => {
    setLoading(true); setError('');
    reportAPI.feedForecast(w)
      .then(r => setData(r.data))
      .catch(() => setError('Could not load the feed forecast.'))
      .finally(() => setLoading(false));
  };

  useEffect(() => { load(weeks); /* eslint-disable-next-line */ }, [weeks]);

  const fmt = (n) => Number(n).toLocaleString('en-IN');
  const bagsOf = (row, key) => row?.by_type?.[key]?.bags || 0;
  // columns: every active type, plus any other type the forecast happens to include
  const cols = feedTypes.types.filter(t => t.active || data?.totals?.by_type?.[t.key]);

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Feed Requirement Forecast</h1>
          <p className="farm-meta">Feed the active flocks will need, by week and feed type, from standard intake and mortality
            curves. A planning estimate, not a commitment.</p>
        </div>
        <select className="filter-select" aria-label="Horizon" value={weeks} onChange={e => setWeeks(parseInt(e.target.value))}>
          {[2, 4, 6, 8, 12].map(w => <option key={w} value={w}>Next {w} weeks</option>)}
        </select>
      </div>

      {error && <div className="alert-banner alert-banner-danger">{error}</div>}
      {loading ? <p className="muted">Loading…</p> : data && (
        <>
          <div className="stats-grid tiles">
            <StatTile label="Active flocks" value={data.active_flocks} />
            <StatTile label={`Total feed, ${data.weeks} weeks`} value={fmt(data.totals.total_bags)} unit="bags" note={`${fmt(data.totals.total_kg)} kg`} />
            {cols.map(t => <StatTile key={t.key} label={t.code} value={fmt(bagsOf(data.totals, t.key))} unit="bags" />)}
          </div>

          <Panel title="By week">
            <div className="table-wrapper">
              <table className="data-table cards-on-phone">
                <thead>
                  <tr><th>Week</th>{cols.map(t => <th key={t.key} className="r">{t.code}</th>)}<th className="r">Total (bags)</th></tr>
                </thead>
                <tbody>
                  {data.weekly.map(w => (
                    <tr key={w.week}>
                      <td className="cell-main"><span className="cell-title">Week {w.week}</span> <span className="muted">{fmtDate(w.start)} – {fmtDate(w.end)}</span></td>
                      {cols.map(t => <td key={t.key} data-label={t.code} className="r num">{fmt(bagsOf(w, t.key))}</td>)}
                      <td data-label="Total (bags)" className="r num"><strong>{fmt(w.total_bags)}</strong></td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr className="row-total">
                    <td className="cell-main"><strong>Total</strong></td>
                    {cols.map(t => <td key={t.key} data-label={t.code} className="r num">{fmt(bagsOf(data.totals, t.key))}</td>)}
                    <td data-label="Total (bags)" className="r num"><strong>{fmt(data.totals.total_bags)}</strong></td>
                  </tr>
                </tfoot>
              </table>
            </div>
          </Panel>

          {data.per_flock.length > 0 && (
            <Panel title="By flock">
              <div className="table-wrapper">
                <table className="data-table cards-on-phone">
                  <thead>
                    <tr><th>Farm</th><th className="r">Live birds</th><th className="r">Forecast (bags)</th><th className="r">kg</th></tr>
                  </thead>
                  <tbody>
                    {data.per_flock.map(f => (
                      <tr key={f.flock_id}>
                        <td className="cell-main"><span className="cell-title">{f.farm_name}</span> <span className="muted">{f.farm_code}</span></td>
                        <td data-label="Live birds" className="r num">{fmt(f.live_birds)}</td>
                        <td data-label="Forecast (bags)" className="r num">{fmt(f.forecast_bags)}</td>
                        <td data-label="kg" className="r num">{fmt(f.forecast_kg)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          )}
        </>
      )}
    </div>
  );
}
