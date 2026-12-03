"""Cached loaders and lookups so the API trains each market once per process."""

from __future__ import annotations

import csv
import math
import threading
from functools import lru_cache

from . import injuries as injury_data, lines as lines_mod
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


@lru_cache(maxsize=1)
def game_injury_history() -> dict:
    """The injury data the game model sees: injured reserve counts for a player's first few weeks only,
    after that the team's ratings have already adapted to his absence."""
    return injury_data.load_injuries(max_ir_weeks=GAME_IR_WEEKS)


GAME_IR_WEEKS = 3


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


_td_built: dict = {}


def td_state() -> props.MarketState:
    """The anytime-touchdown model's trained state. It is a plain player-history rate: in the backtest the opponent
    and injury adjustments made touchdown probabilities slightly worse, so they are not applied here."""
    if _td_built.get("key") != id(rows()):
        data = rows()
        # eval_from far in the future: walk every week to learn each player's history, but score nothing
        st, _ = props.replay(data, "touchdowns", eval_from=9999, injuries=injury_history())
        _td_built.clear()
        _td_built.update(key=id(data), state=st)
    return _td_built["state"]


def warm() -> None:
    """Build everything up front so the first page load is not the one that waits."""
    try:
        _summaries()
        td_state()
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


INJURY_ORDER = {"Out": 0, "IR": 0, "Doubtful": 1, "Questionable": 2}
PRESUMED_MISSED = 2  # straight team games missed, with no report saying otherwise, before we assume he is out


def _missed(team: str, season: int, week: int, inj: dict) -> list[dict]:
    """Regulars who missed their team's last PRESUMED_MISSED+ games, and not through a posted game status."""
    by_team, _ = _recent_by_team()
    rows_ = by_team.get(team, {})
    team_weeks = sorted({(r["season"], r["week"]) for prs in rows_.values() for r in prs})
    posted = (season, week) in inj["posted"]
    out = []
    for pid, prs in rows_.items():
        last = prs[-1]
        gone = sum(1 for w in team_weeks if w > (last["season"], last["week"]))
        if gone < PRESUMED_MISSED:
            continue
        status = inj["status"].get((season, week, pid))
        if status == "IR":
            continue  # already known to be out from the roster
        if posted and status in ("Questionable", "Doubtful"):
            continue  # listed with a game status, so he is practising
        out.append({"player_id": pid, "player": last["player_display_name"], "position": last["position"], "missed": gone,
                    "rostered": (season, week, pid) in inj.get("active", ())})
    return out


_tail_cache: dict = {}


def _player_tail(pid: str, n: int = 8) -> list[dict]:
    """A player's latest rows (any date), found by scanning from the end; cached per data load."""
    all_rows = rows()
    if _tail_cache.get("key") != id(all_rows):
        _tail_cache.clear()
        _tail_cache["key"] = id(all_rows)
    if pid not in _tail_cache:
        got: list[dict] = []
        for r in reversed(all_rows):
            if r["player_id"] == pid:
                got.append(r)
                if len(got) >= n:
                    break
        _tail_cache[pid] = list(reversed(got))
    return _tail_cache[pid]


def presumed_out(team: str, season: int, week: int, inj: dict) -> list[dict]:
    """Regulars who have missed their team's last few games, have no designation, and are not on this week's
    active roster. Injured reserve players drop off the weekly report, so a long absence has to be inferred."""
    return [m for m in _missed(team, season, week, inj) if not m["rostered"]]


def returning(team: str, season: int, week: int, inj: dict) -> list[dict]:
    """Players who missed recent games but are on the active roster with no injury designation: assumed to play."""
    return [m for m in _missed(team, season, week, inj) if m["rostered"] and m["position"] in ("QB", "RB", "WR", "TE")]


_name_cache: dict = {}


def _name_index() -> dict[str, list[dict]]:
    """Normalized name -> each player's latest row, for players seen in the last two seasons."""
    all_rows = rows()
    if _name_cache.get("key") != id(all_rows):
        newest = all_rows[-1]["season"]
        latest: dict[str, dict] = {}
        for r in all_rows:
            if r["season"] >= newest - 1:
                latest[r["player_id"]] = r
        index: dict[str, list[dict]] = {}
        for r in latest.values():
            index.setdefault(lines_mod.norm_name(r["player_display_name"]), []).append(r)
        _name_cache.update(key=id(all_rows), value=index)
    return _name_cache["value"]


