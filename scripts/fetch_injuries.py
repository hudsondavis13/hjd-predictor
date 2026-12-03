"""Download weekly injury reports (2009 on) from nflverse.

    python scripts/fetch_injuries.py

Writes data/nflverse/injuries/. About 18 files, under a minute. Run it again each week during the
season to pick up the latest report (the current season's file is replaced).
"""

import sys
from datetime import date
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import injuries  # noqa: E402

BASE = "https://github.com/nflverse/nflverse-data/releases/download/injuries"
FIRST_SEASON = 2009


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
    """Past seasons never change, so only the current season is downloaded once the rest are on disk.
    Pass --all to download every season again."""
    redo = "--all" in sys.argv
    injuries.INJURY_DIR.mkdir(parents=True, exist_ok=True)
    this_year = date.today().year
    for season in range(FIRST_SEASON, this_year + 1):
        dest = injuries.INJURY_DIR / f"injuries_{season}.csv"
        if dest.exists() and season < this_year and not redo:
            continue
        if not download(f"{BASE}/injuries_{season}.csv", dest):
            print(f"No injury reports for {season} yet")


if __name__ == "__main__":
    main()
