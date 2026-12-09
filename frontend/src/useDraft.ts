import { useCallback, useState } from "react";

/** Unsaved typing survives a page reload (sessionStorage). Saved data always comes from the API. */
export function useDraft<T>(key: string): [T | null, (value: T | null) => void] {
  const read = (k: string): T | null => {
    try {
      const raw = sessionStorage.getItem(k);
      return raw ? (JSON.parse(raw) as T) : null;
    } catch {
      return null;
    }
  };
  const [state, setState] = useState(() => ({ key, value: read(key) }));
  const value = state.key === key ? state.value : read(key);
  const set = useCallback((next: T | null) => {
    setState({ key, value: next });
    try {
      if (next === null) sessionStorage.removeItem(key);
      else sessionStorage.setItem(key, JSON.stringify(next));
    } catch {
      /* storage unavailable: the draft just stays in memory */
    }
  }, [key]);
  return [value, set];
}
