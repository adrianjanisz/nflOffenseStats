import { useEffect, useState } from "react";
import { api } from "./api.js";

/** Fetch `path` with `params`; re-fetches when params (or `reloadKey`) change. */
export function useApi(path, params, reloadKey = 0) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const key = JSON.stringify(params);

  useEffect(() => {
    let cancelled = false;
    setState((s) => ({ ...s, loading: true, error: null }));
    api(path, params)
      .then((data) => !cancelled && setState({ data, error: null, loading: false }))
      .catch((error) => !cancelled && setState({ data: null, error, loading: false }));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, key, reloadKey]);

  return state;
}
