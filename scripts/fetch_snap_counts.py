"""Download weekly snap counts (2012 on) and the player ID table that links them to the stats files.

    python scripts/fetch_snap_counts.py

Writes data/nflverse/snaps/. About 15 small files, under a minute.
"""

import argparse
import sys
from datetime import date
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import snaps  # noqa: E402

BASE = "https://github.com/nflverse/nflverse-data/releases/download"
FIRST_SEASON = 2012


def download(url: str, dest: Path) -> bool:
    try:
        req = Request(url, headers={"User-Agent": "hjd-predictor/0.1 (portfolio project)"})
        with urlopen(req, timeout=120) as resp:
            dest.write_bytes(resp.read())
    except HTTPError as e:
        if e.code == 404:
            return False
        raise
    print(f"Saved {dest.name} ({dest.stat().st_size:,} bytes)")
    return True


def main() -> None:
    argparse.ArgumentParser().parse_args()
    snaps.SNAP_DIR.mkdir(parents=True, exist_ok=True)
    download(f"{BASE}/players/players.csv", snaps.SNAP_DIR / snaps.PLAYERS_FILE)
    for season in range(FIRST_SEASON, date.today().year + 1):
        if not download(f"{BASE}/snap_counts/snap_counts_{season}.csv", snaps.SNAP_DIR / f"snap_counts_{season}.csv"):
            print(f"No snap counts for {season} yet")


if __name__ == "__main__":
    main()
