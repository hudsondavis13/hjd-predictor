import { useEffect, useId, useState } from "react";
import {
  fetchPropsPlayers,
  fetchPropsProjection,
  type PlayerHit,
  type PropsMarketKey,
  type PropsProjection,
  type Ratings,
} from "../api";
import { fmtOdds, fmtPct, fmtSignedDec, fmtSignedPct } from "../lib/format";
import type { WeatherBlock } from "../api";
import { fmtForecast, fmtStat, gamesOver, MARKET_META, MARKET_ORDER, parseLine, weatherDirection } from "../lib/props";
import { teamName } from "../lib/teams";
import { useAsync, type AsyncState } from "../lib/useAsync";
import { useDebounced } from "../lib/useDebounced";
import { EmptyState } from "./EmptyState";
import { RecentGamesChart } from "./RecentGamesChart";

const EXAMPLES: { name: string; market: PropsMarketKey }[] = [
  { name: "Patrick Mahomes", market: "passing_yards" },
  { name: "Bucky Irving", market: "rushing_yards" },
  { name: "Justin Jefferson", market: "receiving_yards" },
];

function side(epa: number, good: string, bad: string): string {
  if (Math.abs(epa) < 0.02) return "about average";
  return epa > 0 ? good : bad;
}

function WeatherStep({ w, label }: { w: WeatherBlock; label: string }) {
  const forecast = fmtForecast(w);
  if (w.enabled === false) {
    return (
      <>
        Weather adjustment is switched off, so the projection assumes normal conditions.
        {forecast ? ` The forecast at kickoff is ${forecast}.` : ""}
      </>
    );
  }
  if (w.status === "indoors") {
    return <>The game is indoors, so weather doesn’t matter.</>;
  }
  if (w.status === "hypothetical") {
    return <>Weather is only forecast for the scheduled game, so a custom opponent assumes normal conditions.</>;
  }
  if (w.status === "unavailable" || !forecast) {
    return (
      <>
        No forecast yet. {w.reason ? `${w.reason} ` : ""}Forecasts cover the next 16 days, and until then the projection
        assumes normal conditions.
      </>
    );
  }
  const gust = w.gust != null && w.gust - (w.wind ?? 0) >= 8 ? `, gusts to ${Math.round(w.gust)}` : "";
  const rain = w.precip_chance != null && w.precip_chance >= 30 ? `, ${Math.round(w.precip_chance)}% chance of precipitation` : "";
  if (!w.used) {
    return (
      <>
        Forecast at kickoff: {forecast}
        {gust}
        {rain}. Weather isn’t used for {label}, because it didn’t improve accuracy in testing.
      </>
    );
  }
  const direction = weatherDirection(w.factor);
  return (
    <>
      Forecast at kickoff: {forecast}
      {gust}
      {rain}. In past games, wind, cold and rain pulled {label} down, and harder wind and rain pulled them down more, so this forecast {direction}
      {direction === "barely changes" ? " the projection" : ` the projection by ${fmtSignedPct(Math.abs(w.factor - 1)).replace("+", "")}`}.
    </>
  );
}

function RoleStep({ p, label }: { p: PropsProjection; label: string }) {
  const recent = Math.round((p.snap_recent ?? 0) * 100);
  const usual = Math.round((p.snap_usual ?? 0) * 100);
  const text = `He played ${recent}% of his team’s offensive snaps over his last two games, against ${usual}% usually.`;
  if (!p.snap_used) return <>{text} Snap share isn’t used for {label}, because it didn’t improve accuracy in testing.</>;
  if (Math.abs(p.snap_factor - 1) < 0.005) return <>{text} That is steady, so it doesn’t change the projection.</>;
  const up = p.snap_factor > 1;
  return (
    <>
      {text} His role is {up ? "growing" : "shrinking"}, which {up ? "raises" : "lowers"} the projection by{" "}
      {fmtSignedPct(Math.abs(p.snap_factor - 1)).replace("+", "")}.
    </>
  );
}

