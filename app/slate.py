"""The weekly slate: every game with the market's lines and the Elo model's view of each.

Lines come from the nflverse schedule file (spread, total and moneylines, with the juice). The
model side is the game engine (app/engine.py): Elo win probability and a totals model, both adjusted for the
quarterbacks and the skill players on the injury report (app/lineup.py).
"""

from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path

from . import edges, injuries as injuries_mod, lines as lines_mod, model_service, odds, totals, weather
from .data import DEFAULT_PATH as GAMES_PATH

ELO_PER_POINT = 25.0  # a common rule of thumb: about 25 Elo points per point of spread


def _num(value: str | None) -> float | None:
    return None if value in (None, "", "NA") else float(value)


def _odds(value: str | None) -> int | None:
    n = _num(value)
    return None if n is None else int(n)


def _half(x: float) -> float:
    """Round to the nearest half point, the way spreads are posted."""
    return round(x * 2) / 2


@lru_cache(maxsize=1)
def _schedule(path: str = str(GAMES_PATH)) -> list[dict]:
    if not Path(path).exists():
        raise FileNotFoundError("NFL data not found. Run `python scripts/fetch_data.py` first.")
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def reload() -> None:
    _schedule.cache_clear()


def _market(g: dict) -> dict:
    spread = _num(g["spread_line"])  # positive means the home team is favored
    return {
        "home_spread": None if spread is None else -spread,
        "home_spread_odds": _odds(g["home_spread_odds"]),
        "away_spread_odds": _odds(g["away_spread_odds"]),
        "total": _num(g["total_line"]),
        "over_odds": _odds(g["over_odds"]),
        "under_odds": _odds(g["under_odds"]),
        "home_moneyline": _odds(g["home_moneyline"]),
        "away_moneyline": _odds(g["away_moneyline"]),
    }


def _qb_name(eng, g: dict, side: str, pid: str | None) -> str | None:
    if pid and pid == (g.get(f"{side}_qb_id") or None):
        return g.get(f"{side}_qb_name") or eng.lineup.index["names"].get(pid)
    return eng.lineup.index["names"].get(pid) if pid else None


def _lineup(g: dict, eng, played: bool) -> dict:
    """The quarterbacks and skill players the model assumes for a game, from the schedule and the injury report."""
    season, week = int(g["season"]), int(g["week"])
    posted = (season, week) in eng.injuries["posted"]
    known = injuries_mod.known(eng.injuries, season, week)
    sides = {}
    for side in ("home", "away"):
        team = g[f"{side}_team"]
        listed = g.get(f"{side}_qb_id") or None
        if played or not known:
            pid, replaced = listed or eng.lineup.last_starter.get(team), False
        else:
            pid, replaced = eng.lineup.resolve_starter(team, listed, eng.injuries["status"], season, week)
        sides[side] = {"team": team, "qb_id": pid, "replaced": replaced, "listed_id": listed}
    return {"posted": posted, "known": known, "sides": sides}


def _predict(g: dict, wx: dict | None, reliability: float):
    """The engine's projection for a game plus the lineup it assumed, or None without data."""
    try:
        eng = model_service.engine()
    except FileNotFoundError:
        return None
    played = g["home_score"] not in ("", "NA")
    lu = _lineup(g, eng, played)
    h, a = lu["sides"]["home"], lu["sides"]["away"]
    game = {
        "season": int(g["season"]), "week": int(g["week"]), "home_team": g["home_team"], "away_team": g["away_team"],
        "neutral": g["location"] == "Neutral", "home_qb": h["qb_id"], "away_qb": a["qb_id"],
    }
    pred = eng.predict(game, wx, home_qb=h["qb_id"] or "", away_qb=a["qb_id"] or "", reliability=reliability)
    # An empty id means "replacement-level quarterback", which is what a team with nobody left gets.
    out = {}
    for side, pts_qb, pts_skill in (("home", pred.adjust.home_qb, pred.adjust.home_skill), ("away", pred.adjust.away_qb, pred.adjust.away_skill)):
        s = lu["sides"][side]
        _, who = eng.lineup.missing(eng.injuries["out"].get((game["season"], game["week"], s["team"]), []) if lu["known"] else [])
        out[side] = {
            "qb": _qb_name(eng, g, side, s["qb_id"]) or ("Unknown" if s["replaced"] else None),
            "replaced": s["replaced"],
            "listed_qb": _qb_name(eng, g, side, s["listed_id"]) if s["replaced"] else None,
            "qb_points": round(pts_qb, 1), "skill_points": round(pts_skill, 1), "skill_out": who[:4],
        }
    return pred, {"report_posted": lu["posted"], **out}


