import { useState } from "react";
import { fetchEdges, type Edge, type WeekEdge } from "../api";
import { fmtDay, fmtKickoff, pickText, weekLabel } from "../lib/board";
import { fmtOdds, fmtPct, fmtSignedPct } from "../lib/format";
import { useAsync } from "../lib/useAsync";
import { EmptyState } from "./EmptyState";

const odds = (n: number) => fmtOdds(n);

export function EdgeNote() {
  return (
    <p className="bk-foot">
      Edge is the model’s chance minus the sportsbook’s chance after removing its vig. This ranks where the model
      disagrees with the book, not which bets are good: tested on every game since 2012, picking the biggest gaps has
      not made money (about break-even on spreads, a small loss on moneylines). A large gap more often means the model
      is missing news such as a quarterback change or injuries, so check those first. Spread and moneyline picks on
      the same team are largely the same bet.
    </p>
  );
}

/** One row per pick: what to take, the price, both probabilities, and the gap. */
export function EdgeRow({ e, game }: { e: Edge; game?: { away: string; home: string; id: string; gameday: string; gametime: string | null } }) {
  return (
    <div className="bk-edge" role="row">
      <span role="cell" className="bk-edge-pick">
        <b>{pickText(e)}</b>
        <small>
          {e.market}
          {game ? ` · ${game.away} at ${game.home}` : ""}
        </small>
      </span>
      <span role="cell" className="bk-edge-when bk-hide-sm">
        {game ? `${fmtDay(game.gameday).replace(/^\w+, /, "")}, ${fmtKickoff(game.gametime)}` : ""}
      </span>
      <span role="cell" className="bk-edge-price">{e.price === null ? "—" : odds(e.price)}</span>
      <span role="cell" className="bk-edge-p">
        <small>Model</small> {fmtPct(e.model_prob, 0)}
      </span>
      <span role="cell" className="bk-edge-p">
        <small>Book</small> {fmtPct(e.market_prob, 0)}
      </span>
      <span role="cell" className="bk-edge-gap">
        <b className={e.edge >= 0 ? "pos" : "neg"}>{fmtSignedPct(e.edge)}</b>
        {e.large ? (
          <abbr className="bk-flag" title="A gap this big usually means the model is missing something the market knows. Check injuries and news.">
            Check news
          </abbr>
        ) : e.lean ? (
          <small>Lean</small>
        ) : (
          <small>Small</small>
        )}
      </span>
    </div>
  );
}

function EdgeList({ edges }: { edges: WeekEdge[] }) {
  return (
    <div className="bk-table" role="table" aria-label="Biggest disagreements with the sportsbook">
      <div className="bk-edge bk-edge--head" role="row" aria-hidden="true">
        <span>Pick</span>
        <span className="bk-hide-sm">Kickoff</span>
        <span>Price</span>
        <span>Model</span>
        <span>Book</span>
        <span>Edge</span>
      </div>
      {edges.map((e) => (
        <a key={`${e.game_id}-${e.market}`} className="bk-edge-link" href={`#game/${encodeURIComponent(e.game_id)}`}>
          <EdgeRow e={e} game={{ away: e.away, home: e.home, id: e.game_id, gameday: e.gameday, gametime: e.gametime }} />
        </a>
      ))}
    </div>
  );
}

/** The Edges tab: the week's biggest model-versus-book disagreements, across every game. */
export function EdgesView() {
  const [pick, setPick] = useState<{ season: number; week: number } | null>(null);
  const res = useAsync(() => fetchEdges(pick?.season, pick?.week), [pick?.season, pick?.week]);
  const d = res.data;

  return (
    <section className="bk-slate" aria-labelledby="edges-title">
      <div className="bk-head">
        <h1 id="edges-title">{d ? `${weekLabel(d.week, "REG")} edges` : "Edges"}</h1>
        <p className="bk-sub">Where the model disagrees most with the sportsbook, biggest gap first.</p>
      </div>

      {d && (
        <div className="bk-weeks" role="tablist" aria-label="Week">
          {d.weeks.map((w) => (
            <button
              key={w.week}
              type="button"
              role="tab"
              aria-selected={w.week === d.week}
              onClick={() => setPick({ season: d.season, week: w.week })}
            >
              {w.game_type === "REG" ? w.week : weekLabel(w.week, w.game_type)}
            </button>
          ))}
        </div>
      )}

      {res.error ? (
        <EmptyState title="Can’t load the edges">{res.error.message}</EmptyState>
      ) : !d ? (
        <EmptyState title="Loading edges" />
      ) : d.edges.length === 0 ? (
        <EmptyState title="No upcoming games with lines this week">Edges only exist for games that haven’t been played and have posted lines.</EmptyState>
      ) : (
        <>
          <EdgeList edges={d.edges} />
          <p className="bk-foot">
            Props aren’t here. The data has no sportsbook prop lines, so enter a book’s line on a game’s props board to
            compare a prop.
          </p>
          <EdgeNote />
        </>
      )}
    </section>
  );
}
