import { useCallback, useState } from "react";

/** State saved in this browser, so typed-in sportsbook numbers survive a refresh. Falls back to plain state
 *  when storage is blocked. */
export function useStored<T>(key: string, initial: T): [T, (next: T) => void] {
  const [value, setValue] = useState<T>(() => {
    try {
      const raw = window.localStorage.getItem(key);
      return raw === null ? initial : (JSON.parse(raw) as T);
    } catch {
      return initial;
    }
  });
  const set = useCallback(
    (next: T) => {
      setValue(next);
      try {
        window.localStorage.setItem(key, JSON.stringify(next));
      } catch {
        // storage unavailable; the value still works until the page closes
      }
    },
    [key],
  );
  return [value, set];
}
