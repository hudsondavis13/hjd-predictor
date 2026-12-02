"""Cached loaders and lookups so the API trains each market once per process."""

from __future__ import annotations

import csv
from functools import lru_cache

from . import props
from .data import DEFAULT_PATH as GAMES_PATH


def _require_data() -> None:
    if not props.PLAYER_DIR.exists() or not any(props.PLAYER_DIR.glob("*.csv")):
        raise FileNotFoundError("Player stats not found. Run `python scripts/fetch_data.py` first.")


@lru_cache(maxsize=1)
def rows() -> list[dict]:
    _require_data()
    return props.load_player_games()


@lru_cache(maxsize=1)
def _replays() -> dict[str, tuple[props.MarketState, list[dict]]]:
    """One walk through history per market gives both the backtest and the live state."""
    data = rows()
    return {name: props.replay(data, name) for name in props.MARKETS}


def backtest() -> dict[str, dict]:
    return _summaries()


@lru_cache(maxsize=1)
def _summaries() -> dict[str, dict]:
    return {name: props.summarize_market(records) for name, (_, records) in _replays().items()}


def state(market: str) -> props.MarketState:
    return _replays()[market][0]


def warm() -> None:
    """Build everything up front so the first page load is not the one that waits."""
    try:
        _summaries()
    except FileNotFoundError:
        pass


def next_game(team: str) -> dict | None:
    """The team's next unplayed game in the schedule file, if it has one."""
    if not GAMES_PATH.exists():
        return None
    upcoming = []
    with open(GAMES_PATH, newline="") as f:
        for g in csv.DictReader(f):
            if g["home_score"] not in ("", "NA"):
                continue
            home = props.TEAM_ALIASES.get(g["home_team"], g["home_team"])
            away = props.TEAM_ALIASES.get(g["away_team"], g["away_team"])
            if team in (home, away):
                upcoming.append((g["gameday"], int(g["season"]), int(g["week"]), home, away))
    if not upcoming:
        return None
    _, season, week, home, away = min(upcoming)
    return {"season": season, "week": week, "opponent": away if home == team else home, "home": home == team}


def recent_games(player_id: str, market: str, n: int = 8) -> list[dict]:
    spec = props.MARKETS[market]
    games = [r for r in rows() if r["player_id"] == player_id and props._appeared(spec, r)][-n:]
    return [
        {"season": r["season"], "week": r["week"], "opponent": r["opponent_team"], "value": r[spec.stat]}
        for r in games
    ]


def search_players(query: str, limit: int = 8) -> list[dict]:
    """Players seen in the last two seasons whose name contains the query, most recent first."""
    needle = query.strip().lower()
    if len(needle) < 2:
        return []
    all_rows = rows()
    newest = all_rows[-1]["season"]
    latest: dict[str, dict] = {}
    for r in all_rows:
        if r["season"] >= newest - 1 and needle in r["player_display_name"].lower():
            latest[r["player_id"]] = r
    hits = sorted(latest.values(), key=lambda r: (-r["season"], -r["week"], r["player_display_name"]))
    return [
        {
            "name": r["player_display_name"], "team": r["team"], "position": r["position"],
            "markets": [m.name for m in props.MARKETS.values() if r["position"] in m.positions],
        }
        for r in hits[:limit]
    ]


def project(player: str, market: str, opponent: str | None = None, line: float | None = None) -> dict | None:
    all_rows = rows()
    row = props.find_player(all_rows, player, market)
    if row is None:
        return None
    upcoming = next_game(row["team"])
    chosen = opponent.upper() if opponent else None
    defense = chosen or (upcoming["opponent"] if upcoming else None)
    out = props.project_player(state(market), row, defense, line)
    if out is None:
        return None
    out["opponent_source"] = "chosen" if chosen else ("next game" if defense else "none")
    out["next_game"] = upcoming
    out["last_game"] = {"season": row["season"], "week": row["week"]}
    out["recent_games"] = recent_games(row["player_id"], market)
    return out
