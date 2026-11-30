import { useState, useEffect } from 'react';

import { accountingAPI, getErrorMessage } from '../api/client';
import { useAuth } from '../context/AuthContext';
import ConfirmModal from '../components/ConfirmModal';
import { Panel, StatTile } from '../components/ui';
import { fmtDate } from '../utils/format';
import { todayISO } from '../utils/dates';

const BIZ = 'layer';

export default function LayerDayClose() {
  const [closedThrough, setClosedThrough] = useState(null);
  const [pickDate, setPickDate] = useState(todayISO());
  const [error, setError] = useState('');
  const [ok, setOk] = useState('');
  const [loading, setLoading] = useState(true);
  const [confirm, setConfirm] = useState({ open: false });
  const { isAdmin } = useAuth();

  const load = () => {
    accountingAPI.bookLock({ business: BIZ }).then(r => { setClosedThrough(r.data.closed_through); setLoading(false); }).catch(() => setLoading(false));
  };
  useEffect(load, []);

  const apply = async (value, msg) => {
    setError(''); setOk('');
    try {
      const r = await accountingAPI.setBookLock({ business: BIZ, closed_through: value });
      setClosedThrough(r.data.closed_through); setOk(msg);
    } catch (e) { setError(getErrorMessage(e)); }
  };

  const doClose = () => setConfirm({ open: true, danger: true, title: 'Close books',
    message: `Lock all transactions dated on or before ${pickDate}. No one can add or reverse anything on those days until re-opened. Continue?`,
    onConfirm: () => { setConfirm({ open: false }); apply(pickDate, `Books closed through ${pickDate}.`); } });

  const doReopen = () => setConfirm({ open: true, danger: true, title: 'Re-open books',
    message: 'Removes the lock so past days can be edited again. Use only for a genuine correction. Continue?',
    onConfirm: () => { setConfirm({ open: false }); apply(null, 'Books re-opened.'); } });

  if (loading) return <p className="muted page">Loading…</p>;

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Day Close</h1>
          <p className="farm-meta">Closing the books locks every transaction up to a date, so past days can't be changed. Only an admin can close or re-open.</p>
        </div>
      </div>

      {error && <div className="error-msg">{error}</div>}
      {ok && <div className="alert-banner alert-banner-success">{ok}</div>}

      <div className="stats-grid tiles">
        <StatTile label="Closed through" value={closedThrough ? fmtDate(closedThrough) : 'Open'} note={closedThrough ? 'earlier days are locked' : 'nothing locked'} />
      </div>
      <Panel title="Close the books">
      <div className="panel-body form-narrow">
        {isAdmin ? (
          <>
            <div className="form-group"><label>Close all transactions on or before</label><input type="date" value={pickDate} max={todayISO()} onChange={e => setPickDate(e.target.value)} /></div>
            <div className="form-actions">
              {closedThrough && <button className="btn btn-secondary" onClick={doReopen}>Re-open</button>}
              <button className="btn btn-primary" onClick={doClose}>Close Books</button>
            </div>
          </>
        ) : <p className="farm-meta">Only an admin can change the day-close.</p>}
      </div>
      </Panel>

      <ConfirmModal open={confirm.open} title={confirm.title} message={confirm.message} danger confirmText="Yes" onConfirm={confirm.onConfirm} onCancel={() => setConfirm({ open: false })} />
    </div>
  );
}
