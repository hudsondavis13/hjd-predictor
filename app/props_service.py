"""Cached loaders and lookups so the API trains each market once per process."""

from __future__ import annotations

import csv
import threading
from functools import lru_cache

from . import injuries as injury_data
from . import snaps as snap_data
from . import props, weather
from .data import DEFAULT_PATH as GAMES_PATH


def _require_data() -> None:
    if not props.PLAYER_DIR.exists() or not any(props.PLAYER_DIR.glob("*.csv")):
        raise FileNotFoundError("Player stats not found. Run `python scripts/fetch_data.py` first.")


@lru_cache(maxsize=1)
def rows() -> list[dict]:
    _require_data()
    return props.load_player_games()


@lru_cache(maxsize=1)
def weather_history() -> dict[str, dict]:
    return weather.load_history()


@lru_cache(maxsize=1)
def snap_history() -> dict[tuple[str, str], float]:
    return snap_data.load_snaps()


@lru_cache(maxsize=1)
def injury_history() -> dict:
    return injury_data.load_injuries()


def injuries_loaded() -> bool:
    """False until scripts/fetch_injuries.py has been run."""
    return bool(injury_history()["posted"])


def snaps_loaded() -> bool:
    """False until scripts/fetch_snap_counts.py has been run."""
    return bool(snap_history())


def rain_loaded() -> bool:
    """False until scripts/fetch_weather_history.py has been run, so the page can say rain is not in the model yet."""
    return weather.precip_loaded(weather_history())


_replay_lock = threading.Lock()


_built: dict | None = None


def _replays() -> dict[str, tuple[props.MarketState, list[dict]]]:
    """One walk through history per market gives both the backtest and the live state."""
    global _built
    if _built is None:
        with _replay_lock:  # simultaneous requests wait for one build instead of each starting their own
            if _built is None:
                _built = _build_replays()
    return _built


def _reset_replays() -> None:
    global _built
    _built = None


_replays.cache_clear = _reset_replays  # same call the other cached helpers have, used by tests


def _build_replays() -> dict[str, tuple[props.MarketState, list[dict]]]:
    data, wx, sn, inj = rows(), weather_history(), snap_history(), injury_history()
    return {name: props.replay(data, name, weather=wx, snaps=sn, injuries=inj) for name in props.MARKETS}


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
                upcoming.append((g["gameday"], int(g["season"]), int(g["week"]), home, away, g))
    if not upcoming:
        return None
    gameday, season, week, home, away, g = min(upcoming, key=lambda u: u[:5])
    return {
        "season": season, "week": week, "opponent": away if home == team else home, "home": home == team,
        "gameday": gameday, "gametime": g["gametime"], "home_team": home, "roof": g["roof"] or None,
        "location": g["location"],
    }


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


def project(
    player: str, market: str, opponent: str | None = None, line: float | None = None, use_weather: bool = True
) -> dict | None:
    all_rows = rows()
    row = props.find_player(all_rows, player, market)
    if row is None:
        return None
    upcoming = next_game(row["team"])
    chosen = opponent.upper() if opponent else None
    defense = chosen or (upcoming["opponent"] if upcoming else None)
    # A forecast only makes sense for the scheduled game, not for a hypothetical opponent.
    forecast = weather.forecast_for_game(_schedule_row(upcoming)) if upcoming and not chosen else None
    usable = forecast if forecast and forecast.get("available") else None
    game = (upcoming["season"], upcoming["week"]) if upcoming else None
    out = props.project_player(state(market), row, defense, line, wx=usable if use_weather else None, injuries=injury_history(), game=game,
                              lead_days=_lead_days(upcoming))
    if out is None:
        return None
    out["weather"] = {**_weather_block(forecast, out, chosen), "enabled": use_weather}
    out["opponent_source"] = "chosen" if chosen else ("next game" if defense else "none")
    out["next_game"] = upcoming
    out["last_game"] = {"season": row["season"], "week": row["week"]}
    newest = rows()[-1]
    out["data_through"] = {"season": newest["season"], "week": newest["week"]}
    out["recent_games"] = recent_games(row["player_id"], market)
    return out


def _lead_days(game: dict | None, today=None) -> float | None:
    """Days from today to the scheduled game, or None when there is no game."""
    if not game:
        return None
    from datetime import date

    today = today or date.today()
    return max((date.fromisoformat(game["gameday"]) - today).days, 0)


def _schedule_row(game: dict) -> dict:
    return {key: game.get(key) for key in ("home_team", "gameday", "gametime", "roof", "location")}


def _weather_block(forecast: dict | None, out: dict, chosen: str | None) -> dict:
    """What the page shows about weather: the forecast, whether the model used it, and its effect."""
    used = out["weather_used"]
    block = {
        "used": used, "factor": out["weather_factor"] if used else 1.0,
        "reliability": out["weather_reliability"], "lead_days": out["lead_days"],
    }
    if chosen:
        return {**block, "status": "hypothetical", "reason": "Weather is only forecast for the scheduled game."}
    if forecast is None:
        return {**block, "status": "unavailable", "reason": "No upcoming game found."}
    if forecast.get("indoors"):
        return {**block, "status": "indoors", "roof": forecast.get("roof")}
    if not forecast.get("available"):
        return {**block, "status": "unavailable", "reason": forecast.get("reason", "Forecast not available.")}
    return {
        **block, "status": "forecast", "roof": forecast.get("roof"), "temp": forecast.get("temp"),
        "wind": forecast.get("wind"), "precip_mm": forecast.get("precip"), "gust": forecast.get("gust"), "precip_chance": forecast.get("precip_chance"),
        "source": forecast.get("source"),
    }


