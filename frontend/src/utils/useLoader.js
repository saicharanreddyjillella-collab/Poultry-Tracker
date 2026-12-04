import { useEffect } from 'react';

/**
 * Run a loader whenever `deps` change — after React has finished the render, never inside the
 * effect's own body (setting "loading" there forces a second render before the screen updates).
 * The loader gets `isCurrent()`: false once newer deps have started another run, so a slow
 * earlier answer can't overwrite a newer one.
 *
 *   useLoader((isCurrent) => {
 *     setLoading(true);
 *     api.get(...).then(r => { if (isCurrent()) { setData(r.data); setLoading(false); } });
 *   }, [tab]);
 */
export default function useLoader(load, deps) {
  useEffect(() => {
    let current = true;
    queueMicrotask(() => { if (current) load(() => current); });
    return () => { current = false; };
  }, deps);   // eslint-disable-line react-hooks/exhaustive-deps
}
