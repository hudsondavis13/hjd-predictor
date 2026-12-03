"""Sportsbook lines saved by scripts/fetch_lines.py (The Odds API), used in place of the nflverse numbers.

Each CSV in data/lines/ has one row per sportsbook, market and outcome. For a game we take the median across
the books that posted it: the median spread, the median total, and for each the median price at that number.
A newer file replaces an older one game by game, and anything typed on the page still overrides both.
"""

from __future__ import annotations

import csv
import re
import statistics
from datetime import date
from pathlib import Path

LINES_DIR = Path(__file__).resolve().parent.parent / "data" / "lines"  # where scripts/fetch_lines.py writes

TEAMS = {
    "Arizona Cardinals": "ARI", "Atlanta Falcons": "ATL", "Baltimore Ravens": "BAL", "Buffalo Bills": "BUF",
    "Carolina Panthers": "CAR", "Chicago Bears": "CHI", "Cincinnati Bengals": "CIN", "Cleveland Browns": "CLE",
    "Dallas Cowboys": "DAL", "Denver Broncos": "DEN", "Detroit Lions": "DET", "Green Bay Packers": "GB",
    "Houston Texans": "HOU", "Indianapolis Colts": "IND", "Jacksonville Jaguars": "JAX", "Kansas City Chiefs": "KC",
    "Las Vegas Raiders": "LV", "Los Angeles Chargers": "LAC", "Los Angeles Rams": "LA", "Miami Dolphins": "MIA",
    "Minnesota Vikings": "MIN", "New England Patriots": "NE", "New Orleans Saints": "NO", "New York Giants": "NYG",
    "New York Jets": "NYJ", "Philadelphia Eagles": "PHI", "Pittsburgh Steelers": "PIT", "San Francisco 49ers": "SF",
    "Seattle Seahawks": "SEA", "Tampa Bay Buccaneers": "TB", "Tennessee Titans": "TEN", "Washington Commanders": "WAS",
}
ALIASES = {"LAR": "LA", "OAK": "LV", "SD": "LAC", "STL": "LA", "WSH": "WAS"}
GAME_MARKETS = ("h2h", "spreads", "totals")
PROP_MARKETS = {  # The Odds API market key -> our market
    "player_pass_yds": "passing_yards", "player_rush_yds": "rushing_yards",
    "player_reception_yds": "receiving_yards", "player_receptions": "receptions",
}

_cache: dict = {}


def _median_price(values: list[float]) -> int | None:
    return round(statistics.median(values)) if values else None


def _read(directory: Path) -> dict[tuple[str, str, str], dict]:
    """{(home, away, commence date): {"fetched_at", "books": {book: {market: [(outcome, point, price)]}}}}, newest file wins."""
    games: dict[tuple[str, str, str], dict] = {}
    for path in sorted(directory.glob("lines_*.csv")):
        fresh: dict[tuple[str, str, str], dict] = {}
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                home, away = TEAMS.get(r["home_team"]), TEAMS.get(r["away_team"])
                if not home or not away or r["market"] not in GAME_MARKETS:
                    continue
                key = (home, away, r["commence_time"][:10])
                entry = fresh.setdefault(key, {"fetched_at": r["fetched_at"], "books": {}})
                point = float(r["point"]) if r["point"] not in ("", None) else None
                entry["books"].setdefault(r["bookmaker"], {}).setdefault(r["market"], []).append((r["outcome"], point, float(r["price"])))
        games.update(fresh)  # a newer file replaces an older one game by game
    return games


def load_lines(directory: Path | str | None = None) -> dict:
    directory = Path(directory) if directory is not None else LINES_DIR
    if not directory.exists():
        return {}
    stamp = tuple(sorted((p.name, p.stat().st_mtime) for p in directory.glob("lines_*.csv")))
    cached = _cache.get(str(directory))
    if cached and cached[0] == stamp:  # new files are picked up without a restart
        return cached[1]
    games = _read(directory)
    _cache[str(directory)] = (stamp, games)
    return games


