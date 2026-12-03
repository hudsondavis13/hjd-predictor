"""Download current NFL sportsbook lines from The Odds API and save them as a CSV.

    python scripts/fetch_lines.py              # spreads, totals and moneylines for the whole slate
    python scripts/fetch_lines.py --props      # also player props, one request per game (costs more credits)
    python scripts/fetch_lines.py --props-only # props only for games in the next 5 days (game lines are not fetched again)
    python scripts/fetch_lines.py --props-only --days 3   # a shorter window costs fewer credits
    python scripts/fetch_lines.py --force      # fetch again even though a file from the last 6 hours exists
    python scripts/fetch_lines.py --yes        # skip the "this will use N credits" question with --props

Get a free key at https://the-odds-api.com, then either set the ODDS_API_KEY environment variable or put
the key alone in data/odds_api_key.txt (that file is not committed). Each run writes
data/lines/lines_<date>_<time>.csv and prints how many credits are left this month. Game lines cost 3
credits for the whole slate; each game's props cost 1 credit per market (5 per game: four yardage/reception markets and anytime touchdown).
"""

import csv
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
LINES_DIR = ROOT / "data" / "lines"
KEY_FILE = ROOT / "data" / "odds_api_key.txt"
BASE = "https://api.the-odds-api.com/v4/sports/americanfootball_nfl"
GAME_MARKETS = "h2h,spreads,totals"
PROP_MARKETS = "player_pass_yds,player_rush_yds,player_reception_yds,player_receptions,player_anytime_td"
FIELDS = ["fetched_at", "event_id", "commence_time", "home_team", "away_team", "bookmaker", "market", "outcome", "player", "point", "price"]


def api_key() -> str:
    key = os.environ.get("ODDS_API_KEY", "").strip()
    if not key and KEY_FILE.exists():
        key = KEY_FILE.read_text().strip()
    if not key:
        sys.exit("No API key. Set ODDS_API_KEY or put the key in data/odds_api_key.txt (get one free at the-odds-api.com).")
    return key


def get(path: str, params: dict) -> tuple[object, str | None]:
    url = f"{BASE}{path}?{urlencode(params)}"
    try:
        with urlopen(Request(url, headers={"User-Agent": "hjd-predictor/0.1 (portfolio project)"}), timeout=60) as resp:
            return json.load(resp), resp.headers.get("x-requests-remaining")
    except HTTPError as e:
        sys.exit(f"The Odds API said {e.code}: {e.read().decode(errors='replace')[:200]}")


def flatten(event: dict, fetched_at: str) -> list[dict]:
    """One row per bookmaker, market and outcome. Props carry the player in `player` (the outcome's description)."""
    rows = []
    for book in event.get("bookmakers", []):
        for market in book.get("markets", []):
            for o in market.get("outcomes", []):
                rows.append({
                    "fetched_at": fetched_at, "event_id": event.get("id"), "commence_time": event.get("commence_time"),
                    "home_team": event.get("home_team"), "away_team": event.get("away_team"),
                    "bookmaker": book.get("title") or book.get("key"), "market": market.get("key"),
                    "outcome": o.get("name"), "player": o.get("description", ""), "point": o.get("point", ""),
                    "price": o.get("price"),
                })
    return rows


def recent_file(hours: float = 6.0) -> Path | None:
    """A lines file written within the last few hours, if any, so a second run does not spend credits again."""
    if not LINES_DIR.exists():
        return None
    now = datetime.now().timestamp()
    fresh = [p for p in LINES_DIR.glob("lines_*.csv") if now - p.stat().st_mtime < hours * 3600]
    return max(fresh, key=lambda p: p.stat().st_mtime) if fresh else None


def prop_cost(games: int) -> int:
    return games * len(PROP_MARKETS.split(","))


def write(dest: Path, rows: list[dict]) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def option(name: str, default: float) -> float:
    if name in sys.argv:
        try:
            return float(sys.argv[sys.argv.index(name) + 1])
        except (IndexError, ValueError):
            sys.exit(f"{name} needs a number, for example {name} 3")
    return default


def starts_within(event: dict, days: float, now: datetime | None = None) -> bool:
    """True when the game kicks off in the next `days` days (and has not started)."""
    now = now or datetime.now(timezone.utc)
    start = datetime.fromisoformat(event["commence_time"].replace("Z", "+00:00"))
    return 0 <= (start - now).total_seconds() <= days * 86400


def main() -> None:
    key = api_key()
    props_only = "--props-only" in sys.argv
    props = "--props" in sys.argv or props_only
    days = option("--days", 5.0)
    recent = recent_file() if not props_only else None
    if recent and "--force" not in sys.argv:
        sys.exit(f"Already fetched recently ({recent.name}). Nothing was spent. Use --force to fetch again, or --props-only for props.")
    fetched = datetime.now().isoformat(timespec="seconds")
    rows: list[dict] = []
    if props_only:  # the events list is free, so no credits are spent finding the games
        events, left = get("/events", {"apiKey": key})
        left = left or "unknown"
    else:
        events, left = get("/odds", {"regions": "us", "markets": GAME_MARKETS, "oddsFormat": "american", "apiKey": key})
        rows = [r for e in events for r in flatten(e, fetched)]
    dest = LINES_DIR / f"{'props' if props_only else 'lines'}_{datetime.now():%Y-%m-%d_%H%M}.csv"
    if rows:
        write(dest, rows)  # saved now, so a problem with props cannot lose the game lines
        print(f"{len(events)} games with lines. Saved {dest.name}. Credits left this month: {left}")
    if not props:
        return
    games = [e for e in events if starts_within(e, days)]
    cost = prop_cost(len(games))
    if not games:
        sys.exit(f"No games start in the next {days:g} days.")
    if left not in (None, "unknown") and int(float(left)) < cost:
        sys.exit(f"Props for {len(games)} games would use about {cost} credits and you have {left}. Nothing spent on props; try --days 2.")
    if "--yes" not in sys.argv and input(f"Props for {len(games)} games starting in the next {days:g} days will use about {cost} credits ({left} left). Continue? [y/N] ").strip().lower() != "y":
        sys.exit("Skipped props. Nothing spent.")
    for e in games:
        data, left = get(f"/events/{e['id']}/odds", {"regions": "us", "markets": PROP_MARKETS, "oddsFormat": "american", "apiKey": key})
        rows += flatten(data, fetched)
        write(dest, rows)
        print(f"  props for {e['away_team']} at {e['home_team']} (credits left: {left})")
    print(f"Saved {dest} ({len(rows):,} rows). Credits left this month: {left}")


if __name__ == "__main__":
    main()
