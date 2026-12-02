"""Download hourly rain for every outdoor NFL game from Open-Meteo's free archive (no key needed).

    python scripts/fetch_weather_history.py            # all seasons in games.csv
    python scripts/fetch_weather_history.py --from 2015

Writes data/nflverse/precip_history.csv (game_id, precip_mm, snow_cm). It makes one request per
stadium per season (about 600 in all), pauses between them to stay polite, and saves as it goes, so
you can stop it and run it again to pick up where it left off. Takes roughly 10 to 15 minutes.
"""

import argparse
import csv
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import weather  # noqa: E402

OUT = weather.PRECIP_PATH
PAUSE_SECONDS = 1.0


def load_done() -> dict[str, dict]:
    done: dict[str, dict] = {}
    if OUT.exists():
        with open(OUT, newline="") as f:
            for row in csv.DictReader(f):
                done[row["game_id"]] = row
    return done


def save(done: dict[str, dict]) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["game_id", "precip_mm", "snow_cm"])
        writer.writeheader()
        for gid in sorted(done):
            writer.writerow(done[gid])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from", dest="first", type=int, default=2006)
    args = parser.parse_args()

    done = load_done()
    groups: dict[tuple[str, int], list[dict]] = defaultdict(list)
    with open(weather.GAMES_PATH, newline="") as f:
        for g in csv.DictReader(f):
            season = int(g["season"])
            if season < args.first or g["game_id"] in done or g["roof"] in weather.INDOOR_ROOFS:
                continue
            if g["location"] == "Neutral" or not g["gameday"] or not g["result"]:
                continue  # neutral sites have no stadium on file; unplayed games have no weather yet
            groups[(g["home_team"], season)].append(g)

    total = len(groups)
    print(f"{total} stadium-seasons to fetch ({len(done)} games already saved)")
    for n, ((team, season), games) in enumerate(sorted(groups.items(), key=lambda kv: (kv[0][1], kv[0][0])), 1):
        place = weather.stadium_location(team, season)
        if place is None:
            print(f"  skip {team} {season}: no stadium location")
            continue
        days = sorted(g["gameday"] for g in games)
        # archive times are UTC, and an evening game can run past midnight, so pad by a day
        url = weather.archive_url(place[0], place[1], days[0], _next_day(days[-1]))
        try:
            data = weather._get_json_slow(url)
        except Exception as e:  # keep going; the run can be repeated for what failed
            print(f"  fail {team} {season}: {e}")
            continue
        got = 0
        for g in games:
            res = weather.game_precip(data, weather.kickoff_utc(g["gameday"], g["gametime"]))
            if res:
                done[g["game_id"]] = {
                    "game_id": g["game_id"], "precip_mm": round(res["precip"], 2), "snow_cm": round(res["snow"], 2),
                }
                got += 1
        print(f"[{n}/{total}] {team} {season}: {got}/{len(games)} games")
        save(done)
        time.sleep(PAUSE_SECONDS)
    print(f"Done. {len(done)} games have rain data -> {OUT}")


def _next_day(day: str) -> str:
    from datetime import date, timedelta

    return (date.fromisoformat(day) + timedelta(days=1)).isoformat()


if __name__ == "__main__":
    main()
