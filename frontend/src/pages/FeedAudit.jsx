import { useEffect, useMemo, useState } from 'react';
import { Chip, Panel, StatTile } from '../components/ui';
import { Link } from 'react-router-dom';
import { insightsAPI, getErrorMessage } from '../api/client';
import { GapText } from '../components/BagCountSection';
import FeatureOff from '../components/FeatureOff';
import { useFeatures } from '../utils/features';
import { fmtDate } from '../utils/format';
import '../styles/insights.css';

const SEV_TONE = { high: 'danger', medium: 'warn', low: undefined };
const rupees = (n) => `₹${Number(n || 0).toLocaleString('en-IN')}`;

/** Admin: where feed may be leaking — bag counts vs paper, feeding vs the age standard. */
export default function FeedAudit() {
  const { loaded, isOn } = useFeatures();
  if (loaded && !isOn('feed_audit')) return <FeatureOff name="Feed Audit" />;
  return <FeedAuditPage />;
}

function FeedAuditPage() {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [region, setRegion] = useState('');
  const [problemsOnly, setProblemsOnly] = useState(true);

  useEffect(() => {
    insightsAPI.feedAudit().then(r => setData(r.data)).catch(err => setError(getErrorMessage(err)));
  }, []);

  const regions = useMemo(() => [...new Set((data?.rows || []).map(r => r.region).filter(Boolean))].sort(), [data]);
  const rows = (data?.rows || []).filter(r =>
    (!region || r.region === region) && (!problemsOnly || r.severity === 'high' || r.severity === 'medium'));

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Feed Audit</h1>
          <p className="farm-meta">Where feed may be leaving the farm: bag counts against paper stock, feed against the age
            standard, and feed left at close. Active flocks and flocks closed in the last 45 days.</p>
        </div>
        <Link to="/insights" className="btn btn-secondary">← Insights</Link>
      </div>
      {error && <div className="alert-banner alert-banner-danger">{error}</div>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && (
        <>
          <div className="stats-grid tiles">
            <StatTile label="Flocks checked" value={data.summary.flocks_checked} />
            <StatTile label="Need a look" value={data.summary.flagged} tone={data.summary.flagged ? 'warn' : 'ok'}
                      note={data.summary.high ? `${data.summary.high} serious` : 'None serious'} />
            <StatTile label="Feed value at risk" value={rupees(data.summary.value_at_risk)} note={`at ${rupees(data.feed_cost_per_kg)}/kg`} />
            <StatTile label="Bag counts due" value={data.summary.counts_due} tone={data.summary.counts_due ? 'warn' : undefined}
                      note={data.summary.counts_due ? 'no count in 7 days' : 'All counted'} />
          </div>

          <Panel title="Flocks" actions={<>
            <select className="filter-select" aria-label="Region" value={region} onChange={e => setRegion(e.target.value)}>
              <option value="">All regions</option>
              {regions.map(r => <option key={r} value={r}>{r}</option>)}
            </select>
            <label className="check-inline">
              <input type="checkbox" checked={problemsOnly} onChange={e => setProblemsOnly(e.target.checked)} />
              Problems only
            </label>
          </>}>
            {rows.length === 0 ? (
              <p className="panel-body muted">{problemsOnly ? 'No feed problems found.' : 'No flocks to show.'}</p>
            ) : (
              <div className="table-wrapper">
                <table className="data-table cards-on-phone">
                  <thead>
                    <tr><th>Farm</th><th>Region</th><th className="r">Age</th><th>Last count</th><th>What we found</th><th className="r">At risk</th></tr>
                  </thead>
                  <tbody>
                    {rows.map(r => (
                      <tr key={r.flock_id}>
                        <td className="cell-main">
                          <Link to={`/flocks/${r.flock_id}`} className="cell-title">{r.farm_name}</Link> <span className="muted">{r.farm_code}</span>
                          {r.status === 'closed' && <div className="cell-sub">closed</div>}
                        </td>
                        <td data-label="Region">{r.region || '—'}</td>
                        <td data-label="Age" className="r num">{r.age_days}d</td>
                        <td data-label="Last count">{r.last_count ? <span>{fmtDate(r.last_count.date)} · <GapText gap={r.last_count.gap_bags} /></span> : <span className="muted">none</span>}</td>
                        <td data-label="What we found" className="cell-wide">
                          {r.flags.length === 0 ? <Chip tone="ok">OK</Chip> : (
                            <ul className="flag-list">
                              {r.flags.map(f => (
                                <li key={f.code}><Chip tone={SEV_TONE[f.severity]}>{f.severity}</Chip><span>{f.message}</span></li>
                              ))}
                            </ul>
                          )}
                        </td>
                        <td data-label="At risk" className={`r num ${r.value_at_risk ? '' : 'opt-empty'}`}>{r.value_at_risk ? rupees(r.value_at_risk) : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>

          <Panel title="How the checks work">
            <ul className="how-list">
              <li><strong>Bags short</strong> — the supervisor's count is below paper stock (received − recorded as eaten) by 2+ bags and 2%+ of feed received.</li>
              <li><strong>Bags extra</strong> — more bags at the farm than paper says: feeding was recorded that didn't happen.</li>
              <li><strong>Above standard</strong> — recorded feed is over 10% above the Cobb standard for the birds' age and numbers, while birds are under 95% of standard weight (or not weighed).</li>
              <li><strong>Left at close</strong> — paper still showed feed when the flock closed and it was never moved to another flock.</li>
              <li><strong>Count due</strong> — no bag count in the last 7 days (flocks 7+ days old).</li>
            </ul>
          </Panel>
        </>
      )}
    </div>
  );
}
