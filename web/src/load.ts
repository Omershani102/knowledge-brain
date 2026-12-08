// Loading data for a screen: the data, the error to show, and a way to load again after an action.
import { useCallback, useEffect, useState } from "react";

export function useLoad<T>(load: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);

  // useCallback keeps the same function between renders while `deps` don't change,
  // so the effect below runs again only when what it loads changes (e.g. another change ID).
  const reload = useCallback(() => {
    load()
      .then((value) => {
        setData(value);
        setError(null);
      })
      .catch((e: Error) => setError(e.message));
  }, deps);

  useEffect(reload, [reload]);
  return { data, error, reload };
}
