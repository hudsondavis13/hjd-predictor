import { useMemo, useState } from "react";
import { API_DOCS_URL, ApiError, fetchAllBets, fetchBacktest, fetchRatings } from "./api";
import { BankrollChart } from "./components/BankrollChart";
import { BetsTable } from "./components/BetsTable";
import { CalibrationChart } from "./components/CalibrationChart";
import { ClvHistogram } from "./components/ClvHistogram";
import { EmptyState } from "./components/EmptyState";
import { Hero } from "./components/Hero";
import { KpiStrip } from "./components/KpiStrip";
import { Matchup } from "./components/Matchup";
import { GameView } from "./components/GameView";
import { PropsView } from "./components/PropsView";
import { SlateView } from "./components/SlateView";
import { SegmentedControl } from "./components/SegmentedControl";
import { ThemeToggle } from "./components/ThemeToggle";
import {
  bankrollCurve,
  computeKpis,
  filterBySeason,
  seasonsIn,
  worstCalibrationGap,
  type SeasonFilter,
} from "./lib/stats";
import { useAsync } from "./lib/useAsync";
import { EdgesView } from "./components/EdgesView";
import { PropsByGame } from "./components/PropsByGame";
import { useRoute } from "./lib/useHashView";

const START_BANKROLL = 1000;

