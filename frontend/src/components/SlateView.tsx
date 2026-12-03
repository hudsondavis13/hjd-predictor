import { useState } from "react";
import { fetchSlate, type SlateGame } from "../api";
import { awaySpread, fmtDay, fmtKickoff, fmtSpread, groupByDay, moneylineLean, weekLabel } from "../lib/board";
import { fmtOdds, fmtPct, fmtSignedPct } from "../lib/format";
import { fmtStat } from "../lib/props";
import { teamName } from "../lib/teams";
import { useAsync } from "../lib/useAsync";
import { EmptyState } from "./EmptyState";

function odds(n: number | null): string {
  return n === null ? "—" : fmtOdds(n);
}

/** One side of a market in a sportsbook-style cell: the line on top, the price under it. */
function Cell({ line, price, label }: { line: string; price: string; label: string }) {
  return (
    <span className="bk-cell" aria-label={label}>
      <span className="bk-cell-line">{line}</span>
      <span className="bk-cell-price">{price}</span>
    </span>
  );
}

function GameRow({ g }: { g: SlateGame }) {
  const m = g.market;
  const lean = moneylineLean(g, g.model);
  const total = m.total === null ? "—" : String(m.total);
  return (
    <li>
      <a className="bk-game" href={`#game/${encodeURIComponent(g.game_id)}`}>
        <span className="bk-when">
          {g.played ? "Final" : fmtKickoff(g.gametime)}
          {g.roof && !g.played && <span className="bk-roof">{g.roof === "outdoors" ? "Outdoors" : g.roof === "open" ? "Open roof" : "Indoors"}</span>}
        </span>

        <span className="bk-teams">
          <span className="bk-team">
            <b>{g.away}</b>
            <span>{teamName(g.away)}</span>
            {g.played && <i className="bk-score">{g.away_score}</i>}
          </span>
          <span className="bk-team">
            <b>{g.home}</b>
            <span>{teamName(g.home)}</span>
            {g.played && <i className="bk-score">{g.home_score}</i>}
          </span>
        </span>

        <span className="bk-pair" role="group" aria-label="Market spread">
          <Cell line={fmtSpread(awaySpread(m.home_spread))} price={odds(m.away_spread_odds)} label={`${g.away} spread`} />
          <Cell line={fmtSpread(m.home_spread)} price={odds(m.home_spread_odds)} label={`${g.home} spread`} />
        </span>
        <span className="bk-pair" role="group" aria-label="Market moneyline">
          <Cell line={odds(m.away_moneyline)} price="" label={`${g.away} moneyline`} />
          <Cell line={odds(m.home_moneyline)} price="" label={`${g.home} moneyline`} />
        </span>
        <span className="bk-pair" role="group" aria-label="Market total">
          <Cell line={`O ${total}`} price={odds(m.over_odds)} label="Over" />
          <Cell line={`U ${total}`} price={odds(m.under_odds)} label="Under" />
        </span>

        <span className="bk-model" role="group" aria-label="Model">
          {g.model ? (
            <>
              <span className="bk-prob">
                <b>{g.away}</b> {fmtPct(g.model.away_win_prob, 0)}
              </span>
              <span className="bk-prob">
                <b>{g.home}</b> {fmtPct(g.model.home_win_prob, 0)}
              </span>
              {g.total && (
                <span className="bk-prob">
                  Total <b>{fmtStat(g.total.fair_line)}</b>
                </span>
              )}
              {lean && (
                <span className="bk-lean">
                  Leans {lean.team} {fmtSignedPct(lean.edge)}
                </span>
              )}
            </>
          ) : (
            <span className="bk-prob">No model</span>
          )}
        </span>
      </a>
    </li>
  );
}

export function SlateView() {
  const [pick, setPick] = useState<{ season: number; week: number } | null>(null);
  const slate = useAsync(() => fetchSlate(pick?.season, pick?.week), [pick?.season, pick?.week]);
  const s = slate.data;

  return (
    <section className="bk-slate" aria-labelledby="slate-title">
      <div className="bk-head">
        <h1 id="slate-title">{s ? weekLabel(s.week, s.games[0]?.game_type ?? "REG") : "This week"}</h1>
        {s && <p className="bk-sub">{s.season} season, {s.games.length} games</p>}
      </div>

      {s && (
        <div className="bk-weeks" role="tablist" aria-label="Week">
          {s.weeks.map((w) => (
            <button
              key={w.week}
              type="button"
              role="tab"
              aria-selected={w.week === s.week}
              onClick={() => setPick({ season: s.season, week: w.week })}
            >
              {w.game_type === "REG" ? w.week : weekLabel(w.week, w.game_type)}
            </button>
          ))}
        </div>
      )}

      {slate.error ? (
        <EmptyState title="Can’t load the slate">{slate.error.message}</EmptyState>
      ) : !s ? (
        <EmptyState title="Loading games" />
      ) : s.games.length === 0 ? (
        <EmptyState title="No games this week" />
      ) : (
        <>
          <p className="bk-legend">
            <span><i className="bk-dot bk-dot--market" />Market lines</span>
            <span><i className="bk-dot bk-dot--model" />Model</span>
          </p>
          {groupByDay(s.games).map((group) => (
            <div key={group.day} className="bk-day">
              <h2>{fmtDay(group.day)}</h2>
              <div className="bk-cols" aria-hidden="true">
                <span>Time</span>
                <span>Game</span>
                <span>Spread</span>
                <span>Moneyline</span>
                <span>Total</span>
                <span>Model</span>
              </div>
              <ul className="bk-list">
                {group.games.map((g) => (
                  <GameRow key={g.game_id} g={g} />
                ))}
              </ul>
            </div>
          ))}
          <p className="bk-foot">
            Market lines come from the nflverse schedule file. Model win chances are Elo ratings and the model
            total comes from each team’s scoring, both adjusted for the starting quarterbacks and the running backs,
            receivers and tight ends on the injury report (not linemen or defenders). The slate total ignores weather;
            open a game for the forecast-adjusted number. “Leans” means the model’s win chance is at least 2
            points above the market’s after removing the vig.
          </p>
        </>
      )}
    </section>
  );
}