TD_BOARD_SIZE = 8  # most likely scorers listed per team


def _td_entry(st: props.MarketState, row: dict, team: str, status: str | None, book: dict | None) -> dict | None:
    proj = st.project(row["player_id"], row["position"], None)
    if proj is None:
        return None
    mu = proj[1]
    p = 1.0 - math.exp(-mu)
    recent = [r["tds"] for r in _player_tail(row["player_id"]) if props._appeared(st.spec, r)][-5:]
    entry = {
        "player": row["player_display_name"], "team": team, "position": row["position"],
        "probability": p, "fair_odds": props.fair_american(p), "rate": mu,
        "recent": recent, "status": status, "book": None,
    }
    if book:
        best = book["best"]["odds"]
        entry["book"] = {**book, "implied": lines_mod.implied_probability(best), "edge": p - lines_mod.implied_probability(best)}
    return entry


def td_board(away: str, home: str, season: int, week: int, by_team: dict, latest: dict, inj: dict, posted: bool,
             excluded: set[str], saved: dict) -> dict:
    """Anytime-touchdown chances for both teams: the likeliest scorers, plus anyone a book prices.

    `excluded` holds player ids already shown as out or not starting. The sportsbook's price includes its margin,
    so `edge` is the model's chance minus the chance that price implies, vig included."""
    st = td_state()
    spec = st.spec
    index = _name_index()
    entries: list[dict] = []
    seen: set[str] = set()
    skipped: list[dict] = []

    def status_of(pid: str) -> str | None:
        s = inj["status"].get((season, week, pid))
        return s if s and (posted or s == "IR") else None

    for team in (away, home):
        picks = []
        for pid, prs in by_team.get(team, {}).items():
            if latest.get(pid) != team or prs[-1]["position"] not in spec.positions or pid in excluded:
                continue
            if status_of(pid) in ("Out", "IR"):
                continue
            entry = _td_entry(st, prs[-1], team, status_of(pid), saved.get(lines_mod.norm_name(prs[-1]["player_display_name"])))
            if entry:
                picks.append((pid, entry))
        picks.sort(key=lambda x: -x[1]["probability"])
        for pid, entry in picks[:TD_BOARD_SIZE]:
            entries.append(entry)
            seen.add(lines_mod.norm_name(entry["player"]))
    for nm, book in sorted(saved.items(), key=lambda kv: kv[1]["name"]):
        if nm in seen:
            continue
        cands = [r for r in index.get(nm, []) if r["team"] in (away, home) and r["position"] in spec.positions]
        if not cands:
            known = index.get(nm, [])
            skipped.append({"player": book["name"], "reason": "not found in the stats data (a rookie or a new signing)" if not known else
                            f"listed as {known[0]['position']} on {known[0]['team']}, not a QB, RB, WR or TE for this game"})
            continue
        row = max(cands, key=lambda r: (r["season"], r["week"]))
        if row["player_id"] in excluded or status_of(row["player_id"]) in ("Out", "IR"):
            skipped.append({"player": book["name"], "reason": "out or not starting"})
            continue
        entry = _td_entry(st, row, row["team"], status_of(row["player_id"]), book)
        if entry is None:
            skipped.append({"player": book["name"], "reason": f"fewer than {props.MIN_HISTORY} games of history"})
            continue
        entry["from_book"] = True
        entries.append(entry)
    entries.sort(key=lambda e: (e["team"] != away, -e["probability"]))
    return {"players": entries, "no_projection": skipped, "has_prices": bool(saved)}


