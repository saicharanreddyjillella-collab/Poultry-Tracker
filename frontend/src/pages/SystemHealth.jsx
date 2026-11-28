import { useEffect, useState } from 'react';
import { Chip, Panel } from '../components/ui';
import { Link } from 'react-router-dom';
import { featureAPI, getErrorMessage } from '../api/client';
import '../styles/insights.css';

const ICON = { ok: '✓', warn: '!', error: '✕', info: 'i' };
const TEXT = { ok: 'All good', warn: 'Needs a look', error: 'Needs action' };
const when = (iso) => (iso ? new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '—');

/** Admin: is everything working? Backups, errors, missing entries, weather, features, who is active. */
export default function SystemHealth() {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const load = () => featureAPI.health().then(r => { setData(r.data); setError(''); })
    .catch(err => setError(getErrorMessage(err)));
  useEffect(() => { load(); }, []);

  return (
    <div className="page">
      <div className="page-header">
        <h1>System Health</h1>
        <div className="header-actions">
          <button className="btn btn-secondary" onClick={load}>Refresh</button>
          <Link to="/settings" className="btn btn-secondary">← Settings</Link>
        </div>
      </div>
      {error && <div className="alert-banner alert-banner-danger">{error}</div>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && (
        <>
          <div className={`health-overall health-${data.overall}`} role="status">
            {TEXT[data.overall]} · checked {when(data.as_of)} · {data.counts.farms} farms, {data.counts.active_flocks} active
            flocks, {data.counts.users} users
          </div>
          <div className="health-checks">
            {data.checks.map(c => (
              <div key={c.key} className={`health-check health-${c.status}`} data-check={c.key}>
                <span className="health-icon" aria-hidden="true">{ICON[c.status]}</span>
                <div><strong>{c.label}</strong><p>{c.detail}</p></div>
              </div>
            ))}
          </div>

          <Panel title="Recent errors" actions={<span className="muted small">{data.recent_errors.length || 'none'}</span>}>
            {data.recent_errors.length === 0 ? <p className="panel-body muted">No errors recorded.</p> : (
              <div className="table-wrapper">
                <table className="data-table cards-on-phone">
                  <thead><tr><th>When</th><th>Where</th><th>What</th></tr></thead>
                  <tbody>
                    {data.recent_errors.map(e => (
                      <tr key={e.id}>
                        <td className="cell-main nowrap">{when(e.timestamp)}</td>
                        <td data-label="Where">{e.source === 'screen' ? 'Screen' : 'Server'}{e.path ? <span className="cell-sub">{e.path}</span> : null}</td>
                        <td data-label="What" className="cell-wide break-word">{e.message}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>

          <Panel title="Who is active">
            <div className="table-wrapper">
              <table className="data-table cards-on-phone">
                <thead><tr><th>User</th><th>Role</th><th>Last sign-in</th><th>Last change</th><th className="r">Changes (7 days)</th></tr></thead>
                <tbody>
                  {data.users.map(u => (
                    <tr key={u.id}>
                      <td className="cell-main"><strong className="cell-title">{u.name}</strong> <span className="muted">{u.username}</span></td>
                      <td className="cell-action"><Chip>{u.role}</Chip></td>
                      <td data-label="Last sign-in">{when(u.last_login)}</td>
                      <td data-label="Last change">{when(u.last_change)}</td>
                      <td data-label="Changes (7 days)" className="r num">{u.changes_7d}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </>
      )}
    </div>
  );
}
