import type { CSSProperties } from "react";

/** A small legend/tooltip key: a swatch, a short line stroke, or a dot. */
export function Key({ color, shape }: { color: string; shape: "box" | "line" | "dot" | "ring" }) {
  return <span className={`key key--${shape}`} style={{ "--c": color } as CSSProperties} aria-hidden="true" />;
}