def consensus(entry: dict, home_name: str | None = None, away_name: str | None = None, home: str = "", away: str = "") -> dict:
    """The median market across the books in one game's entry, in the shape the slate uses."""
    home_spread_pts, spreads, totals_pts, totals, mls = [], [], [], [], []
    for markets in entry["books"].values():
        sp = {name: (pt, price) for name, pt, price in markets.get("spreads", [])}
        # outcomes are named by full team name; the home side is the one whose name maps to `home`
        for name, (pt, price) in sp.items():
            if TEAMS.get(name) == home and pt is not None:
                other = next((p for n, p in sp.items() if TEAMS.get(n) == away), None)
                spreads.append((pt, price, other[1] if other else None))
        tt = {name: (pt, price) for name, pt, price in markets.get("totals", [])}
        if "Over" in tt and "Under" in tt and tt["Over"][0] is not None:
            totals.append((tt["Over"][0], tt["Over"][1], tt["Under"][1]))
        ml = {TEAMS.get(n): price for n, _, price in markets.get("h2h", [])}
        if home in ml and away in ml:
            mls.append((ml[home], ml[away]))
    out: dict = {}
    if spreads:
        point = statistics.median(s[0] for s in spreads)
        at = [s for s in spreads if s[0] == point] or spreads
        out["home_spread"] = point
        out["home_spread_odds"] = _median_price([s[1] for s in at])
        out["away_spread_odds"] = _median_price([s[2] for s in at if s[2] is not None])
    if totals:
        point = statistics.median(t[0] for t in totals)
        at = [t for t in totals if t[0] == point] or totals
        out["total"] = point
        out["over_odds"] = _median_price([t[1] for t in at])
        out["under_odds"] = _median_price([t[2] for t in at])
    if mls:
        out["home_moneyline"] = _median_price([m[0] for m in mls])
        out["away_moneyline"] = _median_price([m[1] for m in mls])
    out["books"] = len(entry["books"])
    return out


def market_for(game: dict, directory: Path | str | None = None) -> dict | None:
    """The saved consensus for a schedule row, or None when no file covers the game (or it was already played)."""
    if game.get("home_score") not in ("", "NA", None):
        return None
    games = load_lines(directory)
    if not games:
        return None
    home, away = ALIASES.get(game["home_team"], game["home_team"]), ALIASES.get(game["away_team"], game["away_team"])
    day = date.fromisoformat(game["gameday"])
    best = None
    for (h, a, d), entry in games.items():
        if h == home and a == away:
            gap = abs((date.fromisoformat(d) - day).days)
            if gap <= 1 and (best is None or gap < best[0]):
                best = (gap, entry)
    if not best:
        return None
    out = consensus(best[1], home=home, away=away)
    out["fetched_at"] = best[1]["fetched_at"]
    return out


def norm_name(name: str) -> str:
    """Lowercase, no punctuation or generational suffix, so 'Kenneth Walker III' matches 'Kenneth Walker'."""
    n = re.sub(r"[^a-z ]", "", name.lower().replace(".", "").replace("-", " "))
    return " ".join(w for w in n.split() if w not in ("jr", "sr", "ii", "iii", "iv", "v"))


def _stamp(path: Path) -> str:
    return path.stem.split("_", 1)[1]  # the date and time, so lines_ and props_ files sort together


def _read_props(directory: Path) -> dict[tuple[str, str, str], dict]:
    """{(home, away, date): {(player, market): {book: {"Over": (point, price), "Under": (point, price)}}}}, newest file wins per game."""
    out: dict[tuple[str, str, str], dict] = {}
    for path in sorted(list(directory.glob("lines_*.csv")) + list(directory.glob("props_*.csv")), key=_stamp):
        fresh: dict[tuple[str, str, str], dict] = {}
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                market = PROP_MARKETS.get(r["market"])
                home, away = TEAMS.get(r["home_team"]), TEAMS.get(r["away_team"])
                if not market or not home or not away or not r.get("player") or r["point"] in ("", None):
                    continue
                key = (home, away, r["commence_time"][:10])
                slot = fresh.setdefault(key, {}).setdefault((norm_name(r["player"]), market), {"name": r["player"], "books": {}})
                slot["books"].setdefault(r["bookmaker"], {})[r["outcome"]] = (float(r["point"]), float(r["price"]))
        out.update(fresh)
    return out


def load_props(directory: Path | str | None = None) -> dict:
    directory = Path(directory) if directory is not None else LINES_DIR
    if not directory.exists():
        return {}
    stamp = ("props",) + tuple(sorted((p.name, p.stat().st_mtime) for p in list(directory.glob("lines_*.csv")) + list(directory.glob("props_*.csv"))))
    cached = _cache.get(("props", str(directory)))
    if cached and cached[0] == stamp:
        return cached[1]
    data = _read_props(directory)
    _cache[("props", str(directory))] = (stamp, data)
    return data