def _model(pred) -> dict:
    p = pred.home_win_prob
    return {
        "home_win_prob": p, "away_win_prob": 1 - p,
        "home_fair_odds": model_service.fair_american(p), "away_fair_odds": model_service.fair_american(1 - p),
        "home_spread": -_half(pred.margin), "home_margin": pred.margin,
        "home_edge": None, "away_edge": None, "market_home_prob": None,
    }


def _edge(model: dict, market: dict) -> None:
    if market["home_moneyline"] and market["away_moneyline"]:
        p_home, p_away = odds.remove_vig([market["home_moneyline"], market["away_moneyline"]])
        model["market_home_prob"] = p_home
        model["home_edge"] = model["home_win_prob"] - p_home
        model["away_edge"] = model["away_win_prob"] - p_away


def _total(pred, market: dict) -> dict:
    """The model's total for a game, its fair line, and its chance of each side of the market line."""
    out = {
        "projection": round(pred.total, 1), "fair_line": totals.fair_line(pred.total),
        "home_points": round(pred.home_points, 1), "away_points": round(pred.away_points, 1),
        "weather": round(pred.weather, 1), "sd": round(pred.sd, 1),
        "p_over": None, "p_under": None, "market_over_prob": None,
    }
    line = market["total"]
    if line is not None:
        out["p_over"], out["p_under"] = totals.prob_over(line, pred.total, pred.sd)
        if market["over_odds"] and market["under_odds"]:
            out["market_over_prob"] = odds.remove_vig([market["over_odds"], market["under_odds"]])[0]
    return out


def game_summary(g: dict, wx: dict | None = None, reliability: float = 1.0, book: dict | None = None) -> dict:
    """One game's lines and the model's view. `wx` is the forecast, when the caller has one; without it
    the total only knows whether the roof is closed."""
    market = _market(g)
    market["source"] = "nflverse"
    saved = lines_mod.market_for(g)  # lines saved by scripts/fetch_lines.py replace the nflverse numbers
    if saved:
        market.update({k: v for k, v in saved.items() if k in market and v is not None})
        market["source"] = f"median of {saved['books']} sportsbooks, fetched {saved['fetched_at'].replace('T', ' ')}"
    # Numbers typed in from another sportsbook replace the file's, one at a time.
    market.update({k: v for k, v in (book or {}).items() if k in market and v is not None})
    if wx is None and g["roof"] in weather.INDOOR_ROOFS:
        wx = {"roof": g["roof"]}
    played = g["home_score"] not in ("", "NA")
    predicted = _predict(g, wx, reliability)
    model = total = lineup = None
    if predicted:
        pred, lineup = predicted
        model, total = _model(pred), _total(pred, market)
        _edge(model, market)
    summary = {
        "game_id": g["game_id"], "season": int(g["season"]), "week": int(g["week"]), "game_type": g["game_type"],
        "gameday": g["gameday"], "gametime": g["gametime"] or None, "away": g["away_team"], "home": g["home_team"],
        "roof": g["roof"] or None, "stadium": g.get("stadium") or None, "neutral": g["location"] == "Neutral",
        "played": played,
        "away_score": int(float(g["away_score"])) if played else None,
        "home_score": int(float(g["home_score"])) if played else None,
        "market": market, "model": model, "total": total, "lineup": lineup,
    }
    summary["edges"] = edges.game_edges(summary)
    return summary


def current_week() -> tuple[int, int]:
    """The week of the earliest game not yet played, or the last week on file when the season is over."""
    rows = _schedule()
    unplayed = [(int(g["season"]), int(g["week"])) for g in rows if g["home_score"] in ("", "NA")]
    if unplayed:
        return min(unplayed)
    return max((int(g["season"]), int(g["week"])) for g in rows)


def slate(season: int | None = None, week: int | None = None) -> dict:
    if season is None or week is None:
        season, week = current_week()
    rows = _schedule()
    weeks = sorted({(int(g["week"]), g["game_type"]) for g in rows if int(g["season"]) == season})
    games = [g for g in rows if int(g["season"]) == season and int(g["week"]) == week]
    games.sort(key=lambda g: (g["gameday"], g["gametime"], g["game_id"]))
    return {
        "season": season, "week": week,
        "weeks": [{"week": w, "game_type": t} for w, t in weeks],
        "games": [game_summary(g) for g in games],
    }


def find_game(game_id: str) -> dict | None:
    for g in _schedule():
        if g["game_id"] == game_id:
            return g
    return None