export default function App() {
  const bets = useAsync(fetchAllBets, []);
  const backtest = useAsync(fetchBacktest, []);
  const ratings = useAsync(fetchRatings, []);
  const [season, setSeason] = useState<SeasonFilter>("all");
  const route = useRoute();
  const view = route.name;

  const all = useMemo(() => bets.data ?? [], [bets.data]);
  const seasons = useMemo(() => seasonsIn(all), [all]);
  const filtered = useMemo(() => filterBySeason(all, season), [all, season]);
  const kpis = useMemo(() => computeKpis(filtered), [filtered]);
  const curve = useMemo(() => bankrollCurve(filtered, START_BANKROLL), [filtered]);
  const clvPts = useMemo(
    () => filtered.map((b) => b.clv).filter((c): c is number => c !== null).map((c) => c * 100),
    [filtered],
  );

  const unreachable = [bets, backtest, ratings].some((s) => s.error instanceof ApiError && s.error.status === 0);
  const b = backtest.data;
  const eloGap = b ? worstCalibrationGap(b.calibration) : null;
  const marketGap = b ? worstCalibrationGap(b.market_calibration) : null;

  return (
    <>
      <header className="topbar">
        <div className="brand">
          <span className="brand-name">HJD Predictor</span>
          <span className="brand-sub">NFL betting analytics</span>
        </div>
        <nav className="nav" aria-label="Sections">
          <a href="#slate" aria-current={view === "slate" || view === "game" ? "page" : undefined}>
            Games
          </a>
          <a href="#edges" aria-current={view === "edges" ? "page" : undefined}>
            Edges
          </a>
          <a href="#props" aria-current={view === "props" ? "page" : undefined}>
            Props
          </a>
          <a href="#lookup" aria-current={view === "lookup" ? "page" : undefined}>
            Player lookup
          </a>
          <a href="#model" aria-current={view === "model" ? "page" : undefined}>
            Model and bets
          </a>
        </nav>
        <ThemeToggle />
      </header>

      <main className="page">
        {route.name === "slate" ? (
          <SlateView />
        ) : route.name === "game" ? (
          <GameView id={route.id} />
        ) : view === "edges" ? (
          <EdgesView />
        ) : view === "props" ? (
          <PropsByGame />
        ) : view === "lookup" ? (
          <PropsView ratings={ratings} />
        ) : (
          <>
        {unreachable && (
          <div className="notice" role="alert">
            <strong>Can’t reach the API.</strong> Start it from the project folder with{" "}
            <code>uvicorn app.main:app --reload</code>, then refresh this page.
          </div>
        )}

        <Hero backtest={backtest} />

        <section className="section" aria-labelledby="calibration-title">
          <div className="section-head">
            <h2 id="calibration-title">Are the probabilities honest?</h2>
            <p className="lede">
              A good predictor is not only right often. When it says 70%, it should be right about 70% of the time.
            </p>
          </div>
          <div className="grid-2 grid-2--even" style={{ marginTop: 0 }}>
            {b ? (
              <CalibrationChart elo={b.calibration} market={b.market_calibration} busy={backtest.loading} />
            ) : (
              <EmptyState title={backtest.error ? "No calibration data" : "Loading calibration"} />
            )}
            <div className="guide">
              <h3>How to read it</h3>
              <p>
                Take every game where a predictor gave the home team a 70% chance. If it is honest, the home team wins
                about 70% of them. Dots on the diagonal mean it is.
              </p>
              {eloGap !== null && marketGap !== null && (
                <p>
                  In groups of 100 or more games, the <strong>Elo model</strong> is off by up to{" "}
                  <strong>{(eloGap * 100).toFixed(1)} points</strong>. The <strong>closing line</strong> is off by up to{" "}
                  <strong>{(marketGap * 100).toFixed(1)} points</strong>.
                </p>
              )}
              <p>Small groups, like the lopsided ones at either end, bounce around more. Hover a dot to see how many games it holds.</p>
            </div>
          </div>
        </section>

        <section className="section" aria-labelledby="results-title">
          <div className="section-head">
            <h2 id="results-title">Simulated betting results</h2>
            <p className="lede">
              Paper trades on real NFL results and historical moneylines, placed whenever the Elo model saw an edge of 3%
              or more. Bet-time prices are the closing line plus small random noise. None of these are real wagers.
            </p>
          </div>

          {bets.error && !bets.data ? (
            <EmptyState title="Couldn’t load bets">{bets.error.message}</EmptyState>
          ) : !bets.data ? (
            <EmptyState title="Loading bets" />
          ) : all.length === 0 ? (
            <EmptyState title="No bets yet">
              Run <code>python scripts/seed_demo.py</code> to load simulated bets, or add your own in the API docs.
            </EmptyState>
          ) : (
            <>
              <div className="filters">
                <span className="filters-label">Season</span>
                <SegmentedControl<SeasonFilter>
                  label="Season"
                  value={season}
                  onChange={setSeason}
                  options={[
                    { value: "all", label: "All" },
                    ...seasons.map((s) => ({ value: s, label: String(s) })),
                  ]}
                />
              </div>

              <KpiStrip kpis={kpis} />

              <div className="grid-2">
                <BankrollChart points={curve} start={START_BANKROLL} busy={bets.loading} />
                <ClvHistogram values={clvPts} beatRate={kpis.beatCloseRate} busy={bets.loading} />
              </div>

              <div className="table-block">
                <header>
                  <h3>All bets</h3>
                </header>
                <BetsTable bets={filtered} />
              </div>
            </>
          )}
        </section>

        <section className="section" aria-labelledby="matchup-title">
          <div className="section-head">
            <h2 id="matchup-title">Try a matchup</h2>
            <p className="lede">
              Pick two teams to see the model’s win chances. Add a sportsbook price to check whether the model finds an
              edge.
            </p>
          </div>
          <div style={{ maxWidth: 640 }}>
            <Matchup ratings={ratings} />
          </div>
        </section>
          </>
        )}

        <footer className="footer">
          <p>
            HJD Predictor is a portfolio project. Nothing here is betting advice. The Elo model does not beat the closing line,
            and the props model has never been tested against real prop lines.
          </p>
          <p>
            Game results, player stats, and historical odds come from{" "}
            <a href="https://github.com/nflverse/nfldata">nflverse</a>, and forecasts from{" "}
            <a href="https://open-meteo.com">Open-Meteo</a>. The data is served by the{" "}
            <a href={API_DOCS_URL}>HJD Predictor API</a>.
          </p>
        </footer>
      </main>
    </>
  );
}
