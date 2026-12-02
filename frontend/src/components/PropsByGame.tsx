import { useState } from "react";
import { fetchGame, fetchSlate, type SlateGame } from "../api";
import { fmtDay, fmtKickoff, groupByDay, weekLabel } from "../lib/board";
import { fmtForecast } from "../lib/props";
import { teamName } from "../lib/teams";
import { useAsync } from "../lib/useAsync";
import { EmptyState } from "./EmptyState";
import { InjuryList, PropsBoard } from "./GameView";

/** One game's props, fetched the first time it is opened. */
function GameProps({ g, weather }: { g: SlateGame; weather: boolean }) {
  const [open, setOpen] = useState(false);
  const detail = useAsync(() => (open ? fetchGame(g.game_id, weather) : Promise.resolve(null)), [open, g.game_id, weather]);
  const d = detail.data;
  const forecast = d?.board ? fmtForecast(d.board.weather) : null;
  const panel = `props-${g.game_id}`;

  return (
    <li className="bk-pg">
      <button type="button" className="bk-pg-head" aria-expanded={open} aria-controls={panel} onClick={() => setOpen(!open)}>
        <span className="bk-when">{g.played ? "Final" : fmtKickoff(g.gametime)}</span>
        <span className="bk-pg-teams">
          <span className="bk-pg-title">
            <b>{g.away}</b> at <b>{g.home}</b>
          </span>
          <small>
            {teamName(g.away)} at {teamName(g.home)}
          </small>
        </span>
        <span className="bk-pg-toggle">{open ? "Hide props" : "Show props"}</span>
      </button>
      {open && (
        <div id={panel} className="bk-pg-body">
          {detail.error && !d ? (
            <EmptyState title="Can’t load this game">{detail.error.message}</EmptyState>
          ) : !d ? (
            <EmptyState title="Loading props" />
          ) : !d.board ? (
            <EmptyState title="This game has been played">Props are projected for upcoming games only.</EmptyState>
          ) : (
            <>
              {forecast && <p className="bk-wx">Forecast at kickoff: {forecast}</p>}
              {d.board.weather.status === "indoors" && <p className="bk-wx">Indoors, so weather doesn’t apply.</p>}
              <h3 className="bk-pg-sub">Key injuries</h3>
              <InjuryList board={d.board} away={d.away} home={d.home} />
              <h3 className="bk-pg-sub">Player props</h3>
              <PropsBoard game={d} weather={weather} />
              <a className="bk-back" href={`#game/${encodeURIComponent(g.game_id)}`}>
                Game lines for this matchup
              </a>
            </>
          )}
        </div>
      )}
    </li>
  );
}

/** The Props tab: every game of the week, with its key players and their lines one click away. */
export function PropsByGame() {
  const [pick, setPick] = useState<{ season: number; week: number } | null>(null);
  const [weather, setWeather] = useState(true);
  const slate = useAsync(() => fetchSlate(pick?.season, pick?.week), [pick?.season, pick?.week]);
  const s = slate.data;

  return (
    <section className="bk-slate" aria-labelledby="pbg-title">
      <div className="bk-head">
        <h1 id="pbg-title">{s ? `${weekLabel(s.week, s.games[0]?.game_type ?? "REG")} props` : "Props"}</h1>
        <p className="bk-sub">Open a game to see its key injuries and the main players’ lines.</p>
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

      <label className="lookup-toggle">
        <input type="checkbox" checked={weather} onChange={(e) => setWeather(e.target.checked)} />
        Adjust for the weather forecast
      </label>

      {slate.error ? (
        <EmptyState title="Can’t load the games">{slate.error.message}</EmptyState>
      ) : !s ? (
        <EmptyState title="Loading games" />
      ) : s.games.length === 0 ? (
        <EmptyState title="No games this week" />
      ) : (
        groupByDay(s.games).map((group) => (
          <div key={group.day} className="bk-day">
            <h2>{fmtDay(group.day)}</h2>
            <ul className="bk-list">
              {group.games.map((g) => (
                <GameProps key={g.game_id} g={g} weather={weather} />
              ))}
            </ul>
          </div>
        ))
      )}
    </section>
  );
}