# ---------------------------------------------------------------- game board

BOARD_SIZE = {"passing_yards": 1, "rushing_yards": 3, "receiving_yards": 5, "receptions": 5}
RECENT_WEEKS = 6  # a player has to have played within this many recent weeks to get a prop
_recent_cache: dict = {}


def _recent_by_team() -> tuple[dict[str, dict[str, list[dict]]], dict[str, str]]:
    """{team: {player_id: recent rows}} for the last few weeks, and each player's current team."""
    all_rows = rows()
    key = id(all_rows)
    if _recent_cache.get("key") != key:
        weeks = sorted({(r["season"], r["week"]) for r in all_rows[-6000:]})[-RECENT_WEEKS:]
        keep = set(weeks)
        by_team: dict[str, dict[str, list[dict]]] = {}
        latest: dict[str, str] = {}
        for r in all_rows[-6000:]:
            if (r["season"], r["week"]) in keep:
                by_team.setdefault(r["team"], {}).setdefault(r["player_id"], []).append(r)
                latest[r["player_id"]] = r["team"]
        _recent_cache.update(key=key, value=(by_team, latest))
    return _recent_cache["value"]


INJURY_ORDER = {"Out": 0, "Doubtful": 1, "Questionable": 2}


def game_board(game: dict, use_weather: bool = True) -> dict:
    """The props for one upcoming game: the main players on both teams for each stat.

    `game` is a raw schedule row. Each prop gets the model's fair line, its projection, the fair
    odds on each side of that line, and how much each adjustment moved the number.
    """
    by_team, latest = _recent_by_team()
    season, week = int(game["season"]), int(game["week"])
    forecast = weather.forecast_for_game(_schedule_row(game))
    usable = forecast if forecast and forecast.get("available") else None
    lead = _lead_days(game)
    inj = injury_history()
    posted = (season, week) in inj["posted"]
    away, home = props.TEAM_ALIASES.get(game["away_team"], game["away_team"]), props.TEAM_ALIASES.get(game["home_team"], game["home_team"])
    markets: dict[str, list[dict]] = {m: [] for m in props.MARKETS}
    unavailable: list[dict] = []
    seen_out: set[str] = set()
    key_players: dict[str, dict] = {}

    for team, opponent in ((away, home), (home, away)):
        for market, spec in props.MARKETS.items():
            picks = []
            for pid, prs in by_team.get(team, {}).items():
                last = prs[-1]
                if latest.get(pid) != team or last["position"] not in spec.positions:
                    continue
                played = [r[spec.stat] for r in prs if props._appeared(spec, r)]
                if not played:
                    continue
                avg = sum(played[-5:]) / len(played[-5:])
                if avg >= spec.floor:
                    picks.append((avg, last, played[-5:]))
            picks.sort(key=lambda p: -p[0])
            if posted:
                for avg, row, _ in picks[: BOARD_SIZE[market] + 2]:
                    status = inj["status"].get((season, week, row["player_id"]))
                    if status and row["player_id"] not in key_players:
                        key_players[row["player_id"]] = {
                            "player": row["player_display_name"], "team": team, "position": row["position"],
                            "status": status, "market": market, "average": round(avg, 1),
                        }
            taken = 0
            for avg, row, recent in picks:
                if taken >= BOARD_SIZE[market]:
                    break
                status = inj["status"].get((season, week, row["player_id"])) if posted else None
                if status == "Out":
                    if row["player_id"] not in seen_out:
                        seen_out.add(row["player_id"])
                        unavailable.append({"player": row["player_display_name"], "team": team, "position": row["position"], "status": status})
                    continue
                out = props.project_player(
                    state(market), row, opponent, wx=usable if use_weather else None, injuries=inj,
                    game=(season, week), lead_days=lead,
                )
                if out is None:
                    continue
                fair = out["fair_line"]
                p_over = props.prob_over(fair, out["projection"], out["cv2"])
                base = out["projection_player_only"]
                markets[market].append({
                    "player": out["player"], "team": team, "position": out["position"], "market": market,
                    "fair_line": fair, "projection": out["projection"],
                    "over_odds": props.fair_american(p_over), "under_odds": props.fair_american(1 - p_over),
                    "status": out["own_status"], "recent": recent,
                    "factors": {
                        "matchup": out["projection_with_matchup"] / base - 1 if base else 0.0,
                        "role": out["snap_factor"] - 1,
                        "injuries": out["injury_factor"] - 1,
                        "weather": out["weather_factor"] - 1,
                    },
                })
                taken += 1
    dummy = {"weather_used": True, "weather_factor": 1.0, "weather_reliability": 1.0, "lead_days": lead}
    return {
        "markets": markets,
        "unavailable": unavailable,
        "injuries": sorted(key_players.values(), key=lambda k: (INJURY_ORDER.get(k["status"], 9), k["team"], -k["average"])),
        "report_posted": posted,
        "weather": {**_weather_block(forecast, dummy, None), "enabled": use_weather},
    }
