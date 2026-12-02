import { scaleLinear } from "d3-scale";
import type { PropsBacktest } from "../api";
import { fmtSignedPct } from "../lib/format";
import { MARKET_META, MARKET_ORDER, relativeError } from "../lib/props";
import { useWidth } from "../lib/useWidth";

const ROW_H = 50;
const M = { top: 30, right: 20, bottom: 52, left: 112 };

/**
 * Dot plot of average miss compared with the last-five-games average, one row per market.
 * Left of the zero line is more accurate than that baseline. The model is the filled blue dot;
 * the other two guesses are gray, told apart by shape rather than hue.
 */
export function PropsErrorPlot({ backtest }: { backtest: PropsBacktest }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const innerW = Math.max(0, width - M.left - M.right);
  const innerH = MARKET_ORDER.length * ROW_H;
  const height = M.top + innerH + M.bottom;

  const rows = MARKET_ORDER.map((key) => {
    const s = backtest.markets[key];
    return {
      key,
      label: MARKET_META[key].label,
      model: relativeError(s, "model"),
      season: relativeError(s, "season_avg"),
      position: relativeError(s, "position_mean"),
    };
  });
  const all = rows.flatMap((r) => [r.model, r.season, r.position]);
  const lo = Math.min(-0.08, Math.floor((Math.min(...all) - 0.01) * 20) / 20);
  const hi = Math.max(0.08, Math.ceil((Math.max(...all) + 0.01) * 20) / 20);
  const x = scaleLinear().domain([lo, hi]).range([0, innerW]);
  const ticks = x.ticks(Math.max(3, Math.floor(innerW / 90)));

  return (
    <div ref={ref} className="chart-canvas" style={{ height }}>
      {width > 0 && (
        <svg
          width={width}
          height={height}
          role="img"
          aria-label="How far each guess misses compared with the last-five-games average, for four player-prop markets. Dots left of zero are more accurate. See the table view for every number."
        >
          <g transform={`translate(${M.left},${M.top})`}>
            {rows.map((r, i) => {
              const cy = i * ROW_H + ROW_H / 2;
              return (
                <g key={r.key}>
                  <line className="grid-line" x1={0} x2={innerW} y1={cy} y2={cy} />
                  <text className="row-label" x={-14} y={cy} dy="0.32em" textAnchor="end">
                    {r.label}
                  </text>
                  <circle cx={x(r.season)} cy={cy} r={6} fill="var(--series-base)" className="ring">
                    <title>{`${r.label}, season average: ${fmtSignedPct(r.season)} vs last 5 games`}</title>
                  </circle>
                  <circle cx={x(r.position)} cy={cy} r={5} fill="var(--surface)" stroke="var(--series-base)" strokeWidth={2.5}>
                    <title>{`${r.label}, position average: ${fmtSignedPct(r.position)} vs last 5 games`}</title>
                  </circle>
                  <circle cx={x(r.model)} cy={cy} r={6.5} fill="var(--series-elo)" className="ring">
                    <title>{`${r.label}, model: ${fmtSignedPct(r.model)} vs last 5 games`}</title>
                  </circle>
                  <text className="label-ink tick-num" x={x(r.model) - 14} y={cy} dy="0.32em" textAnchor="end">
                    {fmtSignedPct(r.model, 1)}
                  </text>
                </g>
              );
            })}

            <line className="axis-line" x1={x(0)} x2={x(0)} y1={-6} y2={innerH} />
            <text className="label-2" x={x(0)} y={-14} textAnchor="middle">
              Last 5 games average
            </text>

            <line className="axis-line" x1={0} x2={innerW} y1={innerH} y2={innerH} />
            {ticks.map((t) => (
              <text key={t} className="tick tick-num" x={x(t)} y={innerH + 20} textAnchor="middle">
                {fmtSignedPct(t, 0)}
              </text>
            ))}
            <text className="label-2" x={0} y={innerH + 42} textAnchor="start">
              ← Misses by less
            </text>
            <text className="label-2" x={innerW} y={innerH + 42} textAnchor="end">
              Misses by more →
            </text>
          </g>
        </svg>
      )}
    </div>
  );
}
