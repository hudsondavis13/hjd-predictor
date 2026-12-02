import { scaleBand, scaleLinear } from "d3-scale";
import type { PropsGame } from "../api";
import { fmtStat } from "../lib/props";
import { useWidth } from "../lib/useWidth";
import { ChartFrame } from "./ChartFrame";
import { Key } from "./Key";

const M = { top: 22, right: 12, bottom: 44, left: 40 };
const HEIGHT = 250;

interface Props {
  games: PropsGame[];
  projection: number;
  line: number | null;
  unit: string;
  title: string;
}

/** The player's most recent games as bars from zero, with the model's projection and any line drawn across. */
export function RecentGamesChart({ games, projection, line, unit, title }: Props) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const innerW = Math.max(0, width - M.left - M.right);
  const innerH = HEIGHT - M.top - M.bottom;
  const top = Math.max(1, ...games.map((g) => g.value), projection, line ?? 0) * 1.12;
  const x = scaleBand<number>().domain(games.map((_, i) => i)).range([0, innerW]).paddingInner(0.28).paddingOuter(0.1);
  const y = scaleLinear().domain([0, top]).range([innerH, 0]).nice(4);
  const ticks = y.ticks(4);
  const bw = Math.min(x.bandwidth(), 44);

  return (
    <ChartFrame
      title={title}
      subtitle="The games the projection starts from. Newer games count for more."
      table={{
        columns: ["Game", "Opponent", unit],
        rows: games.map((g) => [`${g.season} week ${g.week}`, g.opponent, fmtStat(g.value, 0)]),
      }}
      legend={
        <>
          <span className="legend-item">
            <Key color="var(--series-base)" shape="box" /> Actual
          </span>
          <span className="legend-item">
            <Key color="var(--series-elo)" shape="line" /> Projection {fmtStat(projection)}
          </span>
          {line !== null && (
            <span className="legend-item">
              <Key color="var(--series-market)" shape="line" /> Your line {fmtStat(line)}
            </span>
          )}
        </>
      }
    >
      <div ref={ref} className="chart-canvas" style={{ height: HEIGHT }}>
        {width > 0 && (
          <svg
            width={width}
            height={HEIGHT}
            role="img"
            aria-label={`Last ${games.length} games: ${games.map((g) => fmtStat(g.value, 0)).join(", ")} ${unit}. The projection is ${fmtStat(projection)}${line !== null ? ` and the line is ${fmtStat(line)}` : ""}.`}
          >
            <g transform={`translate(${M.left},${M.top})`}>
              {ticks.map((t) => (
                <g key={t}>
                  <line className="grid-line" x1={0} x2={innerW} y1={y(t)} y2={y(t)} />
                  <text className="tick tick-num" x={-8} y={y(t)} dy="0.32em" textAnchor="end">
                    {t}
                  </text>
                </g>
              ))}

              {games.map((g, i) => {
                const cx = (x(i) ?? 0) + x.bandwidth() / 2;
                const h = innerH - y(g.value);
                return (
                  <g key={`${g.season}-${g.week}`}>
                    <rect
                      x={cx - bw / 2}
                      y={y(g.value)}
                      width={bw}
                      height={Math.max(0, h)}
                      rx={3}
                      fill="var(--series-base)"
                    >
                      <title>{`${g.season} week ${g.week} vs ${g.opponent}: ${fmtStat(g.value, 0)} ${unit}`}</title>
                    </rect>
                    <text
                      className="label-ink tick-num"
                      x={cx}
                      y={y(g.value) - 6}
                      textAnchor="middle"
                      stroke="var(--surface)"
                      strokeWidth={4}
                      paintOrder="stroke"
                    >
                      {fmtStat(g.value, 0)}
                    </text>
                    <text className="tick" x={cx} y={innerH + 18} textAnchor="middle">
                      Wk {g.week}
                    </text>
                    <text className="tick" x={cx} y={innerH + 33} textAnchor="middle">
                      {g.opponent}
                    </text>
                  </g>
                );
              })}

              <line x1={0} x2={innerW} y1={y(projection)} y2={y(projection)} stroke="var(--series-elo)" strokeWidth={2} />
              {line !== null && (
                <line
                  x1={0}
                  x2={innerW}
                  y1={y(line)}
                  y2={y(line)}
                  stroke="var(--series-market)"
                  strokeWidth={2}
                  strokeDasharray="6 4"
                />
              )}
              <line className="axis-line" x1={0} x2={innerW} y1={innerH} y2={innerH} />
            </g>
          </svg>
        )}
      </div>
    </ChartFrame>
  );
}
