import { useLayoutEffect, useState } from "react";

/**
 * Tracks an element's rendered width so SVG charts can size themselves.
 * Returns a callback ref (not an object ref) so it keeps working when the
 * element is unmounted and remounted, e.g. when toggling to a table view.
 */
export function useWidth<T extends HTMLElement>() {
  const [element, setElement] = useState<T | null>(null);
  const [width, setWidth] = useState(0);

  useLayoutEffect(() => {
    if (!element) return;
    setWidth(Math.round(element.getBoundingClientRect().width));
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, [element]);

  return [setElement, width] as const;
}
