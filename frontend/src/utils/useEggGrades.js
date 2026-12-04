import { useEffect, useState } from 'react';
import { layerAPI, rulesAPI } from '../api/client';

/** Egg grades in use when the admin has 'Grade eggs' on: [] when it is off, null while loading.
 *  `all` keeps retired grades too, for showing old entries. */
export default function useEggGrades() {
  const [state, setState] = useState({ grades: null, all: [] });
  useEffect(() => {
    rulesAPI.list('layer').then(async r => {
      const on = r.data.find(x => x.key === 'layer_egg_grading')?.value;
      if (!on) { setState({ grades: [], all: [] }); return; }
      const g = await layerAPI.eggGrades();
      const all = [...g.data].sort((a, b) => a.sort_order - b.sort_order || a.name.localeCompare(b.name));
      setState({ grades: all.filter(x => x.active), all });
    }).catch(() => setState({ grades: [], all: [] }));
  }, []);
  return state;
}

/** Good eggs across the grade inputs. */
export const gradedTotal = (values) => Object.values(values || {}).reduce((t, v) => t + (parseInt(v, 10) || 0), 0);

/** {grade_id: eggs} for the API, leaving out empty inputs. */
export const gradesPayload = (values) => Object.fromEntries(
  Object.entries(values || {}).filter(([, v]) => v !== '' && v != null).map(([k, v]) => [k, parseInt(v, 10) || 0]));
