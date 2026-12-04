import { useState } from 'react';
import { ReportSkeleton } from '../components/Skeletons';
import { reportAPI } from '../api/client';
import { useAuth } from '../context/AuthContext';
import ScopeSwitch from '../components/ScopeSwitch';
import { useScope } from '../utils/useScope';
import { Chip, Panel, StatTile } from '../components/ui';
import { fmtDate } from '../utils/format';
import useLoader from '../utils/useLoader';

const VIEWS = [['monthly', 'Monthly'], ['tilldate', 'Till Date'], ['region', 'Region']];

/** Results of sold flocks: one month, everything to date, or by region. Company costs for admins only. */
export default function Reports() {
  const { isAdmin } = useAuth();   // company costs: admin only
  const [view, setView] = useState('monthly'); // monthly, tilldate, region
  const [year, setYear] = useState(new Date().getFullYear());
  const [month, setMonth] = useState(new Date().getMonth() + 1);
  const [regionFilter, setRegionFilter] = useState('');
  const [data, setData] = useState(null);
  const [regions, setRegions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [scope, setScope] = useScope();          // supervisors: their regions unless they pick All farms

  const load = async () => {
    setLoading(true);
    try {
      if (view === 'monthly') {
        const res = await reportAPI.monthly(year, month, scope);
        setData(res.data);
      } else if (view === 'tilldate') {
        const res = await reportAPI.tillDate(scope);
        setData(res.data);
      } else if (view === 'region') {
        const res = await reportAPI.region(regionFilter, scope);
        setData(res.data);
        if (res.data.regions) setRegions(res.data.regions);
      }
    } catch (err) {
      console.error('Report error:', err);
      setData(null);
    }
    setLoading(false);
  };

  useLoader(() => load(), [view, year, month, regionFilter, scope]);

  const fmt = (n) => n != null ? Number(n).toLocaleString('en-IN') : '—';
  const fmtDec = (n) => n != null ? Number(n).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '—';

  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  const handleExport = async () => {
    if (view !== 'monthly') return;
    try {
      const token = localStorage.getItem('access_token');
      const response = await fetch(`${import.meta.env.VITE_API_URL || '/api'}/reports/monthly/export/?year=${year}&month=${month}${scope ? `&scope=${scope}` : ''}`, {
        headers: { 'Authorization': `Bearer ${token}` },
      });
      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `report_${year}_${String(month).padStart(2, '0')}.xlsx`;
      a.click();
      window.URL.revokeObjectURL(url);
    } catch { alert('Export failed'); }
  };

  const mortCls = (p) => `r num ${p > 5 ? 'tone-danger' : ''}`;

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Reports</h1>
          {data && view === 'monthly' && <p className="farm-meta">{data.month_name} {data.year} · {data.flocks_count} flock{data.flocks_count === 1 ? '' : 's'} sold</p>}
        </div>
        <div className="header-actions">
          <ScopeSwitch info={data} onChange={setScope} />
          {view === 'monthly' && <button className="btn btn-secondary" onClick={handleExport}>Export Excel</button>}
        </div>
      </div>

      <div className="filter-row">
        <span className="seg" role="group" aria-label="Report">
          {VIEWS.map(([k, label]) => (
            <button key={k} type="button" className={`seg-btn ${view === k ? 'on' : ''}`} aria-pressed={view === k} onClick={() => setView(k)}>{label}</button>
          ))}
        </span>
        <span className="head-spacer" />
        {view === 'monthly' && (
          <>
            <select className="filter-select" aria-label="Month" value={month} onChange={e => setMonth(parseInt(e.target.value))}>
              {months.map((m, i) => <option key={i} value={i + 1}>{m}</option>)}
            </select>
            <select className="filter-select" aria-label="Year" value={year} onChange={e => setYear(parseInt(e.target.value))}>
              {[2024, 2025, 2026, 2027].map(y => <option key={y} value={y}>{y}</option>)}
            </select>
          </>
        )}
        {view === 'region' && regions.length > 0 && (
          <select className="filter-select" aria-label="Region" value={regionFilter} onChange={e => setRegionFilter(e.target.value)}>
            <option value="">All regions</option>
            {regions.map(r => <option key={r} value={r}>{r}</option>)}
          </select>
        )}
      </div>

      {loading ? <ReportSkeleton /> : !data ? (
        <Panel label="Report"><p className="panel-body muted">No data available.</p></Panel>
      ) : (
        <>
          {view === 'monthly' && (
            <Panel title={`Flocks sold in ${data.month_name} ${data.year}`}>
              {data.flocks && data.flocks.length > 0 ? (
                <div className="table-wrapper">
                  <table className="data-table cards-on-phone">
                    <thead>
                      <tr>
                        <th>Farm</th><th>Region</th><th>Placed</th><th className="r">Chicks</th>
                        <th className="r">Age</th><th className="r">Mort %</th><th className="r">Sold</th><th className="r">Weight kg</th><th className="r">Avg wt</th>
                        <th className="r">Feed kg</th><th className="r">FCR</th>{isAdmin && <th className="r">Cost/kg</th>}
                      </tr>
                    </thead>
                    <tbody>
                      {data.flocks.map((f, i) => (
                        <tr key={i}>
                          <td className="cell-main"><span className="cell-title">{f.farm_name}</span> <span className="muted">{f.farm_code}</span>
                            <div className="cell-sub">{f.owner}</div></td>
                          <td data-label="Region">{f.region || '—'}</td>
                          <td data-label="Placed">{fmtDate(f.placement_date)}</td>
                          <td data-label="Chicks" className="r num">{fmt(f.chick_count)}</td>
                          <td data-label="Age" className="r num">{f.age_days}d</td>
                          <td data-label="Mort %" className={mortCls(f.mortality_pct)}>{f.mortality_pct}%</td>
                          <td data-label="Sold" className="r num">{fmt(f.total_sold_birds)}</td>
                          <td data-label="Weight kg" className="r num">{fmtDec(f.total_sold_weight_kg)}</td>
                          <td data-label="Avg wt" className="r num">{f.avg_bird_weight_kg ? `${f.avg_bird_weight_kg} kg` : '—'}</td>
                          <td data-label="Feed kg" className="r num">{fmt(f.total_feed_kg)}</td>
                          <td data-label="FCR" className="r num">{f.fcr ?? '—'}</td>
                          {isAdmin && <td data-label="Cost/kg" className="r num">
                            {f.cost_per_kg_production ? <Chip tone={f.cost_per_kg_production > 95 ? 'danger' : 'ok'}>₹{fmtDec(f.cost_per_kg_production)}</Chip> : '—'}
                          </td>}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <p className="panel-body muted">No flocks sold in {data.month_name} {data.year}.</p>}
            </Panel>
          )}

          {view === 'tilldate' && (
            <>
              <div className="stats-grid tiles">
                <StatTile label="Birds Placed" value={fmt(data.total_birds_placed)} />
                <StatTile label="Mortality" value={fmt(data.total_mortality)} note={`${data.mortality_percentage}% of placed`}
                          tone={data.mortality_percentage > 5 ? 'danger' : undefined} />
                <StatTile label="Live Birds" value={fmt(data.total_live_birds)} />
                <StatTile label="Birds Sold" value={fmt(data.total_sold_birds)} />
                <StatTile label="Weight Sold" value={fmtDec(data.total_sold_weight_kg)} unit="kg" />
                <StatTile label="Total Feed" value={fmt(data.total_feed_kg)} unit="kg" note={`${fmt(data.total_feed_bags)} bags`} />
                <StatTile label="FCR" value={data.fcr ?? '—'} />
              </div>
              {isAdmin && (
                <div className="stats-grid tiles">
                  <StatTile label="Feed Cost" value={`₹${fmt(data.total_feed_cost)}`} />
                  <StatTile label="Cost per kg" value={data.cost_per_kg_production ? `₹${fmtDec(data.cost_per_kg_production)}` : '—'} />
                  <StatTile label="Sale Amount" value={`₹${fmt(data.total_sale_amount)}`} />
                </div>
              )}
            </>
          )}

          {view === 'region' && (
            <Panel title="By region" actions={<span className="muted small">closed flocks</span>}>
              {data.data && data.data.length > 0 ? (
                <div className="table-wrapper">
                  <table className="data-table cards-on-phone">
                    <thead>
                      <tr><th>Region</th><th className="r">Farms</th><th className="r">Batches</th><th className="r">Placed</th><th className="r">Mort %</th>
                        <th className="r">Sold</th><th className="r">Weight kg</th><th className="r">Feed kg</th><th className="r">FCR</th></tr>
                    </thead>
                    <tbody>
                      {data.data.map((r, i) => (
                        <tr key={i}>
                          <td className="cell-main"><strong className="cell-title">{r.region}</strong></td>
                          <td data-label="Farms" className="r num">{r.farms}</td>
                          <td data-label="Batches" className="r num">{r.batches}</td>
                          <td data-label="Placed" className="r num">{fmt(r.total_placed)}</td>
                          <td data-label="Mort %" className={mortCls(r.mortality_pct)}>{r.mortality_pct}%</td>
                          <td data-label="Sold" className="r num">{fmt(r.total_sold_birds)}</td>
                          <td data-label="Weight kg" className="r num">{fmtDec(r.total_sold_weight)}</td>
                          <td data-label="Feed kg" className="r num">{fmt(r.total_feed_kg)}</td>
                          <td data-label="FCR" className="r num">{r.fcr ?? '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <p className="panel-body muted">No closed flocks{regionFilter ? ` in ${regionFilter}` : ''}.</p>}
            </Panel>
          )}
        </>
      )}
    </div>
  );
}
