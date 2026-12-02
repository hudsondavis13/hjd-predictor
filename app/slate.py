"""The weekly slate: every game with the market's lines and the Elo model's view of each.

Lines come from the nflverse schedule file (spread, total and moneylines, with the juice). The
model side is the Elo win probability, plus a totals model (app/totals.py) for the over/under.
"""

from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path

from . import edges, model_service, odds, totals, weather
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


def _model(g: dict, market: dict) -> dict | None:
    try:
        pred = model_service.predict(g["home_team"], g["away_team"], g["location"] == "Neutral")
        model = model_service.trained_model()
    except FileNotFoundError:
        return None
    neutral = g["location"] == "Neutral"
    diff = model.rating(g["home_team"]) - model.rating(g["away_team"]) + (0 if neutral else model.home_advantage)
    out = {
        "home_win_prob": pred["home_win_prob"], "away_win_prob": pred["away_win_prob"],
        "home_fair_odds": pred["home_fair_odds"], "away_fair_odds": pred["away_fair_odds"],
        "home_spread": -_half(diff / ELO_PER_POINT),
        "home_margin": diff / ELO_PER_POINT,
        "home_edge": None, "away_edge": None, "market_home_prob": None,
    }
    if market["home_moneyline"] and market["away_moneyline"]:
        p_home, p_away = odds.remove_vig([market["home_moneyline"], market["away_moneyline"]])
        out["market_home_prob"] = p_home
        out["home_edge"] = pred["home_win_prob"] - p_home
        out["away_edge"] = pred["away_win_prob"] - p_away
    return out


def _total(g: dict, market: dict, wx: dict | None, reliability: float) -> dict | None:
    """The model's total for a game, its fair line, and its chance of each side of the market line."""
    try:
        tm = model_service.totals_model()
    except FileNotFoundError:
        return None
    neutral = g["location"] == "Neutral"
    pred = tm.predict(g["home_team"], g["away_team"], wx, neutral)
    weather_pts = pred["weather"] * reliability
    projection = pred["total"] - pred["weather"] + weather_pts
    out = {
        "projection": round(projection, 1), "fair_line": totals.fair_line(projection),
        "home_points": round(pred["home_points"] - (pred["weather"] - weather_pts) / 2, 1),
        "away_points": round(pred["away_points"] - (pred["weather"] - weather_pts) / 2, 1),
        "weather": round(weather_pts, 1), "sd": round(pred["sd"], 1),
        "p_over": None, "p_under": None, "market_over_prob": None,
    }
    line = market["total"]
    if line is not None:
        out["p_over"], out["p_under"] = totals.prob_over(line, projection, pred["sd"])
        if market["over_odds"] and market["under_odds"]:
            out["market_over_prob"] = odds.remove_vig([market["over_odds"], market["under_odds"]])[0]
    return out


def game_summary(g: dict, wx: dict | None = None, reliability: float = 1.0, book: dict | None = None) -> dict:
    """One game's lines and the model's view. `wx` is the forecast, when the caller has one; without it
    the total only knows whether the roof is closed."""
    market = _market(g)
    # Numbers typed in from another sportsbook replace the file's, one at a time.
    market.update({k: v for k, v in (book or {}).items() if k in market and v is not None})
    if wx is None and g["roof"] in weather.INDOOR_ROOFS:
        wx = {"roof": g["roof"]}
    played = g["home_score"] not in ("", "NA")
    summary = {
        "game_id": g["game_id"], "season": int(g["season"]), "week": int(g["week"]), "game_type": g["game_type"],
        "gameday": g["gameday"], "gametime": g["gametime"] or None, "away": g["away_team"], "home": g["home_team"],
        "roof": g["roof"] or None, "stadium": g.get("stadium") or None, "neutral": g["location"] == "Neutral",
        "played": played,
        "away_score": int(float(g["away_score"])) if played else None,
        "home_score": int(float(g["home_score"])) if played else None,
        "market": market, "model": _model(g, market), "total": _total(g, market, wx, reliability),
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