function InjuryStep({ p, label, week }: { p: PropsProjection; label: string; week: number | null }) {
  if (week === null) return <>No upcoming game is scheduled, so there is no injury report to read.</>;
  if (!p.report_posted) {
    return (
      <>
        No week {week} injury report is loaded yet, so there is no injury adjustment. Reports come out Wednesday to
        Friday; run the injury download again after that.
      </>
    );
  }
  if (!p.injury_used) return <>Injury status isn’t used for {label}, because it didn’t improve accuracy in testing.</>;
  const parts: string[] = [];
  if (p.own_status) parts.push(`He is listed ${p.own_status.toLowerCase()}, and the projection assumes he plays.`);
  if (p.teammates_out.length) {
    const who = p.teammates_out
      .map((t) => `${t.name} (${t.status?.toLowerCase() ?? "out"}, usually ${Math.round(t.usual_snap_share * 100)}% of snaps)`)
      .join(", ");
    parts.push(`Teammates at his position out: ${who}.`);
  }
  const names = (list: typeof p.teammates_out) =>
    list.map((t) => `${t.name}${t.position ? `, ${t.position}` : ""} (${t.status?.toLowerCase() ?? "out"})`).join("; ");
  if (p.qb_out.length) parts.push(`His quarterback is out: ${names(p.qb_out)}.`);
  if (p.pass_catchers_out.length) parts.push(`Other pass catchers out: ${names(p.pass_catchers_out)}.`);
  if (!parts.length) return <>Nobody relevant is out and he has no injury designation, so nothing changes.</>;
  if (Math.abs(p.injury_factor - 1) < 0.005) return <>{parts.join(" ")} Together that barely changes the projection.</>;
  return (
    <>
      {parts.join(" ")} Together that {p.injury_factor > 1 ? "raises" : "lowers"} the projection by{" "}
      {fmtSignedPct(Math.abs(p.injury_factor - 1)).replace("+", "")}.
    </>
  );
}

