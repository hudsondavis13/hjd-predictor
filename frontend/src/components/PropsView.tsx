import { useState } from "react";
import { ApiError, fetchPropsBacktest, type PropsBacktest, type PropsMarketKey, type Ratings } from "../api";
import { fmtNumber, fmtPct, fmtSignedPct } from "../lib/format";
import { averageImprovement, MARKET_META, MARKET_ORDER, relativeError, totalGames } from "../lib/props";
import { useAsync, type AsyncState } from "../lib/useAsync";
import { CalibrationChart, type CalibrationCopy } from "./CalibrationChart";
import { ChartFrame, DataTable } from "./ChartFrame";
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

      <section className="section" aria-labelledby="weather-title">
        <div className="section-head">
          <h2 id="weather-title">Does weather matter?</h2>
          <p className="lede">
            Wind, cold and rain make passing harder, and the bigger the wind or the heavier the rain, the bigger the
            adjustment. The model learns the size of each effect from past games, then applies it to the forecast for
            the next game. Domes and closed roofs are never adjusted.
          </p>
        </div>

        {b ? (
          <>
            {!b.rain_loaded && (
              <p className="note">
                Rain history isn’t loaded yet, so rain isn’t in the model. Run{" "}
                <code>python scripts/fetch_weather_history.py</code> once, then restart the API.
              </p>
            )}
            <div className="grid-2 grid-2--even" style={{ marginTop: 0 }}>
              <div className="table-block">
                <header>
                  <h3>Quarterback passing yards by conditions</h3>
                </header>
                <DataTable
                  columns={["Conditions", "Games", "Off before weather", "Off with weather"]}
                  rows={[...b.markets.passing_yards.weather_impact.wind_bands, ...b.markets.passing_yards.weather_impact.rain_bands].map((band) => [
                    band.label,
                    fmtNumber(band.n),
                    fmtSigned(band.bias_without),
                    fmtSigned(band.bias_with),
                  ])}
                />
              </div>
              <div className="guide">
                <h3>What the test found</h3>
                <p>
                  “Off” is the average of actual minus projected yards, so a negative number means the model was too
                  high. Light conditions barely move it, and the miss grows as wind and rain get heavier. That is the
                  pattern the weather terms are fitted to remove.
                </p>
                <p>{impactSummary(b)}</p>
                <p>
                  The test uses the weather that actually happened. A real forecast is off by a few degrees and miles
                  per hour. Adding that kind of error in testing kept most of the gain.
                </p>
              </div>
            </div>
            <div className="table-block" style={{ marginTop: "var(--space-4, 24px)" }}>
              <header>
                <h3>Windy, freezing or rainy games, with and without weather</h3>
              </header>
              <DataTable
                columns={["Stat", "Games", "Miss without", "Miss with", "Used"]}
                rows={MARKET_ORDER.map((m) => {
                  const w = b.markets[m].weather_impact;
                  const used = m !== "rushing_yards";
                  const dp = m === "receptions" ? 2 : 1;
                  return [
                    MARKET_META[m].label,
                    `${fmtNumber(w.adverse_n)} (${fmtPct(w.adverse_share, 0)})`,
                    w.adverse_mae_without === null ? "—" : w.adverse_mae_without.toFixed(dp),
                    !used || w.adverse_mae_with === null ? "—" : w.adverse_mae_with.toFixed(dp),
                    used ? "Yes" : "No",
                  ];
                })}
              />
              <p className="table-note">
                Adverse means wind of 15 mph or more, 32°F or colder, or steady rain (0.1 inch or more), outdoors.
              </p>
            </div>
          </>
        ) : (
          <EmptyState title={backtest.error ? "No weather results" : "Loading weather results"} />
        )}
      </section>

      <section className="section" aria-labelledby="role-title">
        <div className="section-head">
          <h2 id="role-title">Does a changing role matter?</h2>
          <p className="lede">
            Yardage lags behind role. When a player’s share of his team’s offensive snaps jumps or drops, his old
            numbers no longer describe him. The model compares his snap share over the last two games with his usual
            share and adjusts the projection, by an amount it learns from past games.
          </p>
        </div>
        {b ? (
          <>
            {!b.snaps_loaded && (
              <p className="note">
                Snap counts aren’t loaded yet, so role isn’t in the model. Run{" "}
                <code>python scripts/fetch_snap_counts.py</code> once, then restart the API.
              </p>
            )}
            <div className="grid-2 grid-2--even" style={{ marginTop: 0 }}>
              <div className="table-block">
                <header>
                  <h3>Average miss when his role is changing</h3>
                </header>
                <DataTable
                  columns={["Stat", "Role", "Games", "Off before", "Off with role"]}
                  rows={MARKET_ORDER.flatMap((m) =>
                    b.markets[m].snap_impact.bands
                      .filter((band) => !band.label.startsWith("Steady"))
                      .map((band) => {
                        const dp = m === "receptions" ? 2 : 1;
                        return [
                          MARKET_META[m].label,
                          band.label.startsWith("Role growing") ? "Growing" : "Shrinking",
                          fmtNumber(band.n),
                          fmtSigned(band.bias_without, dp),
                          fmtSigned(band.bias_with, dp),
                        ];
                      }),
                  )}
                />
              </div>
              <div className="guide">
                <h3>What the test found</h3>
                <p>
                  “Off” is actual minus projected, so a positive number means the model was too low. Growing and
                  shrinking means snap share up or down by 10 points or more against his usual. Before the role input,
                  the model was too low for players gaining snaps and too high for players losing them. The input
                  closes most of that gap.
                </p>
                <p>
                  Snap counts only start in 2012, and they describe past games. A player ruled out for this week
                  isn’t visible to the model.
                </p>
              </div>
            </div>
          </>
        ) : (
          <EmptyState title={backtest.error ? "No role results" : "Loading role results"} />
        )}
      </section>

      <section className="section" aria-labelledby="injury-title">
        <div className="section-head">
          <h2 id="injury-title">Do injuries matter?</h2>
          <p className="lede">
            The final injury report tells the model two things: whether the player himself is questionable, and which
            teammates are out: at his position, his quarterback, and other pass catchers. When a starter is out, his snaps
            and touches go to the players behind him, and the model learns how much from past games. Run the projection after the last report of the week
            to use it fully.
          </p>
        </div>
        {b ? (
          <>
            {!b.injuries_loaded && (
              <p className="note">
                Injury reports aren’t loaded yet, so injuries aren’t in the model. Run{" "}
                <code>python scripts/fetch_injuries.py</code>, then restart the API.
              </p>
            )}
            <div className="grid-2 grid-2--even" style={{ marginTop: 0 }}>
              <div className="table-block">
                <header>
                  <h3>Average miss when the injury report matters</h3>
                </header>
                <DataTable
                  columns={["Stat", "Situation", "Games", "Off before", "Off with injuries"]}
                  rows={MARKET_ORDER.flatMap((m) =>
                    b.markets[m].injury_impact.bands
                      .filter((band) => !band.label.startsWith("No relevant"))
                      .map((band) => {
                        const dp = m === "receptions" ? 2 : 1;
                        return [
                          MARKET_META[m].label,
                          band.label,
                          fmtNumber(band.n),
                          fmtSigned(band.bias_without, dp),
                          fmtSigned(band.bias_with, dp),
                        ];
                      }),
                  )}
                />
              </div>
              <div className="guide">
                <h3>What the test found</h3>
                <p>
                  “Off” is actual minus projected, so a positive number means the model was too low. Each projection in
                  the test uses only the report that was posted before that game. The gap closes most for quarterbacks
                  whose own starter is out and for players listed questionable who still played. It closes only part
                  of the way for backups taking over from an injured starter. A missing quarterback helps the
                  receiving projections a little, and a missing receiver or back barely moves anyone else’s.
                </p>
                <p>
                  Only some games are affected, so overall accuracy moves a little. The gain is concentrated in the
                  games where the report said something. Injury status is only as current as the last report loaded.
                </p>
              </div>
            </div>
          </>
        ) : (
          <EmptyState title={backtest.error ? "No injury results" : "Loading injury results"} />
        )}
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

function fmtSigned(v: number, dp = 1): string {
  return `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(dp)}`;
}

/** One data-driven sentence on where adjusting for weather helped, from the adverse-game errors. */
function impactSummary(b: PropsBacktest): string {
  const helped: string[] = [];
  const flat: string[] = [];
  for (const m of MARKET_ORDER) {
    const w = b.markets[m].weather_impact;
    if (m === "rushing_yards" || w.adverse_mae_with === null || w.adverse_mae_without === null) continue;
    const gain = (w.adverse_mae_without - w.adverse_mae_with) / w.adverse_mae_without;
    (gain >= 0.01 ? helped : flat).push(MARKET_META[m].label.toLowerCase());
  }
  const parts: string[] = [];
  if (helped.length) parts.push(`Adjusting for weather cut the miss in bad-weather games for ${helped.join(", ")}.`);
  if (flat.length) parts.push(`It barely moved ${flat.join(", ")}.`);
  parts.push("Rushing yards didn’t improve, so the model leaves weather out there.");
  return parts.join(" ");
}
