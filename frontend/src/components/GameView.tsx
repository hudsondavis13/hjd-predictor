import { useState } from "react";
import { compareGame, fetchGame, fetchPropsProjection, type BookNumbers, type Edge, type BoardEntry, type GameBoard, type GameDetail, type TouchdownBoard, type TotalLines, type PropsMarketKey } from "../api";
import {
  awaySpread,
  chipsFor,
  fmtDay,
  fmtKickoff,
  injuriesByTeam,
  injuryUsage,
  fmtSpread,
  leanSentence,
  splitByTeam,
  statusLabel,
} from "../lib/board";
import { fmtOdds, fmtPct, fmtSignedPct, MINUS } from "../lib/format";
import { fmtForecast, fmtStat, MARKET_META, MARKET_ORDER, parseLine } from "../lib/props";
import { teamName } from "../lib/teams";
import { useAsync } from "../lib/useAsync";
import { bookNumbers, EMPTY_BOOK, parseOdds, propPick, type BookFields } from "../lib/bookmath";
import { useDebounced } from "../lib/useDebounced";
import { useStored } from "../lib/useStored";
import { EdgeNote, EdgeRow } from "./EdgesView";
import { EmptyState } from "./EmptyState";
import { SegmentedControl } from "./SegmentedControl";

const odds = (n: number | null) => (n === null ? "—" : fmtOdds(n));

function Side({ label, market, price, model, edge }: { label: string; market: string; price?: string; model?: string; edge?: number | null }) {
  return (
    <li className="bk-side">
      <span className="bk-side-name">{label}</span>
      <span className="bk-side-market">
        <b>{market}</b>
        {price && <small>{price}</small>}
      </span>
      <span className="bk-side-model">
        {model ?? "—"}
        {edge !== undefined && edge !== null && (
          <small className={edge >= 0 ? "pos" : "neg"}>{fmtSignedPct(edge)}</small>
        )}
      </span>
    </li>
  );
}

function LineCard({ title, children, note }: { title: string; children: React.ReactNode; note?: string }) {
  return (
    <div className="bk-card">
      <header>
        <h3>{title}</h3>
        <span className="bk-card-cols" aria-hidden="true">
          <span className="bk-dot bk-dot--market" />
          Market
          <span className="bk-dot bk-dot--model" />
          Model
        </span>
      </header>
      <ul>{children}</ul>
      {note && <p className="bk-card-note">{note}</p>}
    </div>
  );
}

function totalNote(t: TotalLines | null): string {
  if (!t) return "No model total for this game.";
  const wx = t.weather === 0 ? "" : ` Weather and roof move it ${t.weather > 0 ? "+" : MINUS}${Math.abs(t.weather).toFixed(1)}.`;
  return (
    `Model total ${t.projection.toFixed(1)}, fair line ${fmtStat(t.fair_line)} (${t.away_points.toFixed(0)} to ${t.home_points.toFixed(0)}).${wx} ` +
    "Built from each team’s scoring only, with no injuries or quarterbacks. In testing it has been a little less accurate than the closing total, so read it as a second opinion."
  );
}

function LinesBoard({ g }: { g: GameDetail }) {
  const m = g.market;
  const model = g.model;
  const total = m.total === null ? "—" : String(m.total);
  return (
    <section aria-labelledby="lines-title" className="bk-block">
      <h2 id="lines-title">Game lines</h2>
      <div className="bk-cards">
        <LineCard title="Spread" note="Model spread is the Elo gap in points, about 25 rating points to the point.">
          <Side
            label={g.away}
            market={fmtSpread(awaySpread(m.home_spread))}
            price={odds(m.away_spread_odds)}
            model={model ? fmtSpread(awaySpread(model.home_spread)) : undefined}
          />
          <Side label={g.home} market={fmtSpread(m.home_spread)} price={odds(m.home_spread_odds)} model={model ? fmtSpread(model.home_spread) : undefined} />
        </LineCard>
        <LineCard title="Moneyline" note={leanSentence(g, model)}>
          <Side
            label={g.away}
            market={odds(m.away_moneyline)}
            model={model ? `${odds(model.away_fair_odds)}` : undefined}
            edge={model?.away_edge}
          />
          <Side label={g.home} market={odds(m.home_moneyline)} model={model ? `${odds(model.home_fair_odds)}` : undefined} edge={model?.home_edge} />
        </LineCard>
        <LineCard title="Total points" note={totalNote(g.total)}>
          <Side
            label="Over"
            market={total}
            price={odds(m.over_odds)}
            model={g.total && g.total.p_over !== null ? fmtPct(g.total.p_over, 0) : undefined}
            edge={g.total && g.total.p_over !== null && g.total.market_over_prob !== null ? g.total.p_over - g.total.market_over_prob : undefined}
          />
          <Side
            label="Under"
            market={total}
            price={odds(m.under_odds)}
            model={g.total && g.total.p_under !== null ? fmtPct(g.total.p_under, 0) : undefined}
            edge={g.total && g.total.p_under !== null && g.total.market_over_prob !== null ? g.total.p_under - (1 - g.total.market_over_prob) : undefined}
          />
        </LineCard>
      </div>
    </section>
  );
}

