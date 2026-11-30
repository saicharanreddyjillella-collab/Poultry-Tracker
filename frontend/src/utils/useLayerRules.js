import { useEffect, useState } from 'react';
import { rulesAPI } from '../api/client';

/** The layer farm's admin settings as {key: value} (null while loading). */
export default function useLayerRules() {
  const [rules, setRules] = useState(null);
  useEffect(() => {
    rulesAPI.list('layer').then(r => setRules(Object.fromEntries(r.data.map(x => [x.key, x.value])))).catch(() => setRules({}));
  }, []);
  return rules;
}
