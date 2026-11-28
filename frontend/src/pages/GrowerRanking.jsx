import { Fragment, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { insightsAPI, getErrorMessage } from '../api/client';
import { Chip, Panel } from '../components/ui';
import { fmtDate } from '../utils/format';
import FeatureOff from '../components/FeatureOff';
import { useFeatures } from '../utils/features';
import '../styles/insights.css';

const n = (v) => Number(v || 0).toLocaleString('en-IN');
const scoreTone = (s) => (s >= 67 ? 'ok' : s >= 34 ? 'warn' : 'danger');

export default function GrowerRanking() {
  const { loaded, isOn } = useFeatures();
  if (loaded && !isOn('placement_planner')) return <FeatureOff name="Who Gets the Next Chicks" />;
  return <GrowerRankingPage />;
}

/** Admin: growers ranked on settled flocks, and a plan for placing the next chicks. */
function GrowerRankingPage() {
  const [form, setForm] = useState({ chicks: '', rest_days: '14', region: '' });
  const [query, setQuery] = useState({ rest_days: 14 });
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(null);

  useEffect(() => {
    insightsAPI.growerRanking(query).then(r => { setData(r.data); setError(''); })
      .catch(err => setError(getErrorMessage(err)));
  }, [query]);

  const submit = (e) => {
    e.preventDefault();
    const q = { rest_days: form.rest_days || 14 };
    if (form.chicks) q.chicks = form.chicks;
    if (form.region) q.region = form.region;
    setQuery(q);
  };

  const avail = (g) => (g.available ? <Chip tone="ok">Free</Chip> : <span className="muted small">{g.availability}</span>);

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Who Gets the Next Chicks</h1>
          <p className="farm-meta">Growers ranked on their last {data?.max_cycles ?? 4} settled flocks (2 years): feed efficiency
            45%, mortality 35%, consistency 20% — compared with your other growers, so 100 is the best.</p>
        </div>
        <Link to="/insights" className="btn btn-secondary">← Insights</Link>
      </div>

      <Panel title="Plan a placement">
        <form className="loc-row inline-form" onSubmit={submit}>
          <div className="form-group"><label>Chicks available</label>
            <input value={form.chicks} inputMode="numeric" placeholder="e.g. 30000" onChange={e => setForm({ ...form, chicks: e.target.value })} /></div>
          <div className="form-group"><label>Rest days after a flock</label>
            <input value={form.rest_days} inputMode="numeric" onChange={e => setForm({ ...form, rest_days: e.target.value })} /></div>
          <div className="form-group"><label>Region</label>
            <select value={form.region} onChange={e => setForm({ ...form, region: e.target.value })}>
              <option value="">All regions</option>
              {(data?.regions || []).map(r => <option key={r} value={r}>{r}</option>)}
            </select></div>
          <button type="submit" className="btn btn-primary">Plan</button>
        </form>
      </Panel>

      {error && <div className="alert-banner alert-banner-danger">{error}</div>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && (
        <>
          {data.plan && (
            <Panel title="Placement plan" className="placement-plan">
              {data.plan.rows.length === 0 ? (
                <p className="panel-body tone-warn">No free farm can take these chicks
                  (farms need no running flock, {data.rest_days}+ rest days, and a capacity the chicks fill within ±5%).</p>
              ) : (
                <>
                  <div className="table-wrapper">
                    <table className="data-table cards-on-phone">
                      <thead><tr><th>Farm</th><th>Region</th><th className="r">Score</th><th className="r">Capacity</th><th className="r">Chicks</th></tr></thead>
                      <tbody>
                        {data.plan.rows.map((p, i) => (
                          <tr key={p.farm_id}>
                            <td className="cell-main"><span className="muted">{i + 1}.</span> <Link to={`/farms/${p.farm_id}`} className="cell-title">{p.farm_name}</Link></td>
                            <td data-label="Region">{p.region}</td>
                            <td data-label="Score" className="r">{p.score == null ? <Chip>new</Chip> : <Chip tone={scoreTone(p.score)}>{p.score}</Chip>}</td>
                            <td data-label="Capacity" className="r num">{n(p.capacity)}</td>
                            <td data-label="Chicks" className="r num"><strong>{n(p.chicks)}</strong></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <p className="plan-total panel-foot">Placed {n(data.plan.allocated)} chicks{data.plan.left_over ? <> · <strong>{n(data.plan.left_over)} left over</strong> (no free farm they fit)</> : ''}.</p>
                </>
              )}
            </Panel>
          )}

          <Panel title="Ranking" actions={<span className="muted small">tap a grower for its flocks</span>}>
            {data.growers.length === 0 ? <p className="panel-body muted">No settled flocks in the last 2 years yet.</p> : (
              <div className="table-wrapper">
                <table className="data-table cards-on-phone">
                  <thead><tr><th>Grower</th><th className="r">Score</th><th className="r">FCR</th><th className="r">Mortality</th><th className="r">FCR spread</th><th className="r">Cycles</th><th>Next chicks?</th></tr></thead>
                  <tbody>
                    {data.growers.map(g => (
                      <Fragment key={g.farm_id}>
                        <tr className="grower-row row-toggle" aria-expanded={open === g.farm_id} onClick={() => setOpen(open === g.farm_id ? null : g.farm_id)}>
                          <td className="cell-main"><span className="muted">{g.rank}.</span> <strong className="cell-title">{g.farm_name}</strong>
                            <div className="cell-sub">{g.owner_name} · {g.region} · <span className="toggle-hint">{open === g.farm_id ? '▾ hide' : '▸ cycles'}</span></div></td>
                          <td data-label="Score" className="r"><Chip tone={scoreTone(g.score)}>{g.score}</Chip></td>
                          <td data-label="FCR" className="r num">{g.avg_fcr}</td>
                          <td data-label="Mortality" className="r num">{g.avg_mortality_pct}%</td>
                          <td data-label="FCR spread" className="r num">{g.fcr_spread ?? '—'}</td>
                          <td data-label="Cycles" className="r num">{g.cycle_count}</td>
                          <td data-label="Next chicks?" className="cell-wide">{avail(g)}</td>
                        </tr>
                        {open === g.farm_id && (
                          <tr><td colSpan={7} className="cell-detail">
                            <p>Score parts (vs your other growers): feed efficiency {g.parts.fcr},
                              mortality {g.parts.mortality}, consistency {g.parts.consistency}.</p>
                            <div className="table-wrapper">
                              <table className="data-table">
                                <thead><tr><th>Settled</th><th>Placed</th><th className="r">FCR</th><th className="r">Mortality</th><th className="r">Avg weight</th><th className="r">Age</th></tr></thead>
                                <tbody>
                                  {g.cycles.map(c => (
                                    <tr key={c.flock_id}><td>{fmtDate(c.closed)}</td><td>{fmtDate(c.placement_date)}</td><td className="r num">{c.fcr}</td>
                                      <td className="r num">{c.mortality_pct}%</td><td className="r num">{c.avg_weight_kg ? `${c.avg_weight_kg} kg` : '—'}</td><td className="r num">{c.age_days}d</td></tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          </td></tr>
                        )}
                      </Fragment>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>

          {data.new_growers.length > 0 && (
            <Panel title="New growers" actions={<span className="muted small">no settled flock yet</span>}>
              <div className="table-wrapper">
                <table className="data-table cards-on-phone">
                  <thead><tr><th>Farm</th><th>Region</th><th className="r">Capacity</th><th>Next chicks?</th></tr></thead>
                  <tbody>
                    {data.new_growers.map(g => (
                      <tr key={g.farm_id}>
                        <td className="cell-main"><span className="cell-title">{g.farm_name}</span></td>
                        <td data-label="Region">{g.region}</td>
                        <td data-label="Capacity" className="r num">{n(g.capacity)}</td>
                        <td data-label="Next chicks?" className="cell-wide">{avail(g)}</td>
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
