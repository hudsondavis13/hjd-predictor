import { max } from "d3-array";
import { scaleLinear } from "d3-scale";
import { useMemo, useState } from "react";
import { fmtNumber, fmtPct, fmtSignedDec, fmtSignedTick } from "../lib/format";
import { histogram } from "../lib/stats";
import { useWidth } from "../lib/useWidth";
import { ChartFrame } from "./ChartFrame";
import { EmptyState } from "./EmptyState";
import { Key } from "./Key";
import { Tooltip } from "./Tooltip";

const HEIGHT = 280;
const M = { top: 24, right: 8, bottom: 52, left: 40 };
const BIN = 0.5; // percentage points
const MAX_BAR = 24;

/** Column with a 4px rounded top and a square base. */
function barPath(x: number, y: number, w: number, h: number, r: number): string {
  const rr = Math.min(r, w / 2, h);
  return `M${x},${y + h}V${y + rr}Q${x},${y} ${x + rr},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h}Z`;
}

interface Props {
  /** Closing line value of each bet, in percentage points. */
  values: number[];
  beatRate: number | null;
  busy?: boolean;
}

export function ClvHistogram({ values, beatRate, busy }: Props) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [active, setActive] = useState<number | null>(null);
  const bins = useMemo(() => histogram(values, BIN), [values]);

  const innerW = Math.max(0, width - M.left - M.right);
  const innerH = HEIGHT - M.top - M.bottom;
  const extent = bins[bins.length - 1].x1;
  const x = scaleLinear().domain([-extent, extent]).range([0, innerW]);
  const y = scaleLinear()
    .domain([0, max(bins, (b) => b.count) || 1])
    .nice()
    .range([innerH, 0]);
  const yTicks = y.ticks(4);

  const step = innerW / (2 * extent) < 26 ? 2 : 1;
  const xTicks: number[] = [];
  for (let t = -Math.floor(extent / step) * step; t <= extent + 1e-9; t += step) xTicks.push(t);

  const rangeLabel = (i: number) => `${fmtSignedDec(bins[i].x0)} to ${fmtSignedDec(bins[i].x1)} pts`;
  const a = active !== null ? (bins[active] ?? null) : null;

  const table = {
    columns: ["Closing line value", "Bets"],
    rows: bins.map((b, i) => [rangeLabel(i), b.count] as [string, number]).filter(([, n]) => n > 0),
  };

  return (
    <ChartFrame
      title="Price versus the closing line"
      subtitle={
        beatRate === null
          ? "How each bet’s price compared with the final market price."
          : `${fmtPct(beatRate, 0)} of bets got a better price than the close.`
      }
      table={table}
      busy={busy}
      legend={
        <>
          <span className="legend-item">
            <Key color="var(--pos)" shape="box" /> Better price than the close
          </span>
          <span className="legend-item">
            <Key color="var(--neg)" shape="box" /> Worse price than the close
          </span>
        </>
      }
    >
      <div ref={ref} className="chart-canvas" style={{ height: HEIGHT }}>
        {values.length === 0 ? (
          <EmptyState title="No closing lines recorded">Add closing odds to bets to see how your prices compare.</EmptyState>
        ) : (
          width > 0 && (
            <>
              <svg
                width={width}
                height={HEIGHT}
                role="group"
                aria-label="Histogram of closing line value. Use Tab to move between bars, or switch to the table view."
                onPointerLeave={() => setActive(null)}
              >
                <g transform={`translate(${M.left},${M.top})`}>
                  {yTicks.map((t) => (
                    <g key={t}>
                      <line className="grid-line" x1={0} x2={innerW} y1={y(t)} y2={y(t)} />
                      <text className="tick tick-num" x={-10} y={y(t)} dy="0.32em" textAnchor="end">
                        {fmtNumber(t)}
                      </text>
                    </g>
                  ))}
                  <text className="label-2" x={-M.left} y={-12}>
                    Bets
                  </text>

                  {bins.map((b, i) => {
                    const bw = x(b.x1) - x(b.x0);
                    const w = Math.min(MAX_BAR, Math.max(2, bw - 2));
                    const bx = x(b.x0) + (bw - w) / 2;
                    const color = b.x1 <= 0 ? "var(--neg)" : "var(--pos)";
                    return (
                      <g key={i}>
                        {b.count > 0 && (
                          <path
                            d={barPath(bx, y(b.count), w, innerH - y(b.count), 4)}
                            fill={color}
                            className={`bar${active === i ? " is-active" : ""}`}
                          />
                        )}
                        <rect
                          className="hit"
                          x={x(b.x0)}
                          y={0}
                          width={bw}
                          height={innerH}
                          fill="transparent"
                          tabIndex={b.count > 0 ? 0 : undefined}
                          aria-label={`${rangeLabel(i)}: ${b.count} bets`}
                          onPointerEnter={() => setActive(i)}
                          onPointerMove={() => setActive(i)}
                          onFocus={() => setActive(i)}
                          onBlur={() => setActive(null)}
                        />
                      </g>
                    );
                  })}

                  <line className="axis-line" x1={0} x2={innerW} y1={innerH} y2={innerH} />
                  <line className="axis-line" x1={x(0)} x2={x(0)} y1={-6} y2={innerH} />
                  <text className="label-2" x={x(0)} y={-12} textAnchor="middle">
                    Matched the close
                  </text>

                  {xTicks.map((t) => (
                    <text key={t} className="tick tick-num" x={x(t)} y={innerH + 20} textAnchor="middle">
                      {fmtSignedTick(t)}
                    </text>
                  ))}
                  <text className="label-2" x={innerW / 2} y={innerH + 42} textAnchor="middle">
                    Closing line value, in percentage points
                  </text>
                </g>
              </svg>

              {a && active !== null && (
                <Tooltip
                  x={M.left + (x(a.x0) + x(a.x1)) / 2}
                  y={M.top + y(a.count)}
                  bounds={{ width, height: HEIGHT }}
                >
                  <div className="tt-title">{rangeLabel(active)}</div>
                  <div className="tt-row">
                    <Key color={a.x1 <= 0 ? "var(--neg)" : "var(--pos)"} shape="box" />
                    <strong>{a.count}</strong>
                    <span className="tt-muted">{a.count === 1 ? "bet" : "bets"}</span>
                  </div>
                </Tooltip>
              )}
            </>
          )
        )}
      </div>
    </ChartFrame>
  );
}
