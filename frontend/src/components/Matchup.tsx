import { useEffect, useMemo, useState } from "react";
import { fetchDevig, fetchKelly, fetchPrediction, type Devig, type Kelly, type Prediction, type Ratings } from "../api";
import { fmtMoney, fmtNumber, fmtOdds, fmtPct, fmtSignedPct, parseOdds } from "../lib/format";
import { teamName } from "../lib/teams";
import { useAsync, type AsyncState } from "../lib/useAsync";
import { EmptyState } from "./EmptyState";

const BANKROLL = 1000;

interface PriceCheck {
  devig: Devig;
  home: Kelly;
  away: Kelly;
}

function tone(n: number): string {
  if (n === 0) return "";
  return n > 0 ? "is-pos" : "is-neg";
}

export function Matchup({ ratings }: { ratings: AsyncState<Ratings> }) {
  const teams = ratings.data?.teams;
  const [home, setHome] = useState("");
  const [away, setAway] = useState("");
  const [neutral, setNeutral] = useState(false);
  const [homeOdds, setHomeOdds] = useState("");
  const [awayOdds, setAwayOdds] = useState("");

  // Start on a recognizable matchup once the team list arrives.
  useEffect(() => {
    if (!teams || teams.length < 2 || home || away) return;
    const codes = teams.map((t) => t.team);
    setHome(codes.includes("KC") ? "KC" : codes[0]);
    setAway(codes.includes("BUF") ? "BUF" : codes[1]);
  }, [teams, home, away]);

  const options = useMemo(
    () => [...(teams ?? [])].sort((a, b) => teamName(a.team).localeCompare(teamName(b.team))),
    [teams],
  );

  const ready = home !== "" && away !== "" && home !== away;
  const pred = useAsync<Prediction | null>(
    () => (ready ? fetchPrediction(home, away, neutral) : Promise.resolve(null)),
    [home, away, neutral, ready],
  );

  const hOdds = parseOdds(homeOdds);
  const aOdds = parseOdds(awayOdds);
  const price = useAsync<PriceCheck | null>(async () => {
    if (!pred.data || hOdds === null || aOdds === null) return null;
    const [devig, kh, ka] = await Promise.all([
      fetchDevig(hOdds, aOdds),
      fetchKelly(BANKROLL, pred.data.home_win_prob, hOdds),
      fetchKelly(BANKROLL, pred.data.away_win_prob, aOdds),
    ]);
    return { devig, home: kh, away: ka };
  }, [pred.data, hOdds, aOdds]);

  if (ratings.error) {
    return <EmptyState title="Team list unavailable">{ratings.error.message}</EmptyState>;
  }
  if (!teams) return <EmptyState title="Loading teams" />;

  const rank = (code: string) => teams.findIndex((t) => t.team === code) + 1;
  const p = pred.data;
  const homeIsFavorite = p ? p.home_win_prob >= p.away_win_prob : true;
  const oddsTyped = (homeOdds !== "" && hOdds === null) || (awayOdds !== "" && aOdds === null);

  const side = (code: string, prob: number, fair: number, rating: number, label: string) => (
    <div className="pred-row" key={label}>
      <span className="pred-team">{teamName(code)}</span>
      <span className="pred-prob">{fmtPct(prob)}</span>
      <span className="pred-meta">
        {label}, fair price {fmtOdds(fair)}, rating {fmtNumber(rating)} (#{rank(code)} of {teams.length})
      </span>
    </div>
  );

  return (
    <div className="matchup">
      <div className="pickers">
        <div className="field">
          <label htmlFor="home-team">Home team</label>
          <select id="home-team" value={home} onChange={(e) => setHome(e.target.value)}>
            {options.map((t) => (
              <option key={t.team} value={t.team}>
                {teamName(t.team)}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="away-team">Away team</label>
          <select id="away-team" value={away} onChange={(e) => setAway(e.target.value)}>
            {options.map((t) => (
              <option key={t.team} value={t.team}>
                {teamName(t.team)}
              </option>
            ))}
          </select>
        </div>
        <label className="check">
          <input type="checkbox" checked={neutral} onChange={(e) => setNeutral(e.target.checked)} />
          Neutral site, no home-field edge
        </label>
      </div>

      {home !== "" && home === away ? (
        <EmptyState title="Pick two different teams" />
      ) : p ? (
        <div className="pred" style={{ opacity: pred.loading ? 0.55 : 1 }}>
          {side(p.home, p.home_win_prob, p.home_fair_odds, p.home_rating, neutral ? "Neutral site" : "Home")}
          {side(p.away, p.away_win_prob, p.away_fair_odds, p.away_rating, "Away")}
          <div
            className="pbar"
            role="img"
            aria-label={`${teamName(p.home)} ${fmtPct(p.home_win_prob)}, ${teamName(p.away)} ${fmtPct(p.away_win_prob)}`}
          >
            <span style={{ flexGrow: p.home_win_prob, background: homeIsFavorite ? "var(--series-elo)" : "var(--series-base)" }} />
            <span style={{ flexGrow: p.away_win_prob, background: homeIsFavorite ? "var(--series-base)" : "var(--series-elo)" }} />
          </div>
        </div>
      ) : pred.error ? (
        <EmptyState title="No prediction">{pred.error.message}</EmptyState>
      ) : (
        <EmptyState title="Loading prediction" />
      )}

      {p && (
        <div className="price">
          <h3>Compare with a sportsbook price</h3>
          <div className="price-inputs">
            <div className="field">
              <label htmlFor="home-odds">{p.home} moneyline</label>
              <input
                id="home-odds"
                type="text"
                inputMode="numeric"
                placeholder="−110"
                value={homeOdds}
                onChange={(e) => setHomeOdds(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="away-odds">{p.away} moneyline</label>
              <input
                id="away-odds"
                type="text"
                inputMode="numeric"
                placeholder="+150"
                value={awayOdds}
                onChange={(e) => setAwayOdds(e.target.value)}
              />
            </div>
          </div>

          {oddsTyped && <p className="price-note">Enter American odds, like −110 or +150.</p>}

          {price.data && (
            <div className="table-wrap" style={{ opacity: price.loading ? 0.55 : 1 }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">Side</th>
                    <th scope="col" className="num">Model</th>
                    <th scope="col" className="num">Market, no vig</th>
                    <th scope="col" className="num">Edge</th>
                    <th scope="col" className="num">Suggested stake</th>
                  </tr>
                </thead>
                <tbody>
                  {(
                    [
                      [p.home, p.home_win_prob, price.data.devig.home_fair_prob, price.data.home],
                      [p.away, p.away_win_prob, price.data.devig.away_fair_prob, price.data.away],
                    ] as const
                  ).map(([code, model, market, kelly]) => (
                    <tr key={code}>
                      <td>{code}</td>
                      <td className="num">{fmtPct(model)}</td>
                      <td className="num">{fmtPct(market)}</td>
                      <td className={`num ${tone(kelly.edge)}`}>{fmtSignedPct(kelly.edge)}</td>
                      <td className="num">{kelly.suggested_stake > 0 ? fmtMoney(kelly.suggested_stake, 2) : "No bet"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="price-note">
            Edge is expected profit per dollar staked. Stakes use quarter Kelly, capped at 5% of a {fmtMoney(BANKROLL)}{" "}
            bankroll. The closing line is usually sharper than this model, so treat any edge with suspicion.
          </p>
        </div>
      )}
    </div>
  );
}
