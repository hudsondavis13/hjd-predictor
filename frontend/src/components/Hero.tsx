import { fmtLogLoss, fmtNumber } from "../lib/format";
import type { Backtest } from "../api";
import type { AsyncState } from "../lib/useAsync";
import { ApiError } from "../api";
import { ChartFrame } from "./ChartFrame";
import { EmptyState } from "./EmptyState";
import { Key } from "./Key";
import { LogLossPlot } from "./LogLossPlot";

function Headline({ backtest }: { backtest: AsyncState<Backtest> }) {
  const b = backtest.data;
  if (!b) {
    return <>{backtest.error ? "The backtest isn’t available yet." : "Testing the model against the market."}</>;
  }
  const gap = b.elo_log_loss - b.market_log_loss;
  if (gap > 0.0005) return <>The Elo model trails the closing line by {gap.toFixed(3)} log loss.</>;
  if (gap < -0.0005) return <>The Elo model beats the closing line by {Math.abs(gap).toFixed(3)} log loss.</>;
  return <>The Elo model matches the closing line.</>;
}

function Explainer({ backtest }: { backtest: AsyncState<Backtest> }) {
  const b = backtest.data;
  if (b) {
    const gain = b.baseline_log_loss - b.elo_log_loss;
    return (
      <>
        <p>
          Walk-forward test on {fmtNumber(b.games_scored)} NFL games from {b.first_season} to {b.last_season}. Every game
          is predicted using only what was known before kickoff, then the model learns from the result.
        </p>
        <p>
          That is {gain.toFixed(3)} better than always guessing the home-win rate. The sportsbook’s closing price, with
          the vig removed, is still sharper.
        </p>
      </>
    );
  }
  if (backtest.error) {
    const e = backtest.error;
    const hint =
      e instanceof ApiError && e.status === 0 ? (
        <>
          Start the API with <code>uvicorn app.main:app --reload</code>, then refresh.
        </>
      ) : (
        e.message
      );
    return <p>{hint}</p>;
  }
  return <p>Replaying every game since 2006 in order.</p>;
}

export function Hero({ backtest }: { backtest: AsyncState<Backtest> }) {
  const b = backtest.data;
  const rows = b
    ? [
        { label: "Home-win rate", value: b.baseline_log_loss, color: "var(--series-base)" },
        { label: "Elo model", value: b.elo_log_loss, color: "var(--series-elo)" },
        { label: "Closing line", value: b.market_log_loss, color: "var(--series-market)" },
      ]
    : [];

  return (
    <section className="hero" aria-labelledby="hero-title">
      <div className="hero-copy">
        <h1 id="hero-title">
          <Headline backtest={backtest} />
        </h1>
        <Explainer backtest={backtest} />
      </div>

      <div>
        {b ? (
          <ChartFrame
            title="Log loss by predictor"
            subtitle="Lower is better. It scores how much probability each predictor put on what actually happened."
            table={{
              columns: ["Predictor", "Log loss", "Brier score"],
              rows: [
                ["Home-win rate", fmtLogLoss(b.baseline_log_loss), "—"],
                ["Elo model", fmtLogLoss(b.elo_log_loss), fmtLogLoss(b.elo_brier)],
                ["Closing line, vig removed", fmtLogLoss(b.market_log_loss), fmtLogLoss(b.market_brier)],
              ],
            }}
            legend={
              <>
                <span className="legend-item">
                  <Key color="var(--series-elo)" shape="dot" /> Elo model
                </span>
                <span className="legend-item">
                  <Key color="var(--series-market)" shape="dot" /> Closing line
                </span>
                <span className="legend-item">
                  <Key color="var(--series-base)" shape="dot" /> Home-win rate
                </span>
              </>
            }
            busy={backtest.loading}
          >
            <LogLossPlot rows={rows} />
          </ChartFrame>
        ) : (
          <EmptyState title={backtest.error ? "No backtest to show" : "Loading backtest"}>
            {backtest.error && backtest.error instanceof ApiError && backtest.error.status === 503
              ? backtest.error.message
              : undefined}
          </EmptyState>
        )}
      </div>
    </section>
  );
}