def props_for(game: dict, directory: Path | str | None = None) -> dict[tuple[str, str], dict]:
    """The saved prop consensus for a game: {(normalized player, market): {line, over_odds, under_odds, books}}.

    The line is the median across books; the prices are the medians among the books at that line."""
    data = load_props(directory)
    if not data:
        return {}
    home, away = ALIASES.get(game["home_team"], game["home_team"]), ALIASES.get(game["away_team"], game["away_team"])
    day = date.fromisoformat(game["gameday"])
    best = None
    for (h, a, d), entry in data.items():
        if h == home and a == away:
            gap = abs((date.fromisoformat(d) - day).days)
            if gap <= 1 and (best is None or gap < best[0]):
                best = (gap, entry)
    if not best:
        return {}
    out = {}
    for key, slot in best[1].items():
        pairs = [(b["Over"][0], b["Over"][1], b.get("Under", (None, None))[1]) for b in slot["books"].values() if "Over" in b]
        if not pairs:
            continue
        line = statistics.median(p[0] for p in pairs)
        at = [p for p in pairs if p[0] == line] or pairs
        overs = [(b["Over"][0], b["Over"][1], book) for book, b in slot["books"].items() if "Over" in b]
        unders = [(b["Under"][0], b["Under"][1], book) for book, b in slot["books"].items() if "Under" in b]
        best_over = min(overs, key=lambda o: (o[0], -o[1])) if overs else None  # lowest line, then best price
        best_under = max(unders, key=lambda u: (u[0], u[1])) if unders else None  # highest line, then best price
        out[key] = {
            "best_over": {"book": best_over[2], "line": best_over[0], "odds": round(best_over[1])} if best_over else None,
            "best_under": {"book": best_under[2], "line": best_under[0], "odds": round(best_under[1])} if best_under else None,
            "all": sorted(
                ({"book": book, "line": b["Over"][0], "over": round(b["Over"][1]), "under": round(b["Under"][1]) if "Under" in b else None}
                 for book, b in slot["books"].items() if "Over" in b),
                key=lambda x: (x["line"], -x["over"]),
            ),
            "name": slot["name"], "line": line, "over_odds": _median_price([p[1] for p in at]),
            "under_odds": _median_price([p[2] for p in at if p[2] is not None]), "books": len(pairs),
        }
    return out


TD_MARKET = "player_anytime_td"


def _read_tds(directory: Path) -> dict[tuple[str, str, str], dict]:
    """{(home, away, date): {normalized player: {"name", "books": {book: price}}}}, newest file wins per game.

    Anytime touchdown is one-sided (a "Yes" price, no line), so it is read apart from the over/under props."""
    out: dict[tuple[str, str, str], dict] = {}
    for path in sorted(list(directory.glob("lines_*.csv")) + list(directory.glob("props_*.csv")), key=_stamp):
        fresh: dict[tuple[str, str, str], dict] = {}
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                home, away = TEAMS.get(r["home_team"]), TEAMS.get(r["away_team"])
                if r["market"] != TD_MARKET or r["outcome"] != "Yes" or not home or not away or not r.get("player"):
                    continue
                key = (home, away, r["commence_time"][:10])
                slot = fresh.setdefault(key, {}).setdefault(norm_name(r["player"]), {"name": r["player"], "books": {}})
                slot["books"][r["bookmaker"]] = float(r["price"])
        out.update(fresh)
    return out


def implied_probability(american: float) -> float:
    """The chance a price implies, vig included."""
    return 100.0 / (american + 100.0) if american > 0 else -american / (-american + 100.0)


def td_for(game: dict, directory: Path | str | None = None) -> dict[str, dict]:
    """Saved anytime-touchdown prices for a game: {normalized player: {name, odds, best, books, all}}.

    `odds` is the median price across books, `best` the longest price any book offers."""
    directory = Path(directory) if directory is not None else LINES_DIR
    if not directory.exists():
        return {}
    stamp = ("td",) + tuple(sorted((p.name, p.stat().st_mtime) for p in list(directory.glob("lines_*.csv")) + list(directory.glob("props_*.csv"))))
    cached = _cache.get(("td", str(directory)))
    if cached and cached[0] == stamp:
        data = cached[1]
    else:
        data = _read_tds(directory)
        _cache[("td", str(directory))] = (stamp, data)
    home, away = ALIASES.get(game["home_team"], game["home_team"]), ALIASES.get(game["away_team"], game["away_team"])
    day = date.fromisoformat(game["gameday"])
    best = None
    for (h, a, d), entry in data.items():
        if h == home and a == away:
            gap = abs((date.fromisoformat(d) - day).days)
            if gap <= 1 and (best is None or gap < best[0]):
                best = (gap, entry)
    if not best:
        return {}
    out = {}
    for nm, slot in best[1].items():
        prices = slot["books"]
        top_book, top = max(prices.items(), key=lambda kv: kv[1])
        out[nm] = {
            "name": slot["name"], "odds": _median_price(list(prices.values())), "books": len(prices),
            "best": {"book": top_book, "odds": round(top)},
            "all": sorted(({"book": b, "odds": round(v)} for b, v in prices.items()), key=lambda x: -x["odds"]),
        }
    return out
