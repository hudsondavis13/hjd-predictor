import { useLayoutEffect, useRef, useState, type ReactNode } from "react";

interface Props {
  /** Anchor point inside the chart wrapper, in pixels. */
  x: number;
  y: number;
  bounds: { width: number; height: number };
  children: ReactNode;
}

/** Floating readout. Flips to the left of the anchor when it would overflow. */
export function Tooltip({ x, y, bounds, children }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 180, h: 64 });

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const w = el.offsetWidth;
    const h = el.offsetHeight;
    setSize((prev) => (prev.w === w && prev.h === h ? prev : { w, h }));
  });

  const gap = 14;
  let left = x + gap;
  if (left + size.w > bounds.width) left = x - size.w - gap;
  left = Math.max(0, left);
  const top = Math.min(Math.max(0, y - size.h / 2), Math.max(0, bounds.height - size.h));

  // Hidden from assistive tech: every value is also in the table view.
  return (
    <div ref={ref} className="tooltip" style={{ left, top }} aria-hidden="true">
      {children}
    </div>
  );
}
