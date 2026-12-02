import { bisector, extent } from "d3-array";
import { scaleLinear, scaleTime } from "d3-scale";
import { area, line } from "d3-shape";
import { useMemo, useState, type KeyboardEvent, type PointerEvent } from "react";
import { fmtAxisMoney, fmtDateLong, fmtMoney, fmtNumber, fmtSignedMoney } from "../lib/format";
import type { CurvePoint } from "../lib/stats";
import { useWidth } from "../lib/useWidth";
import { ChartFrame } from "./ChartFrame";
import { EmptyState } from "./EmptyState";
import { Key } from "./Key";
import { Tooltip } from "./Tooltip";

const HEIGHT = 300;
const M = { top: 16, right: 64, bottom: 32, left: 56 };
const DAY = 86_400_000;
const byDate = bisector((d: CurvePoint) => d.date);

interface Props {
  points: CurvePoint[];
  start: number;
  busy?: boolean;
}

export function BankrollChart({ points, start, busy }: Props) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [active, setActive] = useState<number | null>(null);
  const innerW = Math.max(0, width - M.left - M.right);
  const innerH = HEIGHT - M.top - M.bottom;

  const scales = useMemo(() => {
    if (points.length === 0) return null;
    const [d0, d1] = extent(points, (p) => p.date) as [Date, Date];
    const single = d0.getTime() === d1.getTime();
    const lo = single ? new Date(d0.getTime() - 3 * DAY) : d0;
    const hi = single ? new Date(d1.getTime() + 3 * DAY) : d1;
    const values = points.map((p) => p.bankroll).concat(start);
    const min = Math.min(...values);
    const max = Math.max(...values);
    const pad = Math.max((max - min) * 0.08, 1);
    return {
      x: scaleTime().domain([lo, hi]).range([0, innerW]),
      y: scaleLinear()
        .domain([min - pad, max + pad])
        .nice()
        .range([innerH, 0]),
      spanDays: (hi.getTime() - lo.getTime()) / DAY,
    };
  }, [points, start, innerW, innerH]);

  const last = points[points.length - 1];
  const total = points.reduce((s, p) => s + p.count, 0);
  const a = active !== null ? (points[active] ?? null) : null;

  const table = {
    columns: ["Date", "Bets", "Day’s profit", "Bankroll"],
    rows: points.map((p) => [fmtDateLong(p.date), p.count, fmtSignedMoney(p.dayProfit, 2), fmtMoney(p.bankroll, 2)]),
  };

  function onMove(e: PointerEvent<SVGRectElement>) {
    if (!scales) return;
    const box = e.currentTarget.getBoundingClientRect();
    setActive(byDate.center(points, scales.x.invert(e.clientX - box.left)));
  }

  function onKey(e: KeyboardEvent<SVGSVGElement>) {
    const lastIndex = points.length - 1;
    if (e.key === "ArrowRight") {
      e.preventDefault();
      setActive((i) => (i === null ? lastIndex : Math.min(lastIndex, i + 1)));
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      setActive((i) => (i === null ? lastIndex : Math.max(0, i - 1)));
    } else if (e.key === "Escape") {
      setActive(null);
    }
  }

  let plot = null;
  if (scales && last && width > 0) {
    const { x, y, spanDays } = scales;
    const linePath = line<CurvePoint>()
      .x((d) => x(d.date))
      .y((d) => y(d.bankroll))(points);
    const areaPath = area<CurvePoint>()
      .x((d) => x(d.date))
      .y0(innerH)
      .y1((d) => y(d.bankroll))(points);
    const yTicks = y.ticks(5);
    const xTicks = x.ticks(Math.max(2, Math.floor(innerW / 100)));
    const tickFormat = (d: Date) =>
      d.toLocaleDateString("en-US", spanDays > 270 ? { month: "short", year: "numeric" } : { month: "short", day: "numeric" });

    plot = (
      <>
        <svg
          width={width}
          height={HEIGHT}
          tabIndex={0}
          role="img"
          aria-label={`Bankroll over time, from ${fmtMoney(start)} to ${fmtMoney(last.bankroll)}. Use the left and right arrow keys to read each day, or switch to the table view.`}
          onKeyDown={onKey}
          onFocus={() => setActive((i) => (i === null ? points.length - 1 : i))}
          onBlur={() => setActive(null)}
          onPointerLeave={() => setActive(null)}
        >
          <g transform={`translate(${M.left},${M.top})`}>
            {yTicks.map((t) => (
              <g key={t}>
                <line className="grid-line" x1={0} x2={innerW} y1={y(t)} y2={y(t)} />
                <text className="tick tick-num" x={-10} y={y(t)} dy="0.32em" textAnchor="end">
                  {fmtAxisMoney(t)}
                </text>
              </g>
            ))}

            <line className="axis-line" x1={0} x2={innerW} y1={y(start)} y2={y(start)} />
            <path d={areaPath ?? ""} fill="var(--series-elo)" opacity={0.1} />
            <path d={linePath ?? ""} className="series-line" stroke="var(--series-elo)" />

            <line className="axis-line" x1={0} x2={innerW} y1={innerH} y2={innerH} />
            {xTicks.map((t) => (
              <text key={t.getTime()} className="tick" x={x(t)} y={innerH + 20} textAnchor="middle">
                {tickFormat(t)}
              </text>
            ))}

            <circle cx={x(last.date)} cy={y(last.bankroll)} r={5} fill="var(--series-elo)" className="ring" />
            <text className="label-ink" x={x(last.date) + 12} y={y(last.bankroll)} dy="0.32em">
              {fmtMoney(last.bankroll)}
            </text>

            {a && (
              <g pointerEvents="none">
                <line className="axis-line" x1={x(a.date)} x2={x(a.date)} y1={0} y2={innerH} />
                <circle cx={x(a.date)} cy={y(a.bankroll)} r={5} fill="var(--series-elo)" className="ring" />
              </g>
            )}

            <rect width={innerW} height={innerH} fill="transparent" onPointerMove={onMove} onPointerDown={onMove} />
          </g>
        </svg>

        {a && (
          <Tooltip x={M.left + x(a.date)} y={M.top + y(a.bankroll)} bounds={{ width, height: HEIGHT }}>
            <div className="tt-title">{fmtDateLong(a.date)}</div>
            <div className="tt-row">
              <Key color="var(--series-elo)" shape="line" />
              <strong>{fmtMoney(a.bankroll, 2)}</strong>
              <span className="tt-muted">bankroll</span>
            </div>
            <div className="tt-row tt-muted">
              {a.count} {a.count === 1 ? "bet" : "bets"}, {fmtSignedMoney(a.dayProfit, 2)} that day
            </div>
          </Tooltip>
        )}
      </>
    );
  }

  return (
    <ChartFrame
      title="Bankroll"
      subtitle={
        last
          ? `Starts at ${fmtMoney(start)} and ends at ${fmtMoney(last.bankroll)} after ${fmtNumber(total)} bets.`
          : `Bankroll after each betting day, starting from ${fmtMoney(start)}.`
      }
      table={table}
      busy={busy}
      legend={
        <>
          <span className="legend-item">
            <Key color="var(--series-elo)" shape="line" /> Bankroll
          </span>
          <span className="legend-item">
            <Key color="var(--axis)" shape="line" /> Starting bankroll
          </span>
        </>
      }
    >
      <div ref={ref} className="chart-canvas" style={{ height: HEIGHT }}>
        {points.length === 0 ? (
          <EmptyState title="No settled bets in this view">Pick another season, or load bets to see the curve.</EmptyState>
        ) : (
          plot
        )}
      </div>
    </ChartFrame>
  );
}
