import { FlockDetailSkeleton } from '../components/Skeletons';
import UnsavedPrompt from '../components/UnsavedPrompt';
import { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import { farmAPI, flockAPI, authAPI, hatcheryAPI, getErrorMessage } from '../api/client';
import { useAuth } from '../context/AuthContext';
import useFeedTypes from '../utils/useFeedTypes';
import FeedBadge from '../components/FeedBadge';
import { Chip, Panel, StatTile } from '../components/ui';
import { fmtDate } from '../utils/format';
import DocumentsSection from '../components/DocumentsSection';
import FarmPerformanceHistory from '../components/FarmPerformanceHistory';
import { todayISO } from '../utils/dates';
import useLoader from '../utils/useLoader';

export default function FarmDetail() {
  const { id } = useParams();
  const { canEditFarm, canManageFarm, isAdmin } = useAuth();
  const feedTypes = useFeedTypes();
  const [farm, setFarm] = useState(null);
  const [cumulative, setCumulative] = useState(null);
  const [supervisors, setSupervisors] = useState([]);
  const [showFlockForm, setShowFlockForm] = useState(false);
  const [showDetails, setShowDetails] = useState(false);
  const EMPTY_FLOCK = { placement_date: '', chick_count: '', supervisor: '', hatchery: '', doa_count: '', chick_weight_g: '' };
  const [flockForm, setFlockForm] = useState(EMPTY_FLOCK);
  const [hatcheries, setHatcheries] = useState([]);
  const [loadError, setLoadError] = useState('');

  const load = async () => {
    let farmRes;
    try {
      farmRes = await farmAPI.get(id);
    } catch (err) {
      setLoadError(err.response?.status === 404
        ? 'Farm not found — it may have been deleted, or it is outside your regions.'
        : getErrorMessage(err));
      return;
    }
    setFarm(farmRes.data);
    try {
      const cumRes = await farmAPI.cumulative(id);
      setCumulative(cumRes.data);
    } catch { setCumulative(null); }
    if (isAdmin) {   // the user list is admin-only
      try {
        const usersRes = await authAPI.listUsers();
        setSupervisors(usersRes.data.filter(u => u.role === 'supervisor'));
      } catch { /* ignore */ }
    }
  };

  useLoader(() => load(), [id]);
  useEffect(() => { hatcheryAPI.list().then(r => setHatcheries(r.data.filter(h => h.active))).catch(() => {}); }, []);

  const handleCreateFlock = async (e) => {
    e.preventDefault();
    try {
      await flockAPI.create({
        farm: id,
        placement_date: flockForm.placement_date,
        chick_count: parseInt(flockForm.chick_count),
        supervisor: flockForm.supervisor || null,
        hatchery: flockForm.hatchery || null,
        doa_count: parseInt(flockForm.doa_count) || 0,
        chick_weight_g: flockForm.chick_weight_g || null,
      });
      setShowFlockForm(false);
      setFlockForm(EMPTY_FLOCK);
      load();
    } catch (err) {
      alert(getErrorMessage(err));
    }
  };

  if (loadError) return (
    <div className="page">
      <div className="error-msg" role="alert" style={{ marginBottom: '1rem' }}>{loadError}</div>
      <Link to="/farms" className="btn btn-primary">Back to Farms</Link>
    </div>
  );
  if (!farm) return <FlockDetailSkeleton />;

  const fmt = (n) => n != null ? Number(n).toLocaleString('en-IN') : '—';
  const fmtDec = (n) => n != null ? Number(n).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '—';

  const activeFlocks = farm.active_flocks || [];
  const closedFlocks = farm.closed_flocks || [];

  return (
    <div className="page">
      <UnsavedPrompt when={showFlockForm} message="You have an unsaved flock placement form. Discard?" />
      {/* HEADER */}
      <div className="page-header">
        <div>
          <Link to="/farms" className="back-link">&larr; All Farms</Link>
          <h1>{farm.name} <span className="muted h1-sub">{farm.farm_code}</span></h1>
          <p className="farm-meta">{farm.owner_name} &middot; {farm.region} &middot; {farm.shed_type}{farm.supervisor_names && <> &middot; Supervisor: {farm.supervisor_names}</>}</p>
        </div>
        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
          <button className="btn btn-secondary" onClick={() => setShowDetails(!showDetails)}>
            {showDetails ? 'Hide' : 'Farm'} Details
          </button>
          {canManageFarm(farm.id) && <Link to={`/farms/${id}/edit`} className="btn btn-secondary">Edit</Link>}
          <button className="btn btn-primary" onClick={() => setShowFlockForm(!showFlockForm)}>+ New Flock</button>
        </div>
      </div>

      {/* FARM DETAILS TILE */}
      {showDetails && (
        <div className="farm-details-tile">
          <h3>Farm Details</h3>
          <div className="farm-details-grid">
            <div><span className="detail-label">Farm Code</span><span className="detail-value">{farm.farm_code}</span></div>
            <div><span className="detail-label">Owner</span><span className="detail-value">{farm.owner_name}</span></div>
            <div><span className="detail-label">Shed Type</span><span className="detail-value"><span className={`shed-badge shed-badge-${(farm.shed_type || 'open').toLowerCase()}`}>{farm.shed_type === 'EC' ? 'EC' : 'Open'}</span></span></div>
            <div><span className="detail-label">Region</span><span className="detail-value">{farm.region || '—'}</span></div>
            <div><span className="detail-label">Location</span><span className="detail-value">{farm.location || '—'}</span></div>
            <div><span className="detail-label">Capacity</span><span className="detail-value">{farm.capacity?.toLocaleString()} birds</span></div>
            <div><span className="detail-label">Placement Range</span><span className="detail-value">{Math.floor(farm.capacity * 0.95).toLocaleString()} — {Math.floor(farm.capacity * 1.05).toLocaleString()}</span></div>
            <div><span className="detail-label">Total Batches</span><span className="detail-value">{activeFlocks.length + closedFlocks.length}</span></div>
            <div><span className="detail-label">Active</span><span className="detail-value">{activeFlocks.length}</span></div>
            <div><span className="detail-label">Completed</span><span className="detail-value">{closedFlocks.length}</span></div>
          </div>
        </div>
      )}

      {/* NEW FLOCK FORM */}
      {showFlockForm && (() => {
        const activeChicks = (farm.active_flocks || []).reduce((sum, f) => sum + f.chick_count, 0);
        const remaining = farm.capacity - activeChicks;
        return (
          <form onSubmit={handleCreateFlock} className="form-card" style={{ marginBottom: '1.5rem' }}>
            <h3>Place New Flock</h3>
            {activeChicks > 0 && <p className="farm-meta" style={{ marginBottom: '0.75rem' }}>Active flocks: {activeChicks.toLocaleString()} chicks — Remaining capacity: {remaining.toLocaleString()}</p>}
            <div className="form-row">
              <div className="form-group">
                <label>Placement Date *</label>
                <input type="date" value={flockForm.placement_date} onChange={e => setFlockForm({ ...flockForm, placement_date: e.target.value })} required max={todayISO()} />
              </div>
              <div className="form-group">
                <label>Chicks Placed *</label>
                <input type="text" inputMode="numeric" pattern="[0-9]*" value={flockForm.chick_count} onChange={e => setFlockForm({ ...flockForm, chick_count: e.target.value })} required />
                <small className="field-hint">Farm capacity: {farm.capacity?.toLocaleString()} | Available: {remaining.toLocaleString()}</small>
              </div>
              <div className="form-group">
                <label>Supervisor</label>
                <select value={flockForm.supervisor} onChange={e => setFlockForm({ ...flockForm, supervisor: e.target.value })}>
                  <option value="">Select supervisor...</option>
                  {supervisors.map(s => (
                    <option key={s.id} value={s.id}>{s.first_name} {s.last_name} ({s.username})</option>
                  ))}
                </select>
              </div>
            </div>
            <div className="form-row">
              <div className="form-group">
                <label>Hatchery</label>
                <select value={flockForm.hatchery} onChange={e => setFlockForm({ ...flockForm, hatchery: e.target.value })}>
                  <option value="">Select hatchery...</option>
                  {hatcheries.map(h => <option key={h.id} value={h.id}>{h.name}</option>)}
                </select>
                <small className="field-hint">Where the chicks came from</small>
              </div>
              <div className="form-group">
                <label>Dead on Arrival</label>
                <input type="text" inputMode="numeric" pattern="[0-9]*" value={flockForm.doa_count} placeholder="0" onChange={e => setFlockForm({ ...flockForm, doa_count: e.target.value })} />
                <small className="field-hint">Chicks dead in the boxes (not deducted from chicks placed)</small>
              </div>
              <div className="form-group">
                <label>Avg Chick Weight (g)</label>
                <input type="text" inputMode="decimal" value={flockForm.chick_weight_g} placeholder="e.g. 40" onChange={e => setFlockForm({ ...flockForm, chick_weight_g: e.target.value })} />
                <small className="field-hint">Weigh one box ÷ chicks in it</small>
              </div>
            </div>
            <div className="form-actions">
              <button type="button" className="btn btn-secondary" onClick={() => setShowFlockForm(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Place Flock</button>
            </div>
          </form>
        );
      })()}

      {/* CURRENT FLOCK (active) */}
      {activeFlocks.length > 0 ? activeFlocks.map(flock => (
        <Panel key={flock.id} className="farm-block"
               title={<>Current flock <Chip tone={flock.live_birds > 0 ? 'ok' : 'info'}>{flock.live_birds > 0 ? `Active · day ${flock.age_days}` : 'Sold out · bill due'}</Chip></>}
               id={`flock-${flock.id}`}
               actions={<Link to={`/flocks/${flock.id}`} className="btn btn-primary btn-sm">Open flock →</Link>}>
          <div className="panel-body">
            <p className="farm-meta">Placed {fmtDate(flock.placement_date)} · {flock.chick_count.toLocaleString()} chicks{flock.supervisor_name && <> · {flock.supervisor_name}</>}</p>
            <div className="stats-grid tiles tiles-4">
              <StatTile label="Live birds" value={flock.live_birds.toLocaleString()} />
              <StatTile label="Mortality" value={`${flock.mortality_percentage}%`} tone={flock.mortality_percentage > 5 ? 'danger' : undefined}
                        note={flock.mortality_percentage > 5 ? 'Above 5%' : undefined} />
              <StatTile label="Feed used" value={parseFloat(flock.total_feed_kg).toLocaleString()} unit="kg" />
              <StatTile label="FCR" value={flock.fcr ?? '—'} />
            </div>
            {flock.flock_feed_stock && (
              <p className="flock-stock-line"><span className="muted">Feed on farm:</span>{' '}
                {Object.entries(flock.flock_feed_stock.by_type || {}).map(([k, v]) => <FeedBadge key={k} type={k}>{feedTypes.code(k)} {v}</FeedBadge>)}
                {' '}<strong className="num">{flock.flock_feed_stock.total} bags</strong>
              </p>
            )}
          </div>
        </Panel>
      )) : (
        <Panel title="Current flock" className="farm-block">
          <p className="panel-body muted">No active flock. Use “+ New Flock” to place one.</p>
        </Panel>
      )}

      {/* CUMULATIVE — all closed flocks */}
      {cumulative && cumulative.closed_flock_count > 0 && (
        <>
          <h2 className="section-h">All completed batches ({cumulative.closed_flock_count})</h2>
          <div className="stats-grid stats-grid-wide" style={{ marginBottom: '1.5rem' }}>
            <div className="stat-card stat-highlight">
              <span className="stat-label">Birds Placed</span>
              <span className="stat-value">{fmt(cumulative.total_birds_placed)}</span>
            </div>
            <div className="stat-card stat-alert">
              <span className="stat-label">Mortality</span>
              <span className="stat-value">{fmt(cumulative.total_mortality)} <small>({cumulative.mortality_pct}%)</small></span>
            </div>
            <div className="stat-card stat-success">
              <span className="stat-label">Sold (Birds)</span>
              <span className="stat-value">{fmt(cumulative.total_sold_birds)}</span>
            </div>
            <div className="stat-card stat-success">
              <span className="stat-label">Sold (kg)</span>
              <span className="stat-value">{fmtDec(cumulative.total_sold_weight_kg)} kg</span>
            </div>
            <div className="stat-card">
              <span className="stat-label">Avg Bird Wt</span>
              <span className="stat-value">{cumulative.avg_bird_weight_kg ?? '—'} kg</span>
            </div>
            {isAdmin && <div className="stat-card stat-success">
              <span className="stat-label">Sale Amount</span>
              <span className="stat-value">₹{fmtDec(cumulative.total_sale_amount)}</span>
            </div>}
            <div className="stat-card">
              <span className="stat-label">Feed</span>
              <span className="stat-value">{fmtDec(cumulative.total_feed_kg)} kg</span>
              <span className="stat-sub">{cumulative.total_feed_bags} bags</span>
            </div>
            <div className="stat-card stat-info">
              <span className="stat-label">FCR</span>
              <span className="stat-value">{cumulative.fcr ?? '—'}</span>
            </div>
            {isAdmin && <div className="stat-card stat-info">
              <span className="stat-label">Feed Cost / kg</span>
              <span className="stat-value">{cumulative.cost_per_kg_production != null ? `₹${fmtDec(cumulative.cost_per_kg_production)}` : '—'}</span>
            </div>}
          </div>
        </>
      )}

      {/* PREVIOUS FLOCKS (closed) */}
      {closedFlocks.length > 0 && (
        <Panel title={`Previous batches (${closedFlocks.length})`} className="farm-block">
          <div className="table-wrapper">
            <table className="data-table cards-on-phone">
              <thead><tr><th>Placed</th><th className="r">Chicks</th><th className="r">Sold</th><th className="r">Weight (kg)</th><th className="r">Mort %</th><th className="r">FCR</th><th></th></tr></thead>
              <tbody>
                {closedFlocks.map(flock => (
                  <tr key={flock.id}>
                    <td className="cell-main"><Link to={`/flocks/${flock.id}`} className="cell-title">{fmtDate(flock.placement_date)}</Link> <span className="muted">{flock.age_days} days</span></td>
                    <td data-label="Chicks" className="r num">{flock.chick_count.toLocaleString()}</td>
                    <td data-label="Sold" className="r num">{flock.total_sold_birds.toLocaleString()}</td>
                    <td data-label="Weight (kg)" className="r num">{parseFloat(flock.total_sold_weight_kg).toLocaleString()}</td>
                    <td data-label="Mort %" className={`r num ${flock.mortality_percentage > 5 ? 'tone-danger' : ''}`}>{flock.mortality_percentage}</td>
                    <td data-label="FCR" className="r num">{flock.fcr ?? '—'}</td>
                    <td className="row-actions"><Link to={`/flocks/${flock.id}/bill`} className="btn btn-secondary btn-sm">Bill</Link></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}

      <FarmPerformanceHistory farmId={farm.id} />
      <DocumentsSection farmId={farm.id} canEdit={canEditFarm(farm.id)} />
    </div>
  );
}
