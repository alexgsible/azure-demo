import { useEffect, useState } from "react";

// Set by the pipeline when it builds the site.
const API = import.meta.env.VITE_API_URL ?? "";

// Fetches JSON and refetches when the path changes. Keeps the last answer on
// screen while the next one loads. A null path fetches nothing.
export function useApi(path) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!path) return;
    const abort = new AbortController();
    setState((old) => ({ ...old, error: null, loading: true }));
    fetch(`${API}/api/${path}`, { signal: abort.signal })
      .then((response) => {
        if (!response.ok) throw new Error(`Status ${response.status}`);
        return response.json();
      })
      .then((data) => setState({ data, error: null, loading: false }))
      .catch((error) => {
        if (!abort.signal.aborted) setState({ data: null, error, loading: false });
      });
    return () => abort.abort();
  }, [path, attempt]);

  return { ...state, retry: () => setAttempt((n) => n + 1) };
}
