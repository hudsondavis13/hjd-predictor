"""Where the model disagrees with the sportsbook, game by game.

For each market in a game (spread, moneyline, total) the model has a probability for each side. The
sportsbook's price implies one too, once the vig is taken out. The edge is the gap between them in
percentage points, and the pick is whichever side the model likes more than the book does.

This ranks disagreements. It does not rank good bets: in the walk-forward test since 2012 the picks
with the biggest gaps have not made money (`scripts/run_edges_backtest.py`). A large gap more often
means the model is missing something the market knows, such as a quarterback change.
"""

from __future__ import annotations

import math

from . import odds

MARGIN_SD = 13.45  # how far NFL margins land from the spread, in points
LEAN = 0.02  # an edge at least this big is called a lean
LARGE = 0.10  # at or above this the gap is big enough that missing information is the likelier story


def _cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def cover_probability(home_margin: float, home_spread: float, sd: float = MARGIN_SD) -> float:
    """Chance the home team covers, given the model's expected home margin and the home spread
    (negative when the home team is favored)."""
    return _cdf((home_margin + home_spread) / sd)


def _fmt_spread(x: float) -> str:
    return "PK" if x == 0 else f"{x:+g}"


def _pair(p_a: float, a_prob: float | None, a_price: int | None, b_price: int | None, label_a: str, label_b: str, line_a: str, line_b: str):
    """Pick the side the model likes more than the book. `a_prob` is the book's no-vig chance for side a."""
    if a_prob is None:
        a_prob = 0.5
    sides = [
        (p_a - a_prob, p_a, a_prob, a_price, label_a, line_a),
        ((1 - p_a) - (1 - a_prob), 1 - p_a, 1 - a_prob, b_price, label_b, line_b),
    ]
    return max(sides, key=lambda s: s[0])


def _entry(market: str, pick: tuple, kind: str) -> dict:
    edge, p_model, p_market, price, label, line = pick
    ev = odds.expected_value(p_model, price) if price else None
    return {
        "market": market, "pick": label, "line": line, "price": price,
        "model_prob": p_model, "market_prob": p_market, "edge": edge, "ev_per_unit": ev,
        "lean": edge >= LEAN, "large": edge >= LARGE, "kind": kind,
    }


def game_edges(game: dict) -> list[dict]:
    """The model's favorite side of each market for a game summary, biggest gap first.
    Empty for played games and for games the model or the book has no line for."""
    if game["played"] or game["model"] is None:
        return []
    m, model, home, away = game["market"], game["model"], game["home"], game["away"]
    out: list[dict] = []

    if m["home_spread"] is not None and model.get("home_margin") is not None:
        p_home = cover_probability(model["home_margin"], m["home_spread"])
        book_home = None
        if m["home_spread_odds"] and m["away_spread_odds"]:
            book_home = odds.remove_vig([m["home_spread_odds"], m["away_spread_odds"]])[0]
        hs = m["home_spread"]
        out.append(_entry("Spread", _pair(
            p_home, book_home, m["home_spread_odds"], m["away_spread_odds"],
            home, away, _fmt_spread(hs), _fmt_spread(-hs if hs else 0),
        ), "spread"))

    if model["home_edge"] is not None and m["home_moneyline"] and m["away_moneyline"]:
        p_home = model["home_win_prob"]
        book_home = model["market_home_prob"]
        out.append(_entry("Moneyline", _pair(
            p_home, book_home, m["home_moneyline"], m["away_moneyline"], home, away,
            f"{m['home_moneyline']:+d}", f"{m['away_moneyline']:+d}",
        ), "moneyline"))

    t = game.get("total")
    if t and t["p_over"] is not None and t["market_over_prob"] is not None and m["total"] is not None:
        out.append(_entry("Total", _pair(
            t["p_over"], t["market_over_prob"], m["over_odds"], m["under_odds"],
            "Over", "Under", f"{m['total']:g}", f"{m['total']:g}",
        ), "total"))

    return sorted(out, key=lambda e: -e["edge"])


def week_edges(games: list[dict], limit: int = 40) -> list[dict]:
    """Every game's market picks flattened and ranked by edge, each tagged with its game."""
    rows = []
    for g in games:
        for e in g.get("edges") or []:
            rows.append({**e, "game_id": g["game_id"], "away": g["away"], "home": g["home"],
                         "gameday": g["gameday"], "gametime": g["gametime"]})
    rows.sort(key=lambda e: -e["edge"])
    return rows[:limit]
