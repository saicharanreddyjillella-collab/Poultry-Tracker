import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { dashboardAPI, dailyEntryAPI, getErrorMessage } from '../api/client';
import ScopeSwitch from '../components/ScopeSwitch';
import { Chip } from '../components/ui';
import { todayISO } from '../utils/dates';
import useFeedTypes from '../utils/useFeedTypes';
import { useScope } from '../utils/useScope';
import { fmtNum } from '../utils/format';

const blankForm = (feed) => ({ mortality_count: '', cull_count: '', feeds: [{ type: feed || '', bags: '' }],
  water_consumed_liters: '', avg_body_weight_grams: '' });

/** Today's daily entries, made for a phone in the shed: every flock that needs one, due first;
 *  tap a farm, fill a short form, save — the next due farm opens. */
export default function QuickEntry() {
  const [scope, setScope] = useScope();
  const [data, setData] = useState(null);
  const [open, setOpen] = useState(null);           // flock_id being entered
  const [form, setForm] = useState(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [justSaved, setJustSaved] = useState('');
  const feedTypes = useFeedTypes();

  const load = () => dashboardAPI.get(scope).then(r => { setData(r.data); return r.data; }).catch(() => setData({ flock_rows: [] }));
  useEffect(() => { load(); }, [scope]);           // eslint-disable-line react-hooks/exhaustive-deps

  const rows = (data?.flock_rows || []).filter(r => r.live_birds > 0 || r.entry_today);
  const due = rows.filter(r => !r.entry_today && r.age_days >= 1);
  const done = rows.filter(r => r.entry_today);
  const notYet = rows.filter(r => !r.entry_today && r.age_days < 1);

  const start = (r) => {
    setOpen(r.flock_id); setError(''); setJustSaved('');
    setForm(blankForm(r.current_feed_type || feedTypes.active[0]?.key));
  };

  const save = async (e, r) => {
    e.preventDefault();
    setSaving(true); setError('');
    const feed_bags = {};
    for (const f of form.feeds) {
      const n = parseInt(f.bags, 10) || 0;
      if (n > 0 && f.type) feed_bags[f.type] = (feed_bags[f.type] || 0) + n;
    }
    try {
      await dailyEntryAPI.create({
        flock: r.flock_id, date: todayISO(),
        mortality_count: parseInt(form.mortality_count, 10) || 0,
        cull_count: parseInt(form.cull_count, 10) || 0,
        feed_bags,
        water_consumed_liters: form.water_consumed_liters === '' ? 0 : form.water_consumed_liters,
        avg_body_weight_grams: form.avg_body_weight_grams === '' ? null : form.avg_body_weight_grams,
      });
      setJustSaved(r.farm_name);
      const fresh = await load();
      const next = (fresh?.flock_rows || []).find(x => !x.entry_today && x.age_days >= 1 && x.live_birds > 0);
      if (next) start(next); else { setOpen(null); setForm(null); }
      setJustSaved(r.farm_name);
    } catch (err) {
      const d = err.response?.data;
      setError(d && typeof d === 'object' && !d.detail ? Object.values(d).flat().join(' ') : getErrorMessage(err));
    }
    setSaving(false);
  };

  const setFeed = (i, k, v) => setForm({ ...form, feeds: form.feeds.map((f, j) => (j === i ? { ...f, [k]: v } : f)) });
  const stockText = (r, key) => {
    const v = r.feed_stock_by_type?.[key];
    return v == null ? 'none in stock' : `${fmtNum(v)} in stock`;
  };

  const card = (r) => {
    const isOpen = open === r.flock_id;
    return (
      <li key={r.flock_id} className={`qe-card ${isOpen ? 'open' : ''}`}>
        <button type="button" className="qe-head" aria-expanded={isOpen} onClick={() => (isOpen ? setOpen(null) : !r.entry_today && start(r))}>
          <span className="qe-farm"><strong>{r.farm_name}</strong> <span className="muted">{r.farm_code} · Day {r.age_days} · {fmtNum(r.live_birds)} birds</span></span>
          {r.entry_today ? <Chip tone="ok">Done{r.last_entry_by ? ` · ${r.last_entry_by}` : ''}</Chip>
            : r.age_days < 1 ? <Chip>Placed today</Chip>
              : <Chip tone={r.next_action.severity === 'danger' ? 'danger' : 'warn'}>{r.next_action.code === 'entry' ? r.next_action.label : 'Due'}</Chip>}
        </button>
        {isOpen && form && (
          <form className="qe-form" onSubmit={e => save(e, r)} aria-label={`Entry for ${r.farm_name}`}>
            <div className="qe-grid">
              <label>Mortality<input inputMode="numeric" pattern="[0-9]*" value={form.mortality_count} autoFocus
                onChange={e => setForm({ ...form, mortality_count: e.target.value })} placeholder="0" /></label>
              <label>Culls<input inputMode="numeric" pattern="[0-9]*" value={form.cull_count}
                onChange={e => setForm({ ...form, cull_count: e.target.value })} placeholder="0" /></label>
            </div>
            {form.feeds.map((f, i) => (
              <div className="qe-grid" key={i}>
                <label>Feed{form.feeds.length > 1 ? ` ${i + 1}` : ''}
                  <select aria-label={`Feed${form.feeds.length > 1 ? ` ${i + 1}` : ''}`} value={f.type} onChange={e => setFeed(i, 'type', e.target.value)}>
                    {feedTypes.active.map(t => <option key={t.key} value={t.key}>{t.code}</option>)}
                  </select>
                  <small className="muted">{stockText(r, f.type)}</small>
                </label>
                <label>Bags{form.feeds.length > 1 ? ` ${i + 1}` : ''}<input inputMode="numeric" pattern="[0-9]*" value={f.bags}
                  onChange={e => setFeed(i, 'bags', e.target.value)} placeholder="0" /></label>
              </div>
            ))}
            {feedTypes.active.length > 1 && form.feeds.length < feedTypes.active.length && (
              <button type="button" className="link-btn" onClick={() => setForm({ ...form, feeds: [...form.feeds,
                { type: feedTypes.active.find(t => !form.feeds.some(x => x.type === t.key))?.key || '', bags: '' }] })}>+ Another feed</button>
            )}
            <div className="qe-grid">
              <label>Water (L)<input inputMode="decimal" value={form.water_consumed_liters}
                onChange={e => setForm({ ...form, water_consumed_liters: e.target.value })} placeholder="optional" /></label>
              <label>Weight (g)<input inputMode="decimal" value={form.avg_body_weight_grams}
                onChange={e => setForm({ ...form, avg_body_weight_grams: e.target.value })} placeholder="if weighed" /></label>
            </div>
            {error && <p className="error-msg" role="alert">{error}</p>}
            <div className="qe-actions">
              <button type="submit" className="btn btn-primary" disabled={saving}>{saving ? 'Saving…' : 'Save entry'}</button>
              <Link to={`/flocks/${r.flock_id}`} className="btn btn-secondary">Open flock</Link>
            </div>
          </form>
        )}
      </li>
    );
  };

  return (
    <div className="page quick-entry">
      <div className="page-header">
        <div>
          <h1>Today's entries</h1>
          <p className="farm-meta">{new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' })}
            {data && rows.length > 0 && <> · {done.length} of {done.length + due.length} done</>}</p>
        </div>
        <ScopeSwitch info={data} onChange={setScope} />
      </div>
      {justSaved && <div className="alert-banner alert-banner-success" role="status">Saved {justSaved}.{due.length === 0 && ' All entries for today are done.'}</div>}
      {!data ? <p className="muted">Loading…</p> : rows.length === 0 ? (
        <p className="panel panel-body muted">No flocks on the ground{data.scope === 'mine' ? ' in your regions' : ''}.</p>
      ) : (
        <>
          {due.length > 0 && <><h2 className="section-h">To enter ({due.length})</h2><ul className="qe-list">{due.map(card)}</ul></>}
          {notYet.length > 0 && <ul className="qe-list">{notYet.map(card)}</ul>}
          {done.length > 0 && <><h2 className="section-h">Done today ({done.length})</h2><ul className="qe-list">{done.map(card)}</ul></>}
        </>
      )}
    </div>
  );
}
