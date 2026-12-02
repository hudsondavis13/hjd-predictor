import { useState } from "react";
import { ApiError, fetchPropsBacktest, type PropsMarketKey, type Ratings } from "../api";
import { fmtNumber, fmtPct, fmtSignedPct } from "../lib/format";
import { averageImprovement, MARKET_META, MARKET_ORDER, relativeError, totalGames } from "../lib/props";
import { useAsync, type AsyncState } from "../lib/useAsync";
import { CalibrationChart, type CalibrationCopy } from "./CalibrationChart";
import { ChartFrame } from "./ChartFrame";
import { EmptyState } from "./EmptyState";
import { Key } from "./Key";
import { PlayerLookup } from "./PlayerLookup";
import { PropsErrorPlot } from "./PropsErrorPlot";
import { SegmentedControl } from "./SegmentedControl";

const PROPS_COPY: CalibrationCopy = {
  primary: "Props model",
  secondary: "",
  secondaryLegend: "",
  outcome: "went over",
  unit: "player games",
  x: "Predicted chance of going over",
  y: "Actually went over",
  subtitle:
    "Each dot groups player games by the over chance the model gave them against a line set at the player’s recent median. Bigger dots hold more games. The closer to the diagonal, the more honest the probabilities.",
  aria: "Calibration chart comparing the model’s predicted chance of going over with how often players actually did. Use the arrow keys to read each point, or switch to the table view.",
};

export function PropsView({ ratings }: { ratings: AsyncState<Ratings> }) {
  const backtest = useAsync(fetchPropsBacktest, []);
  const [market, setMarket] = useState<PropsMarketKey>("rushing_yards");
  const b = backtest.data;
  const s = b?.markets[market];
  const unreachable = backtest.error instanceof ApiError && backtest.error.status === 0;

  return (
    <>
      {unreachable && (
        <div className="notice" role="alert">
          <strong>Can’t reach the API.</strong> Start it from the project folder with{" "}
          <code>uvicorn app.main:app --reload</code>, then refresh this page.
        </div>
      )}

      <section className="hero" aria-labelledby="props-title">
        <div className="hero-copy">
          <h1 id="props-title">
            {b
              ? `The props model misses by ${fmtPct(averageImprovement(b), 0)} less than a recent-games average.`
              : backtest.error
                ? "The props backtest isn’t available yet."
                : "Testing the props model."}
          </h1>
          {b ? (
            <>
              <p>
                Walk-forward test on {fmtNumber(totalGames(b))} player games across four stats, {b.markets.passing_yards.first_season}{" "}
                to {b.markets.passing_yards.last_season}. Every game is projected using only what was known before it.
              </p>
              <p>
                It is measured against simple averages, not sportsbook lines. Free historical prop lines don’t exist, so
                whether it beats a real line is still untested.
              </p>
            </>
          ) : backtest.error ? (
            <p>
              {backtest.error instanceof ApiError && backtest.error.status === 503
                ? backtest.error.message
                : backtest.error.message}
            </p>
          ) : (
            <p>Replaying every player game since 2006 in order.</p>
          )}
        </div>

        <div>
          {b ? (
            <ChartFrame
              title="How far off the projections are"
              subtitle="Average miss compared with the last five games average. Left of zero is more accurate."
              table={{
                columns: ["Stat", "Model miss", "Without team data", "Last 5 avg miss", "Season avg", "Position avg"],
                rows: MARKET_ORDER.map((m) => {
                  const e = b.markets[m].errors;
                  const dp = m === "receptions" ? 2 : 1;
                  return [
                    MARKET_META[m].label,
                    `${e.model.mae.toFixed(dp)} (${fmtSignedPct(relativeError(b.markets[m], "model"))})`,
                    e.model_player_only.mae.toFixed(dp),
                    e.last5.mae.toFixed(dp),
                    e.season_avg.mae.toFixed(dp),
                    e.position_mean.mae.toFixed(dp),
                  ];
                }),
              }}
              legend={
                <>
                  <span className="legend-item">
                    <Key color="var(--series-elo)" shape="dot" /> Model
                  </span>
                  <span className="legend-item">
                    <Key color="var(--series-base)" shape="dot" /> Season average
                  </span>
                  <span className="legend-item">
                    <Key color="var(--series-base)" shape="ring" /> Position average
                  </span>
                </>
              }
              busy={backtest.loading}
            >
              <PropsErrorPlot backtest={b} />
            </ChartFrame>
          ) : (
            <EmptyState title={backtest.error ? "No backtest to show" : "Loading backtest"} />
          )}
        </div>
      </section>

      <section className="section" aria-labelledby="lookup-title">
        <div className="section-head">
          <h2 id="lookup-title">Set a fair line for a player</h2>
          <p className="lede">
            Pick a player and a stat. The model projects his next game and gives the line where over and under are
            equally likely. Add a sportsbook line to see the chance of each side.
          </p>
        </div>
        <PlayerLookup ratings={ratings} />
      </section>

      <section className="section" aria-labelledby="props-calibration-title">
        <div className="section-head">
          <h2 id="props-calibration-title">Are the over and under chances honest?</h2>
          <p className="lede">
            With no real lines to test against, each player is tested against a stand-in line at the median of his last
            eight games. A good model’s “60% over” should go over about 60% of the time.
          </p>
        </div>

        <div className="filters">
          <span className="filters-label">Stat</span>
          <SegmentedControl<PropsMarketKey>
            label="Stat"
            value={market}
            onChange={setMarket}
            options={MARKET_ORDER.map((m) => ({ value: m, label: MARKET_META[m].short }))}
          />
        </div>

        <div className="grid-2 grid-2--even" style={{ marginTop: 0 }}>
          {s ? (
            <CalibrationChart elo={s.calibration} copy={PROPS_COPY} busy={backtest.loading} />
          ) : (
            <EmptyState title={backtest.error ? "No calibration data" : "Loading calibration"} />
          )}
          <div className="guide">
            <h3>What to take from it</h3>
            {s && (
              <>
                <p>
                  Across {fmtNumber(s.n)} player games, the {MARKET_META[market].label.toLowerCase()} over chances score{" "}
                  <strong>{fmtPct(s.brier_skill, 1)} better</strong> than always guessing the usual over rate of{" "}
                  {fmtPct(s.over_rate, 0)}. That is a small but steady edge over a plain average.
                </p>
                <p>
                  {(() => {
                    const dp = market === "receptions" ? 2 : 1;
                    const before = s.errors.model_player_only.mae;
                    const after = s.errors.model.mae;
                    return before - after >= before * 0.003
                      ? `Adding each team’s run and pass efficiency shaved the average miss from ${before.toFixed(dp)} to ${after.toFixed(dp)}.`
                      : `Adding each team’s run and pass efficiency barely changed the average miss for this stat (${after.toFixed(dp)}).`;
                  })()}
                </p>
              </>
            )}
            <p>
              Over rates sit below 50% because a few huge games pull averages up while most games land lower. Sportsbooks
              know that too, which is why a stand-in line is not a market test.
            </p>
          </div>
        </div>
      </section>
    </>
  );
}
