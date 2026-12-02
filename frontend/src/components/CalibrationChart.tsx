import { line } from "d3-shape";
import { scaleLinear } from "d3-scale";
import { useMemo, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import type { CalibrationRow } from "../api";
import { fmtNumber, fmtPct } from "../lib/format";
import { useWidth } from "../lib/useWidth";
import { ChartFrame } from "./ChartFrame";
import { Key } from "./Key";
import { Tooltip } from "./Tooltip";

const M = { top: 12, right: 16, bottom: 52, left: 52 };
const TICKS = [0, 0.25, 0.5, 0.75, 1];
// The hover layer reaches past the plot so dots sitting on an edge (0% or 100%) stay easy to hit.
const HIT_PAD = 16;

interface Pt {
  series: "elo" | "market";
  x: number;
  y: number;
  n: number;
  bin: string;
}

const COLORS = { elo: "var(--series-elo)", market: "var(--series-market)" } as const;

/** Wording for the chart, so the same chart can describe games or player props. */
export interface CalibrationCopy {
  primary: string;
  secondary: string;
  secondaryLegend: string;
  outcome: string; // "won", "went over"
  unit: string; // "games"
  x: string;
  y: string;
  subtitle: ReactNode;
  aria: string;
}

export const GAME_COPY: CalibrationCopy = {
  primary: "Elo model",
  secondary: "Closing line",
  secondaryLegend: "Closing line, vig removed",
  outcome: "won",
  unit: "games",
  x: "Predicted home-win chance",
  y: "Home team actually won",
  subtitle:
    "Each dot groups games by the home-win chance a predictor gave them, and bigger dots hold more games. The closer to the diagonal, the more honest the probabilities.",
  aria: "Calibration chart comparing predicted home-win chance with the observed rate, for the Elo model and the closing line. Use the arrow keys to read each point, or switch to the table view.",
};

function toPoints(rows: CalibrationRow[], series: Pt["series"]): Pt[] {
  return rows
    .map((r) => ({ series, x: r.mean_predicted, y: r.observed_rate, n: r.n, bin: r.bin }))
    .sort((p, q) => p.x - q.x);
}

interface Props {
  elo: CalibrationRow[];
  market?: CalibrationRow[];
  busy?: boolean;
  copy?: CalibrationCopy;
}

export function CalibrationChart({ elo, market = [], busy, copy = GAME_COPY }: Props) {
  const SERIES = {
    elo: { name: copy.primary, color: COLORS.elo },
    market: { name: copy.secondary, color: COLORS.market },
  } as const;
  const hasSecondary = market.length > 0;
  const [ref, width] = useWidth<HTMLDivElement>();
  const [active, setActive] = useState<number | null>(null);

  const eloPts = useMemo(() => toPoints(elo, "elo"), [elo]);
  const marketPts = useMemo(() => toPoints(market, "market"), [market]);
  // Market first so the model's points draw on top.
  const all = useMemo(() => [...marketPts, ...eloPts], [marketPts, eloPts]);
  const maxN = Math.max(1, ...all.map((p) => p.n));
  const radius = (n: number) => 4 + 3 * Math.sqrt(n / maxN);

  const innerW = Math.max(0, width - M.left - M.right);
  const innerH = Math.min(innerW, 340);
  const height = innerH + M.top + M.bottom;
  const x = scaleLinear().domain([0, 1]).range([0, innerW]);
  const y = scaleLinear().domain([0, 1]).range([innerH, 0]);
  const path = line<Pt>()
    .x((p) => x(p.x))
    .y((p) => y(p.y));

  const a = active !== null ? (all[active] ?? null) : null;

  const bins = [...new Set([...elo, ...market].map((r) => r.bin))].sort();
  const table = {
    columns: [
      "Predicted range",
      `${copy.primary} ${copy.unit}`,
      `${copy.primary} predicted`,
      `${copy.primary} ${copy.outcome}`,
      ...(hasSecondary
        ? [`${copy.secondary} ${copy.unit}`, `${copy.secondary} predicted`, `${copy.secondary} ${copy.outcome}`]
        : []),
    ],
    rows: bins.map((bin) => {
      const e = elo.find((r) => r.bin === bin);
      const m = market.find((r) => r.bin === bin);
      return [
        bin,
        e ? fmtNumber(e.n) : "—",
        e ? fmtPct(e.mean_predicted) : "—",
        e ? fmtPct(e.observed_rate) : "—",
        ...(hasSecondary
          ? [
              m ? fmtNumber(m.n) : "—",
              m ? fmtPct(m.mean_predicted) : "—",
              m ? fmtPct(m.observed_rate) : "—",
            ]
          : []),
      ];
    }),
  };

  function onMove(e: PointerEvent<SVGRectElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    const px = e.clientX - box.left - HIT_PAD;
    const py = e.clientY - box.top - HIT_PAD;
    let best = -1;
    let bestDist = Infinity;
    all.forEach((p, i) => {
      const d = Math.hypot(x(p.x) - px, y(p.y) - py);
      if (d < bestDist) {
        bestDist = d;
        best = i;
      }
    });
    setActive(bestDist <= 32 ? best : null); // nearest point within 32px, not dead-center
  }

  function onKey(e: KeyboardEvent<SVGSVGElement>) {
    if (e.key === "ArrowRight") {
      e.preventDefault();
      setActive((i) => (i === null ? 0 : Math.min(all.length - 1, i + 1)));
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      setActive((i) => (i === null ? all.length - 1 : Math.max(0, i - 1)));
    } else if (e.key === "Escape") {
      setActive(null);
    }
  }

  return (
    <ChartFrame
      title="Predicted chance versus what happened"
      subtitle={copy.subtitle}
      table={table}
      busy={busy}
      legend={
        <>
          <span className="legend-item">
            <Key color={SERIES.elo.color} shape="dot" /> {SERIES.elo.name}
          </span>
          {hasSecondary && (
            <span className="legend-item">
              <Key color={SERIES.market.color} shape="dot" /> {copy.secondaryLegend}
            </span>
          )}
          <span className="legend-item">
            <Key color="var(--axis)" shape="line" /> Perfect calibration
          </span>
        </>
      }
    >
      <div ref={ref} className="chart-canvas" style={{ height }}>
        {width > 0 && (
          <>
            <svg
              width={width}
              height={height}
              tabIndex={0}
              role="img"
              aria-label={copy.aria}
              onKeyDown={onKey}
              onFocus={() => setActive((i) => (i === null ? 0 : i))}
              onBlur={() => setActive(null)}
              onPointerLeave={() => setActive(null)}
            >
              <g transform={`translate(${M.left},${M.top})`}>
                {TICKS.map((t) => (
                  <g key={t}>
                    <line className="grid-line" x1={0} x2={innerW} y1={y(t)} y2={y(t)} />
                    <line className="grid-line" x1={x(t)} x2={x(t)} y1={0} y2={innerH} />
                    <text className="tick tick-num" x={-10} y={y(t)} dy="0.32em" textAnchor="end">
                      {fmtPct(t, 0)}
                    </text>
                    <text className="tick tick-num" x={x(t)} y={innerH + 20} textAnchor="middle">
                      {fmtPct(t, 0)}
                    </text>
                  </g>
                ))}

                <line className="axis-line" x1={0} y1={innerH} x2={innerW} y2={0} />

                {([marketPts, eloPts] as const).filter((pts) => pts.length > 0).map((pts) => (
                  <path
                    key={pts[0]?.series}
                    d={path(pts) ?? ""}
                    className="series-line"
                    stroke={SERIES[pts[0]?.series ?? "elo"].color}
                  />
                ))}
                {all.map((p, i) => (
                  <circle
                    key={`${p.series}-${p.bin}`}
                    cx={x(p.x)}
                    cy={y(p.y)}
                    r={radius(p.n)}
                    fill={SERIES[p.series].color}
                    className={`ring${active === i ? " is-active" : ""}`}
                    stroke={active === i ? "var(--ink)" : undefined}
                  />
                ))}

                <text className="label-2" x={innerW / 2} y={innerH + 44} textAnchor="middle">
                  {copy.x}
                </text>
                <text
                  className="label-2"
                  transform={`translate(${-M.left + 12},${innerH / 2}) rotate(-90)`}
                  textAnchor="middle"
                >
                  {copy.y}
                </text>

                <rect
                  x={-HIT_PAD}
                  y={-HIT_PAD}
                  width={innerW + 2 * HIT_PAD}
                  height={innerH + 2 * HIT_PAD}
                  fill="transparent"
                  onPointerMove={onMove}
                  onPointerDown={onMove}
                />
              </g>
            </svg>

            {a && (
              <Tooltip x={M.left + x(a.x)} y={M.top + y(a.y)} bounds={{ width, height }}>
                <div className="tt-row">
                  <Key color={SERIES[a.series].color} shape="line" />
                  <strong>{SERIES[a.series].name}</strong>
                </div>
                <div className="tt-row">
                  <strong>{fmtPct(a.y)}</strong>
                  <span className="tt-muted">{copy.outcome}, when predicted {fmtPct(a.x)}</span>
                </div>
                <div className="tt-row tt-muted">{fmtNumber(a.n)} {copy.unit} in this group</div>
              </Tooltip>
            )}
          </>
        )}
      </div>
    </ChartFrame>
  );
}
