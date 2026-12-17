import { useCallback, useEffect, useRef, useState, type DependencyList } from "react";

interface AsyncState<T> {
  data: T | null;
  loading: boolean;
  error: Error | null;
  reload: () => void;
  setData: (data: T | null) => void;
}

/**
 * Small data-fetching hook with loading/error states, cancellation and a reload trigger.
 * The loader receives an AbortSignal so a page change cannot apply stale data.
 */
export function useApi<T>(loader: (signal: AbortSignal) => Promise<T>, deps: DependencyList): AsyncState<T> {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);
  const [tick, setTick] = useState(0);
  const loaderRef = useRef(loader);
  loaderRef.current = loader;

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setLoading(true);
    setError(null);
    loaderRef
      .current(controller.signal)
      .then((result) => {
        if (!active) return;
        setData(result);
        setLoading(false);
      })
      .catch((err: Error) => {
        if (!active || err?.name === "AbortError") return;
        setError(err);
        setLoading(false);
      });
    return () => {
      active = false;
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);

  const reload = useCallback(() => setTick((value) => value + 1), []);

  // Demo seeding and global actions announce a refresh; every mounted data hook reloads.
  useEffect(() => {
    const onRefresh = () => setTick((value) => value + 1);
    window.addEventListener("leadforge:refresh", onRefresh);
    return () => window.removeEventListener("leadforge:refresh", onRefresh);
  }, []);

  return { data, loading, error, reload, setData };
}