def _book_only_props(saved, covered, markets, teams, opponents, season, week, inj, wx, lead, presumed) -> list[dict]:
    """Players a sportsbook posted a prop for who are not on the board (low recent usage, outside the top few).

    The book posts a line for them, so the model should have a number too. Anyone it cannot project is returned
    with the reason, so nothing is silently missing."""
    index = _name_index()
    skipped: list[dict] = []
    for (nm, market), book in sorted(saved.items(), key=lambda kv: kv[1]["name"]):
        if (nm, market) in covered or market not in props.MARKETS:
            continue
        spec = props.MARKETS[market]
        cands = [r for r in index.get(nm, []) if r["team"] in teams and r["position"] in spec.positions]
        if not cands:
            known = index.get(nm, [])
            reason = "not found in the stats data (a rookie or a new signing)" if not known else (
                f"listed as {known[0]['position']} on {known[0]['team']}, not a {'/'.join(sorted(spec.positions))} for this game")
            skipped.append({"player": book["name"], "market": market, "line": book["line"], "reason": reason})
            continue
        row = max(cands, key=lambda r: (r["season"], r["week"]))
        if row["player_id"] in presumed:
            skipped.append({"player": book["name"], "market": market, "line": book["line"], "reason": "presumed out"})
            continue
        team = row["team"]
        out = props.project_player(state(market), row, opponents[team], wx=wx, injuries=inj, game=(season, week), lead_days=lead)
        if out is None:
            skipped.append({"player": book["name"], "market": market, "line": book["line"],
                            "reason": f"fewer than {props.MIN_HISTORY} games of history"})
            continue
        fair = out["fair_line"]
        p_over = props.prob_over(fair, out["projection"], out["cv2"])
        base = out["projection_player_only"]
        recent = [r[spec.stat] for r in _player_tail(row["player_id"]) if props._appeared(spec, r)][-5:]
        markets[market].append({
            "player": out["player"], "team": team, "position": out["position"], "market": market,
            "fair_line": fair, "projection": out["projection"],
            "over_odds": props.fair_american(p_over), "under_odds": props.fair_american(1 - p_over),
            "status": out["own_status"], "recent": recent, "book": book, "from_book": True,
            "factors": {
                "matchup": out["projection_with_matchup"] / base - 1 if base else 0.0,
                "role": out["snap_factor"] - 1, "injuries": out["injury_factor"] - 1, "weather": out["weather_factor"] - 1,
            },
        })
        covered.add((nm, market))
    return skipped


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
    saved_props = lines_mod.props_for(game)  # sportsbook prop lines saved by scripts/fetch_lines.py
    posted = (season, week) in inj["posted"]
    away, home = props.TEAM_ALIASES.get(game["away_team"], game["away_team"]), props.TEAM_ALIASES.get(game["home_team"], game["home_team"])
    markets: dict[str, list[dict]] = {m: [] for m in props.MARKETS}
    unavailable: list[dict] = []
    seen_out: set[str] = set()
    key_players: dict[str, dict] = {}

    covered: set[tuple[str, str]] = set()  # (normalized name, market) already on the board
    presumed: dict[str, dict] = {}
    back = [dict(m, team=t) for t in (away, home) for m in returning(t, season, week, inj)]
    inj = {**inj, "out": dict(inj["out"]), "status": dict(inj["status"])}
    for team in (away, home):
        gone = presumed_out(team, season, week, inj)
        for g in gone:
            presumed[g["player_id"]] = g
        if gone:
            listed = {pid for pid, _ in inj["out"].get((season, week, team), [])}
            inj["out"][(season, week, team)] = list(inj["out"].get((season, week, team), [])) + [
                (g["player_id"], g["player"]) for g in gone if g["player_id"] not in listed
            ]
            for g in gone:
                inj["status"].setdefault((season, week, g["player_id"]), "Presumed out")

    # The schedule names each team's starting quarterback. He gets the passing prop even with a thin
    # recent record, and the quarterbacks he displaces count as out for their teammates' projections.
    starters = {home: game.get("home_qb_id") or None, away: game.get("away_qb_id") or None}
    benched: list[dict] = []
    for team in (away, home):
        sid = starters.get(team)
        if not sid:
            continue
        for pid, prs in by_team.get(team, {}).items():
            if pid != sid and prs[-1]["position"] == "QB" and latest.get(pid) == team and sum(1 for r in prs if r["attempts"] >= 10) >= 1:
                benched.append({"player_id": pid, "player": prs[-1]["player_display_name"], "team": team, "position": "QB"})
    if benched:
        for b in benched:
            key = (season, week, b["team"])
            inj["out"][key] = [x for x in inj["out"].get(key, []) if x[0] != b["player_id"]] + [(b["player_id"], b["player"])]
            inj["status"].setdefault((season, week, b["player_id"]), "Not starting")

    for b in benched:
        seen_out.add(b["player_id"])
        unavailable.append({"player": b["player"], "team": b["team"], "position": "QB", "status": "Not starting",
                            "detail": "The schedule lists a different starting quarterback"})

    for team, opponent in ((away, home), (home, away)):
        for market, spec in props.MARKETS.items():
            picks = []
            sid = starters.get(team) if market == "passing_yards" else None
            if sid:  # the listed starter is the quarterback, whatever his recent numbers say
                tail = _player_tail(sid)
                played_ = [r["passing_yards"] for r in tail if props._appeared(spec, r)]
                if tail and played_:
                    picks.append((sum(played_[-5:]) / len(played_[-5:]), tail[-1], played_[-5:]))

            for pid, prs in by_team.get(team, {}).items():
                last = prs[-1]
                if picks and sid:
                    break  # the named starter is the only passer on the board
                if latest.get(pid) != team or last["position"] not in spec.positions:
                    continue
                played = [r[spec.stat] for r in prs if props._appeared(spec, r)]
                if not played:
                    continue
                avg = sum(played[-5:]) / len(played[-5:])
                if avg >= spec.floor:
                    picks.append((avg, last, played[-5:]))
            picks.sort(key=lambda p: -p[0])
            if True:
                for avg, row, _ in picks[: BOARD_SIZE[market] + 2]:
                    status = inj["status"].get((season, week, row["player_id"]))
                    if status and (posted or status == "IR") and row["player_id"] not in key_players:
                        key_players[row["player_id"]] = {
                            "player": row["player_display_name"], "team": team, "position": row["position"],
                            "status": status, "market": market, "average": round(avg, 1),
                        }
            taken = 0
            for avg, row, recent in picks:
                if taken >= BOARD_SIZE[market]:
                    break
                status = inj["status"].get((season, week, row["player_id"]))
                if not posted and status != "IR":
                    status = None
                if row["player_id"] in presumed or status in ("Out", "IR"):
                    if row["player_id"] not in seen_out:
                        seen_out.add(row["player_id"])
                        note = presumed.get(row["player_id"])
                        unavailable.append({
                            "player": row["player_display_name"], "team": team, "position": row["position"],
                            "status": "Presumed out" if note else status,
                            "detail": f"Missed his team's last {note['missed']} games and is not on a posted report" if note else None,
                        })
                    continue
                out = props.project_player(
                    state(market), row, opponent, wx=usable if use_weather else None, injuries=inj,
                    game=(season, week), lead_days=lead,
                    named_starter=bool(market == "passing_yards" and starters.get(team) and row["player_id"] == starters[team]),
                )
                if out is None:
                    continue
                fair = out["fair_line"]
                p_over = props.prob_over(fair, out["projection"], out["cv2"])
                base = out["projection_player_only"]
                covered.add((lines_mod.norm_name(out["player"]), market))
                markets[market].append({
                    "player": out["player"], "team": team, "position": out["position"], "market": market,
                    "fair_line": fair, "projection": out["projection"],
                    "over_odds": props.fair_american(p_over), "under_odds": props.fair_american(1 - p_over),
                    "status": out["own_status"], "recent": recent,
                    "book": saved_props.get((lines_mod.norm_name(out["player"]), market)),
                    "factors": {
                        "matchup": out["projection_with_matchup"] / base - 1 if base else 0.0,
                        "role": out["snap_factor"] - 1,
                        "injuries": out["injury_factor"] - 1,
                        "weather": out["weather_factor"] - 1,
                    },
                })
                taken += 1
    no_projection = _book_only_props(
        saved_props, covered, markets, (away, home), {away: home, home: away}, season, week, inj, usable if use_weather else None, lead,
        presumed,
    )
    excluded = set(seen_out) | set(presumed) | {b["player_id"] for b in benched}
    touchdowns = td_board(away, home, season, week, by_team, latest, inj, posted, excluded, lines_mod.td_for(game))
    dummy = {"weather_used": True, "weather_factor": 1.0, "weather_reliability": 1.0, "lead_days": lead}
    return {
        "markets": markets,
        "touchdowns": touchdowns,
        "no_projection": no_projection,
        "unavailable": unavailable,
        "returning": [{"player": m["player"], "team": m["team"], "position": m["position"], "missed": m["missed"]} for m in back],
        "injuries": sorted(key_players.values(), key=lambda k: (INJURY_ORDER.get(k["status"], 9), k["team"], -k["average"])),
        "report_posted": posted,
        "weather": {**_weather_block(forecast, dummy, None), "enabled": use_weather},
    }
