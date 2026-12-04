import { useEffect, useState } from 'react';
import { layerAPI, rulesAPI } from '../api/client';

/** Egg grades in use when the admin has 'Grade eggs' on: [] when it is off, null while loading.
 *  `all` keeps retired grades too, for showing old entries. `since` is the day grading was switched
 *  on; `gradedOn(date)` says whether an entry for that day is made by grade. */
export default function useEggGrades() {
  const [state, setState] = useState({ grades: null, all: [], since: null });
  useEffect(() => {
    rulesAPI.list('layer').then(async r => {
      const row = r.data.find(x => x.key === 'layer_egg_grading');
      if (!row?.value) { setState({ grades: [], all: [], since: null }); return; }
      const g = await layerAPI.eggGrades();
      const all = [...g.data].sort((a, b) => a.sort_order - b.sort_order || a.name.localeCompare(b.name));
      setState({ grades: all.filter(x => x.active), all, since: row.since || null });
    }).catch(() => setState({ grades: [], all: [], since: null }));
  }, []);
  const gradedOn = (date) => (state.grades?.length > 0) && (!state.since || !date || date >= state.since);
  return { ...state, gradedOn };
}

/** Good eggs across the grade inputs. */
export const gradedTotal = (values) => Object.values(values || {}).reduce((t, v) => t + (parseInt(v, 10) || 0), 0);

/** {grade_id: eggs} for the API, leaving out empty inputs. */
export const gradesPayload = (values) => Object.fromEntries(
  Object.entries(values || {}).filter(([, v]) => v !== '' && v != null).map(([k, v]) => [k, parseInt(v, 10) || 0]));
