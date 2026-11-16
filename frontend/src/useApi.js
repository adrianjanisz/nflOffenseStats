import { useEffect, useState } from "react";
import { api } from "./api.js";

// Responses kept in memory, so switching views/tabs shows data instantly instead of reloading.
// The key includes `reloadKey`, which App bumps after "Refresh data" / "Update injuries",
// so new data is fetched as soon as there is any.
const cache = new Map();
const MAX_ENTRIES = 60;

export function clearApiCache() {
  cache.clear();
}

/** Fetch `path` with `params` (cached); re-fetches when params or `reloadKey` change. */
export function useApi(path, params, reloadKey = 0) {
  const key = JSON.stringify([path, params, reloadKey]);
  const [state, setState] = useState(() =>
    cache.has(key) ? { data: cache.get(key), error: null, loading: false } : { data: null, error: null, loading: true }
  );

  useEffect(() => {
    if (cache.has(key)) {
      setState({ data: cache.get(key), error: null, loading: false });
      return;
    }
    let cancelled = false;
    setState((s) => ({ ...s, loading: true, error: null }));
    api(path, params)
      .then((data) => {
        cache.set(key, data);
        if (cache.size > MAX_ENTRIES) cache.delete(cache.keys().next().value); // drop the oldest
        if (!cancelled) setState({ data, error: null, loading: false });
      })
      .catch((error) => !cancelled && setState({ data: null, error, loading: false }));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  return state;
}
