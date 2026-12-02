"""Download public nflverse data: games (with moneylines) and weekly player stats.

    python scripts/fetch_data.py              # games + player stats 2006 to now
    python scripts/fetch_data.py --from 2015  # fewer player-stat seasons
"""

import argparse
from datetime import date
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent.parent / "data" / "nflverse"
GAMES_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
PLAYER_URL = "https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{season}.csv"


def download(url: str, dest: Path) -> bool:
    try:
        with urlopen(url, timeout=120) as resp:
            dest.write_bytes(resp.read())
    except HTTPError as e:
        if e.code == 404:
            return False
        raise
    print(f"Saved {dest.name} ({dest.stat().st_size:,} bytes)")
    return True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from", dest="first", type=int, default=2006)
    args = parser.parse_args()

    ROOT.mkdir(parents=True, exist_ok=True)
    download(GAMES_URL, ROOT / "games.csv")
    (ROOT / "player_stats").mkdir(exist_ok=True)
    for season in range(args.first, date.today().year + 1):
        if not download(PLAYER_URL.format(season=season), ROOT / "player_stats" / f"{season}.csv"):
            print(f"No player stats for {season} yet")


if __name__ == "__main__":
    main()
