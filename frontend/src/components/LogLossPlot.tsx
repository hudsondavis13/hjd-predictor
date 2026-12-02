import { scaleLinear } from "d3-scale";
import { fmtLogLoss } from "../lib/format";
import { useWidth } from "../lib/useWidth";

export interface PlotRow {
  label: string;
  value: number;
  color: string;
}

const ROW_H = 46;
const M = { top: 4, right: 56, bottom: 30, left: 116 };

/**
 * Dot plot of log loss. The axis does not start at zero (the differences
 * would vanish), so it is a dot plot rather than a bar chart, and every
 * value is labeled directly.
 */
export function LogLossPlot({ rows }: { rows: PlotRow[] }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const innerW = Math.max(0, width - M.left - M.right);
  const innerH = rows.length * ROW_H;
  const height = M.top + innerH + M.bottom;

  const values = rows.map((r) => r.value);
  const lo = Math.floor((Math.min(...values) - 0.01) * 100) / 100;
  const hi = Math.ceil((Math.max(...values) + 0.01) * 100) / 100;
  const x = scaleLinear().domain([lo, hi]).range([0, innerW]);
  const ticks = x.ticks(Math.max(2, Math.floor(innerW / 80)));

  return (
    <div ref={ref} className="chart-canvas" style={{ height }}>
      {width > 0 && (
        <svg width={width} height={height} role="img" aria-label="Log loss for each predictor; lower is better.">
          <g transform={`translate(${M.left},${M.top})`}>
            {rows.map((r, i) => {
              const cy = i * ROW_H + ROW_H / 2;
              return (
                <g key={r.label}>
                  <line className="grid-line" x1={0} x2={innerW} y1={cy} y2={cy} />
                  <text className="row-label" x={-14} y={cy} dy="0.32em" textAnchor="end">
                    {r.label}
                  </text>
                  <circle cx={x(r.value)} cy={cy} r={6} fill={r.color} className="ring" />
                  <circle cx={x(r.value)} cy={cy} r={16} fill="transparent">
                    <title>{`${r.label}: ${fmtLogLoss(r.value)}`}</title>
                  </circle>
                  <text className="label-ink tick-num" x={x(r.value) + 14} y={cy} dy="0.32em">
                    {fmtLogLoss(r.value)}
                  </text>
                </g>
              );
            })}
            <line className="axis-line" x1={0} x2={innerW} y1={innerH} y2={innerH} />
            {ticks.map((t) => (
              <text key={t} className="tick tick-num" x={x(t)} y={innerH + 20} textAnchor="middle">
                {t.toFixed(2)}
              </text>
            ))}
          </g>
        </svg>
      )}
    </div>
  );
}