/** Key players on the injury report for one game, grouped by team. Only QBs, RBs, WRs and TEs are covered. */
export function InjuryList({ board, away, home }: { board: GameBoard; away: string; home: string }) {
  const groups = injuriesByTeam(board.injuries, away, home);
  if (!board.report_posted) {
    return (
      <p className="bk-foot">
        No injury report is loaded for this week yet. Reports come out Wednesday to Friday; run{" "}
        <code>python scripts/fetch_injuries.py</code> after that and restart the API.
      </p>
    );
  }
  return (
    <div className="bk-injuries">
      {groups.map((g) => (
        <div key={g.team}>
          <h3>{teamName(g.team)}</h3>
          {g.items.length === 0 ? (
            <p className="bk-none">No key players listed.</p>
          ) : (
            <ul>
              {g.items.map((i) => (
                <li key={i.player}>
                  <span className={`bk-inj bk-inj--${i.status.toLowerCase()}`}>{i.status}</span>
                  <span className="bk-inj-who">
                    <b>{i.player}</b> <small>{i.position}</small>
                    <small className="bk-inj-use">{injuryUsage(i, MARKET_META[i.market].label)}</small>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      ))}
    </div>
  );
}

/** Boxes for the sportsbook's line and both prices on one prop, and what the model makes of them. */
function BookLine({ entry, weather, gameId }: { entry: BoardEntry; weather: boolean; gameId: string }) {
  const [saved, setSaved] = useStored(`book:${gameId}:${entry.player}:${entry.market}`, { line: "", over: "", under: "" });
  const imported = entry.book ?? null;
  // What is typed wins; otherwise the saved sportsbook numbers, one box at a time.
  const eff = {
    line: saved.line.trim() !== "" ? saved.line : imported ? String(imported.line) : "",
    over: saved.over.trim() !== "" ? saved.over : imported?.over_odds != null ? String(imported.over_odds) : "",
    under: saved.under.trim() !== "" ? saved.under : imported?.under_odds != null ? String(imported.under_odds) : "",
  };
  const parsed = parseLine(eff.line);
  const line = useDebounced(parsed, 350);
  const result = useAsync(
    () => (line === null ? Promise.resolve(null) : fetchPropsProjection(entry.player, entry.market, "", line, weather)),
    [entry.player, entry.market, line, weather],
  );
  const r = result.data;
  const over = parseOdds(eff.over);
  const under = parseOdds(eff.under);
  const ready = line !== null && r && r.line === line && r.p_over !== undefined && r.p_under !== undefined;
  const pick = ready ? propPick(r.p_over!, over, under) : null;
  const label = `${entry.player}, ${MARKET_META[entry.market].label}`;
  const field = (key: "line" | "over" | "under", placeholder: string, aria: string, cls: string) => (
    <input
      type="text"
      inputMode={key === "line" ? "decimal" : "text"}
      className={cls}
      placeholder={placeholder}
      aria-label={`${aria} for ${label}`}
      value={saved[key]}
      onChange={(e) => setSaved({ ...saved, [key]: e.target.value })}
    />
  );
  return (
    <div className="bk-book">
      <div className="bk-book-inputs">
        {field("line", imported ? String(imported.line) : fmtStat(entry.fair_line), "Sportsbook line", "bk-in-line")}
        {field("over", imported?.over_odds != null ? fmtOdds(imported.over_odds) : "O −110", "Over odds", "bk-in-odds")}
        {field("under", imported?.under_odds != null ? fmtOdds(imported.under_odds) : "U −110", "Under odds", "bk-in-odds")}
      </div>
      {imported && saved.line.trim() === "" && <small>Median of {imported.books} sportsbooks. Type a number to replace it.</small>}
      {imported && (imported.best_over || imported.best_under) && (
        <small className="bk-book-out" title={(imported.all ?? []).map((a) => `${a.book}: ${a.line} (O ${fmtOdds(a.over)}${a.under !== null ? `, U ${fmtOdds(a.under)}` : ""})`).join("\n")}>
          {imported.best_over && (
            <>Best over: <b>{imported.best_over.book}</b> {imported.best_over.line} ({fmtOdds(imported.best_over.odds)}). </>
          )}
          {imported.best_under && (
            <>Best under: <b>{imported.best_under.book}</b> {imported.best_under.line} ({fmtOdds(imported.best_under.odds)}).</>
          )}
        </small>
      )}
      {saved.line.trim() !== "" && parsed === null && <small>Enter the line as a number</small>}
      {(saved.over.trim() !== "" && over === null) || (saved.under.trim() !== "" && under === null) ? (
        <small>Odds look like −110 or +120</small>
      ) : null}
      {ready && (
        <small className="bk-book-out">
          Over {fmtPct(r.p_over!, 0)}, under {fmtPct(r.p_under!, 0)}
          {r.p_over_model !== undefined && r.blend && (
            <> (model alone {fmtPct(r.p_over_model, 0)} over; pulled {fmtPct(1 - r.blend.model_weight, 0)} toward the book)</>
          )}
        </small>
      )}
      {ready && r.blend?.check_news && <small className="bk-book-out neg">Check news: the model and the book are far apart</small>}
      {pick && (
        <small className="bk-book-out">
          <b>
            {pick.side} {fmtOdds(pick.price)}
          </b>{" "}
          model {fmtPct(pick.modelProb, 0)} vs book {fmtPct(pick.bookProb, 0)}{" "}
          <span className={pick.edge >= 0 ? "pos" : "neg"}>{fmtSignedPct(pick.edge)}</span>
          {pick.vigRemoved ? "" : " (one price entered, so the book’s chance includes its margin)"}
        </small>
      )}
    </div>
  );
}

export function PropsBoard({ game, weather }: { game: GameDetail; weather: boolean }) {
  const [market, setMarket] = useState<PropsMarketKey>("passing_yards");
  const board = game.board!;
  const groups = splitByTeam(board.markets[market], game.away, game.home);
  const meta = MARKET_META[market];
  return (
    <>
      <div className="bk-tabs">
        <SegmentedControl
          label="Stat"
          options={MARKET_ORDER.map((m) => ({ value: m, label: MARKET_META[m].label }))}
          value={market}
          onChange={setMarket}
        />
      </div>

      {groups.length === 0 ? (
        <EmptyState title={`No ${meta.label.toLowerCase()} props for this game`}>
          Players need a recent average above the usual posting threshold to get a line.
        </EmptyState>
      ) : (
        groups.map((group) => (
          <div key={group.team} className="bk-team-block">
            <h3>{teamName(group.team)}</h3>
            <div className="bk-table" role="table" aria-label={`${teamName(group.team)} ${meta.label.toLowerCase()}`}>
              <div className="bk-row bk-row--head" role="row">
                <span role="columnheader">Player</span>
                <span role="columnheader">Fair line</span>
                <span role="columnheader">Over</span>
                <span role="columnheader">Under</span>
                <span role="columnheader" className="bk-hide-sm">Projection</span>
                <span role="columnheader">Your book: line, over, under</span>
              </div>
              {group.entries.map((e) => {
                const status = statusLabel(e.status);
                const chips = chipsFor(e);
                return (
                  <div key={`${e.player}-${e.market}`} className="bk-row" role="row">
                    <span role="cell" className="bk-player">
                      <b>
                        {e.player}
                        {status && (
                          <abbr className="bk-status" title={`Listed ${status.long.toLowerCase()}`}>
                            {status.short}
                          </abbr>
                        )}
                      </b>
                      <small>
                        {e.position}
                        {chips.length > 0 && <span className="bk-chips">{chips.map((c) => <i key={c}>{c}</i>)}</span>}
                      </small>
                    </span>
                    <span role="cell" className="bk-fair">{fmtStat(e.fair_line)}</span>
                    <span role="cell" className="bk-odds"><small>O</small> {odds(e.over_odds)}</span>
                    <span role="cell" className="bk-odds"><small>U</small> {odds(e.under_odds)}</span>
                    <span role="cell" className="bk-hide-sm bk-proj">{fmtStat(e.projection)}</span>
                    <span role="cell"><BookLine entry={e} weather={weather} gameId={game.game_id} /></span>
                  </div>
                );
              })}
            </div>
          </div>
        ))
      )}

      {board.touchdowns && <TouchdownTable game={game} td={board.touchdowns} />}

      {board.unavailable.length > 0 && (
        <p className="bk-foot">
          Left off the board as out: {board.unavailable.map((u) => `${u.player} (${u.team}, ${u.position}${u.status === "Presumed out" ? ", presumed out: missed recent games, likely injured reserve" : u.status === "Not starting" ? ", not starting this week" : ""})`).join("; ")}. Teammates' projections assume they stay out.
        </p>
      )}
      {board.no_projection && board.no_projection.length > 0 && (
        <p className="bk-foot">
          Sportsbooks list these players but the model cannot project them:{" "}
          {board.no_projection.map((n) => `${n.player} (${MARKET_META[n.market].label}, line ${n.line}: ${n.reason})`).join("; ")}.
        </p>
      )}
      {board.returning && board.returning.length > 0 && (
        <p className="bk-foot">
          Back from missed games with no injury designation (the model assumes they play):{" "}
          {board.returning.map((r) => `${r.player} (${r.team}, ${r.position}, missed ${r.missed})`).join("; ")}. If one is ruled out, check the
          report and re-run the fetch scripts.
        </p>
      )}
      <p className="bk-foot">
        The fair line is the stat where over and under are equally likely, so the fair odds on both sides sit near even.
        Projection is the model’s average, which runs higher because a few big games pull it up. Type a sportsbook line
        in the last column to see the model’s chance of each side.
      </p>
    </>
  );
}

function TouchdownTable({ game, td }: { game: GameDetail; td: TouchdownBoard }) {
  const teams = [game.away, game.home].map((team) => ({ team, rows: td.players.filter((p) => p.team === team) }));
  return (
    <section className="bk-td" aria-label="Anytime touchdown">
      <h2>Anytime touchdown</h2>
      <p className="bk-foot">
        Chance of a rushing or receiving touchdown, from each player’s recent touchdowns per game. Matchup and injury
        adjustments are left out because they made this prediction slightly worse in testing.
        {td.has_prices ? " Edge is the model’s chance minus the chance the best book price implies (its margin included)." : " Run fetch_lines.py --props to see sportsbook prices here."}
      </p>
      {teams.map(({ team, rows }) =>
        rows.length === 0 ? null : (
          <div key={team} className="bk-team-block">
            <h3>{teamName(team)}</h3>
            <div className="bk-table" role="table" aria-label={`${teamName(team)} anytime touchdown`}>
              <div className="bk-td-row bk-td-row--head" role="row">
                <span role="columnheader">Player</span>
                <span role="columnheader">Chance</span>
                <span role="columnheader">Fair odds</span>
                <span role="columnheader">Last 5 games</span>
                <span role="columnheader">Best book price</span>
                <span role="columnheader">Edge</span>
              </div>
              {rows.map((p) => {
                const status = statusLabel(p.status);
                return (
                  <div key={p.player} className="bk-td-row" role="row">
                    <span role="cell" className="bk-player">
                      <b>
                        {p.player}
                        {status && (
                          <abbr className="bk-status" title={`Listed ${status.long.toLowerCase()}`}>
                            {status.short}
                          </abbr>
                        )}
                      </b>
                      <small>{p.position}</small>
                    </span>
                    <span role="cell" className="bk-fair">{fmtPct(p.probability, 0)}</span>
                    <span role="cell" className="bk-odds">{fmtOdds(p.fair_odds)}</span>
                    <span role="cell" className="bk-td-recent" title="Touchdowns in each of his last 5 games, oldest first">{p.recent.join(" ")}</span>
                    <span role="cell" className="bk-odds" title={p.book ? p.book.all.map((a) => `${a.book}: ${fmtOdds(a.odds)}`).join("\n") : undefined}>
                      {p.book ? <>{fmtOdds(p.book.best.odds)} <small>{p.book.best.book}</small></> : "—"}
                    </span>
                    <span role="cell" className={p.book ? (p.book.edge > 0 ? "bk-td-edge bk-td-edge--pos" : "bk-td-edge") : "bk-td-edge"}>
                      {p.book ? fmtSignedPct(p.book.edge, 1) : "—"}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        ),
      )}
      {td.no_projection.length > 0 && (
        <p className="bk-foot">
          Sportsbooks price these players but the model cannot project them: {td.no_projection.map((n) => `${n.player} (${n.reason})`).join("; ")}.
        </p>
      )}
    </section>
  );
}

type BookText = BookFields;

function BookEntry({ g, text, onChange }: { g: GameDetail; text: BookText; onChange: (t: BookText) => void }) {
  const m = g.market;
  const box = (key: keyof BookText, label: string, placeholder: string) => (
    <label className="bk-entry-field">
      <span>{label}</span>
      <input
        type="text"
        inputMode="text"
        placeholder={placeholder}
        value={text[key]}
        onChange={(e) => onChange({ ...text, [key]: e.target.value })}
      />
    </label>
  );
  const odds = (n: number | null) => (n === null ? "" : fmtOdds(n));
  return (
    <div className="bk-entry">
      {m.source && (
        <p className="bk-foot">
          Lines shown: {m.source === "nflverse" ? "the nflverse schedule file (run scripts/fetch_lines.py for sportsbook numbers)" : m.source}.
          Anything you type below replaces them.
        </p>
      )}
      <fieldset>
        <legend>Spread</legend>
        {box("spread", `${g.home} spread`, m.home_spread === null ? "" : fmtSpread(m.home_spread))}
        {box("spreadHome", `${g.home} odds`, odds(m.home_spread_odds))}
        {box("spreadAway", `${g.away} odds`, odds(m.away_spread_odds))}
      </fieldset>
      <fieldset>
        <legend>Moneyline</legend>
        {box("mlHome", g.home, odds(m.home_moneyline))}
        {box("mlAway", g.away, odds(m.away_moneyline))}
      </fieldset>
      <fieldset>
        <legend>Total</legend>
        {box("total", "Line", m.total === null ? "" : String(m.total))}
        {box("over", "Over odds", odds(m.over_odds))}
        {box("under", "Under odds", odds(m.under_odds))}
      </fieldset>
    </div>
  );
}

/** The game's disagreements, from the schedule file's lines or from numbers typed in from a sportsbook. */
function EdgesSection({ g, weather }: { g: GameDetail; weather: boolean }) {
  const [text, setText] = useStored<BookText>(`book:${g.game_id}:game`, EMPTY_BOOK);
  const numbers = bookNumbers(text);
  const used = Object.keys(numbers).length > 0;
  const key = useDebounced(JSON.stringify(numbers), 350);
  const res = useAsync(
    () => (used ? compareGame(g.game_id, JSON.parse(key) as BookNumbers, weather) : Promise.resolve(null)),
    [g.game_id, key, used, weather],
  );
  const custom: Edge[] | null = used && res.data ? res.data.edges : null;
  const edges = custom ?? g.edges;
  return (
    <section aria-labelledby="edge-title" className="bk-block">
      <h2 id="edge-title">Biggest disagreements</h2>
      <p className="bk-sub">
        {custom ? "Using the numbers you entered; anything left blank uses the schedule file." : "Using the lines in the schedule file."}
      </p>
      <details className="bk-details" open={used}>
        <summary>Enter your sportsbook’s numbers</summary>
        <BookEntry g={g} text={text} onChange={setText} />
        <p className="bk-entry-help">
          Type what your book shows, such as −2.5 for a spread, −110 for odds, 44.5 for a total. Blank boxes keep the
          file’s number. Saved in this browser.{" "}
          {used && (
            <button type="button" className="bk-link" onClick={() => setText(EMPTY_BOOK)}>
              Clear
            </button>
          )}
        </p>
      </details>
      {res.error && used ? (
        <p className="bk-foot">{res.error.message}</p>
      ) : edges.length > 0 ? (
        <div className="bk-table" role="table" aria-label="Model versus sportsbook, by market">
          {edges.map((e) => (
            <EdgeRow key={e.market} e={e} />
          ))}
        </div>
      ) : (
        <p className="bk-foot">No disagreements to show without lines for this game.</p>
      )}
      <EdgeNote />
    </section>
  );
}

function pts(n: number): string {
  return n === 0 ? "0.0" : `${n > 0 ? "+" : MINUS}${Math.abs(n).toFixed(1)}`;
}

/** Who the model assumes is playing, and what that is worth to each offense. */
function LineupNotes({ g }: { g: GameDetail }) {
  const lu = g.lineup;
  if (!lu) return null;
  return (
    <section aria-labelledby="lineup-title" className="bk-block">
      <h2 id="lineup-title">Lineup the model assumes</h2>
      <div className="bk-injuries">
        {([g.away, g.home] as const).map((team) => {
          const side = team === g.away ? lu.away : lu.home;
          return (
            <div key={team}>
              <h3>{teamName(team)}</h3>
              <p className="bk-lineup-qb">
                <b>{side.qb ?? "Quarterback unknown"}</b> <small>QB</small>
                <span className={side.qb_points >= 0 ? "pos" : "neg"}> {pts(side.qb_points)} pts</span>
              </p>
              {side.replaced && (
                <p className="bk-lineup-note">
                  Starting in place of {side.listed_qb ?? "the listed starter"}, who is ruled out or doubtful.
                </p>
              )}
              {side.skill_out.length > 0 && (
                <p className="bk-lineup-note">
                  Without{" "}
                  {side.skill_out.map((p) => `${p.player} (${p.position}, ${Math.round(p.yards)} yds a game)`).join(", ")}:{" "}
                  <span className="neg">{pts(side.skill_points)} pts</span>
                </p>
              )}
            </div>
          );
        })}
      </div>
      <p className="bk-foot">
        Points are for that team’s offense compared with an average quarterback and a full set of receivers and backs,
        and both the win chance and the total use them.{" "}
        {lu.report_posted
          ? "Linemen, defenders and kickers aren’t counted: the data gives no reliable value for them."
          : "No injury report is loaded for this week yet, so the model assumes the listed starters and no skill players out."}
      </p>
    </section>
  );
}

export function GameView({ id }: { id: string }) {
  const [useWeather, setUseWeather] = useState(true);
  const game = useAsync(() => fetchGame(id, useWeather), [id, useWeather]);
  const g = game.data;

  if (game.error && !g) {
    return (
      <section className="bk-game-page">
        <a className="bk-back" href="#slate">All games</a>
        <EmptyState title="Can’t load this game">{game.error.message}</EmptyState>
      </section>
    );
  }
  if (!g) {
    return (
      <section className="bk-game-page">
        <a className="bk-back" href="#slate">All games</a>
        <EmptyState title="Loading game" />
      </section>
    );
  }

  const forecast = g.board ? fmtForecast(g.board.weather) : null;
  return (
    <section className="bk-game-page" aria-labelledby="game-title" style={{ opacity: game.loading ? 0.6 : 1 }}>
      <a className="bk-back" href="#slate">All games</a>
      <header className="bk-game-head">
        <h1 id="game-title">
          <span>{teamName(g.away)}</span> at <span>{teamName(g.home)}</span>
        </h1>
        <p className="bk-sub">
          {fmtDay(g.gameday)}, {fmtKickoff(g.gametime)} ET
          {g.stadium ? `, ${g.stadium}` : ""}
          {g.played && g.away_score !== null && g.home_score !== null ? `. Final: ${g.away} ${g.away_score}, ${g.home} ${g.home_score}` : ""}
        </p>
        {g.board && g.board.weather.status === "indoors" && <p className="bk-wx">Indoors, so weather doesn’t apply.</p>}
        {forecast && (
          <p className="bk-wx">
            Forecast at kickoff: {forecast}
            {g.board?.weather.enabled === false ? " (weather adjustment is off)" : ""}
          </p>
        )}
        {g.board && g.board.weather.status === "unavailable" && (
          <p className="bk-wx">No forecast is available yet. Forecasts cover the next 16 days.</p>
        )}
      </header>

      <LinesBoard g={g} />

      {!g.played && <EdgesSection g={g} weather={useWeather} />}

      <LineupNotes g={g} />

      {g.board && (
        <section aria-labelledby="inj-title" className="bk-block">
          <h2 id="inj-title">Key injuries</h2>
          <InjuryList board={g.board} away={g.away} home={g.home} />
        </section>
      )}

      <section aria-labelledby="props-title" className="bk-block">
        <div className="bk-props-head">
          <h2 id="props-title">Player props</h2>
          {g.board && (
            <label className="lookup-toggle">
              <input type="checkbox" checked={useWeather} onChange={(e) => setUseWeather(e.target.checked)} />
              Adjust for the weather forecast
            </label>
          )}
        </div>
        {g.board ? (
          <PropsBoard game={g} weather={useWeather} />
        ) : (
          <EmptyState title="This game has been played">Props are projected for upcoming games only.</EmptyState>
        )}
      </section>
    </section>
  );
}