function Result({ p, line }: { p: PropsProjection; line: number | null }) {
  const meta = MARKET_META[p.market];
  const verb = p.efficiency_kind === "run" ? "rush" : "pass";
  const adjust = p.efficiency_factor - 1;
  const opp = p.opponent;
  const recent = line !== null ? gamesOver(p.recent_games, line) : null;
  const gap = line !== null ? line - p.fair_line : null;

  return (
    <div className="proj">
      <div className="proj-head">
        <h3>
          {p.player} <span className="proj-sub">{p.team}, {meta.label.toLowerCase()}</span>
        </h3>
        <p className="proj-game">
          {opp
            ? p.opponent_source === "next game" && p.next_game
              ? `Next game: week ${p.next_game.week}, ${p.next_game.home ? "home against" : "at"} ${teamName(opp)}`
              : `Against ${teamName(opp)}`
            : "No opponent set, so no matchup adjustment"}
        </p>
        {p.next_game && p.data_through.season === p.next_game.season && p.next_game.week - p.data_through.week > 1 && (
          <p className="note" role="alert">
            Player stats only run through week {p.data_through.week}, but the next game is week {p.next_game.week}. The
            projection is missing recent games. Run <code>python scripts/fetch_data.py</code> and restart the API.
          </p>
        )}
        {fmtForecast(p.weather) && (
          <p className="proj-game">
            Forecast at kickoff: {fmtForecast(p.weather)}
            {p.weather.used && Math.abs(p.weather.factor - 1) >= 0.005 ? `, ${fmtSignedPct(p.weather.factor - 1)} on the projection` : ""}
            {p.weather.enabled === false ? " (weather adjustment is off)" : ""}
            {p.weather.used && (p.weather.reliability ?? 1) < 1 && p.weather.lead_days != null
              ? ` (the game is ${p.weather.lead_days} days out, so forecast weather counts for ${Math.round((p.weather.reliability ?? 1) * 100)}% of its usual effect)`
              : ""}
          </p>
        )}
      </div>

      {p.own_status === "Out" && (
        <p className="note" role="alert">
          {p.player} is listed <strong>out</strong> for this game. The numbers below assume he plays, so treat them as
          what he would be projected for.
        </p>
      )}

      <div className="proj-numbers">
        <div>
          <p className="proj-label">Fair line</p>
          <p className="proj-big">{fmtStat(p.fair_line)}</p>
          <p className="proj-note">Even odds either way</p>
        </div>
        <div>
          <p className="proj-label">Projected average</p>
          <p className="proj-big proj-big--quiet">{fmtStat(p.projection)}</p>
          <p className="proj-note">Higher, because big games pull the average up</p>
        </div>
      </div>

      {line !== null && p.p_over !== undefined && p.p_under !== undefined && (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">At {fmtStat(line)}</th>
                <th scope="col" className="num">Chance</th>
                <th scope="col" className="num">Fair price</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Over</td>
                <td className="num">{fmtPct(p.p_over)}</td>
                <td className="num">{fmtOdds(p.over_fair_odds ?? 0)}</td>
              </tr>
              <tr>
                <td>Under</td>
                <td className="num">{fmtPct(p.p_under)}</td>
                <td className="num">{fmtOdds(p.under_fair_odds ?? 0)}</td>
              </tr>
            </tbody>
          </table>
          <p className="price-note">
            {gap !== null && Math.abs(gap) >= 0.5
              ? `Your line is ${fmtStat(Math.abs(gap))} ${gap > 0 ? "above" : "below"} the fair line. `
              : "Your line matches the fair line. "}
            {recent && `He finished over it in ${recent.over} of his last ${recent.of} games. `}
            Compare the fair price with what the sportsbook charges.
          </p>
        </div>
      )}

      <RecentGamesChart
        games={p.recent_games}
        projection={p.projection}
        line={line}
        unit={meta.unit}
        title={`Last ${p.recent_games.length} games`}
      />

      <div className="steps">
        <h4>How the number was built</h4>
        <ol>
          <li>
            <strong>His own games.</strong> Weighted toward the latest, {p.games_in_history} games on record come to{" "}
            {fmtStat(p.projection_player_only)} {meta.unit}.
          </li>
          <li>
            <strong>The matchup.</strong> {p.team}’s {verb} offense is {side(p.own_offense_epa_per_play, "above average", "below average")}{" "}
            ({fmtSignedDec(p.own_offense_epa_per_play, 3)} EPA per play)
            {opp ? (
              <>
                , and {opp}’s {verb} defense is {side(p.opponent_defense_epa_per_play, "weaker than average", "tougher than average")}{" "}
                ({fmtSignedDec(p.opponent_defense_epa_per_play, 3)} allowed)
              </>
            ) : null}
            . Together that moves the projection {fmtSignedPct(adjust)}, to {fmtStat(p.projection_with_matchup)}.
          </li>
          {p.snap_recent != null && p.snap_usual != null && (
            <li>
              <strong>His role.</strong> <RoleStep p={p} label={meta.label.toLowerCase()} /> The projection is{" "}
              {fmtStat(p.projection_with_role)}.
            </li>
          )}
          <li>
            <strong>Injuries.</strong> <InjuryStep p={p} label={meta.label.toLowerCase()} week={p.next_game?.week ?? null} />{" "}
            The projection is {fmtStat(p.projection_without_weather)}.
          </li>
          <li>
            <strong>The weather.</strong> <WeatherStep w={p.weather} label={meta.label.toLowerCase()} /> The projection is{" "}
            {fmtStat(p.projection)}.
          </li>
          <li>
            <strong>The fair line.</strong> {meta.label} are lopsided, with a few big games and many ordinary ones. The
            middle outcome is {fmtStat(p.median)}, so the fair line is {fmtStat(p.fair_line)}.
          </li>
        </ol>
        <p className="price-note">
          Not in the model: injuries, who else is carrying the load, and game script. Sportsbooks price all of
          that in, so a big gap from a posted line usually means something is missing here.
        </p>
      </div>
    </div>
  );
}

export function PlayerLookup({ ratings }: { ratings: AsyncState<Ratings> }) {
  const listId = useId();
  const [text, setText] = useState("");
  const [market, setMarket] = useState<PropsMarketKey>("rushing_yards");
  const [opponent, setOpponent] = useState("");
  const [lineText, setLineText] = useState("");
  const [useWeather, setUseWeather] = useState(true);

  const name = useDebounced(text.trim(), 350);
  const line = parseLine(lineText);
  const lineDebounced = useDebounced(line, 350);

  // The result is tagged with the name it answers, so a stale list is never mistaken for the current one.
  const hits = useAsync<{ query: string; list: PlayerHit[] }>(
    async () => ({ query: name, list: name.length >= 2 ? await fetchPropsPlayers(name) : [] }),
    [name],
  );
  const hitList = hits.data?.query === name ? hits.data.list : [];
  const exact = hitList.find((h) => h.name.toLowerCase() === name.toLowerCase());

  // Picking a quarterback while on a rushing stat (and so on) switches to a stat that fits.
  const fitted = exact && !exact.markets.includes(market) ? exact.markets[0] : market;
  useEffect(() => {
    if (fitted !== market) setMarket(fitted);
  }, [fitted, market]);

  // Wait for the name lookup so a mismatched stat is never requested.
  const ready = name.length >= 2 && hits.data?.query === name && !hits.loading;
  const result = useAsync<PropsProjection | null>(
    () => (ready ? fetchPropsProjection(name, fitted, opponent, lineDebounced, useWeather) : Promise.resolve(null)),
    [ready, name, fitted, opponent, lineDebounced, useWeather],
  );

  const teams = [...(ratings.data?.teams ?? [])].sort((a, b) => teamName(a.team).localeCompare(teamName(b.team)));
  const lineTyped = lineText.trim() !== "" && line === null;

  return (
    <div className="lookup">
      <div className="lookup-form">
        <div className="field lookup-player">
          <label htmlFor="player-name">Player</label>
          <input
            id="player-name"
            type="text"
            list={listId}
            autoComplete="off"
            placeholder="Start typing a name"
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <datalist id={listId}>
            {hitList.map((h) => (
              <option key={`${h.name}-${h.team}`} value={h.name}>
                {h.team}, {h.position}
              </option>
            ))}
          </datalist>
        </div>
        <div className="field">
          <label htmlFor="props-market">Stat</label>
          <select id="props-market" value={market} onChange={(e) => setMarket(e.target.value as PropsMarketKey)}>
            {MARKET_ORDER.map((m) => (
              <option key={m} value={m}>
                {MARKET_META[m].label}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="props-opponent">Opponent</label>
          <select id="props-opponent" value={opponent} onChange={(e) => setOpponent(e.target.value)}>
            <option value="">Next scheduled game</option>
            {teams.map((t) => (
              <option key={t.team} value={t.team}>
                {teamName(t.team)}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="props-line">Sportsbook line (optional)</label>
          <input
            id="props-line"
            type="text"
            inputMode="decimal"
            placeholder="68.5"
            value={lineText}
            onChange={(e) => setLineText(e.target.value)}
          />
        </div>
      </div>
      <label className="lookup-toggle">
        <input type="checkbox" checked={useWeather} onChange={(e) => setUseWeather(e.target.checked)} />
        Adjust for the weather forecast
      </label>
      {lineTyped && <p className="price-note">Enter the line as a number, like 68.5.</p>}

      <div className="lookup-examples">
        <span className="filters-label">Try</span>
        {EXAMPLES.map((ex) => (
          <button
            key={ex.name}
            type="button"
            className="chip"
            onClick={() => {
              setText(ex.name);
              setMarket(ex.market);
            }}
          >
            {ex.name}
          </button>
        ))}
      </div>

      <div className="lookup-result" style={{ opacity: result.loading && result.data ? 0.55 : 1 }} aria-live="polite">
        {name.length < 2 ? (
          <EmptyState title="Pick a player">
            Type a name above, or try one of the examples. The model sets a fair line for the next game.
          </EmptyState>
        ) : result.error ? (
          <EmptyState title="No projection">{result.error.message}</EmptyState>
        ) : result.data ? (
          <Result p={result.data} line={result.data.line ?? null} />
        ) : (
          <EmptyState title="Projecting" />
        )}
      </div>
    </div>
  );
}
