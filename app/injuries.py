"""Weekly injury reports from nflverse.

The report is the one teams file before each game (final status by Friday). Two things come out of it:

    status:  a player's own status that week (Out, Doubtful, Questionable)
    out:     the teammates listed Out or Doubtful, which tells the model whose snaps and touches are
             up for grabs

Reports exist from 2009. Probable (dropped by the league in 2016) counts as healthy.
"""

from __future__ import annotations

import csv
from pathlib import Path

from .data import DEFAULT_PATH as GAMES_PATH

INJURY_DIR = Path(GAMES_PATH).parent / "injuries"
ALIASES = {"OAK": "LV", "SD": "LAC", "STL": "LA", "LAR": "LA"}
ABSENT = ("Out", "Doubtful")


def empty() -> dict:
    return {"status": {}, "out": {}, "posted": set()}


def load_injuries(directory: Path | str | None = None) -> dict:
    """{"status": {(season, week, gsis): status}, "out": {(season, week, team): [(gsis, name)]},
    "posted": {(season, week)}}. Empty if nothing has been downloaded."""
    directory = Path(directory) if directory is not None else INJURY_DIR
    out = empty()
    for path in sorted(directory.glob("injuries_*.csv")):
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if not row.get("gsis_id") or not row.get("week"):
                    continue
                season, week = int(row["season"]), int(row["week"])
                out["posted"].add((season, week))
                status = row["report_status"]
                if status not in ("Out", "Doubtful", "Questionable"):
                    continue
                team = ALIASES.get(row["team"], row["team"])
                out["status"][(season, week, row["gsis_id"])] = status
                if status in ABSENT:
                    out["out"].setdefault((season, week, team), []).append((row["gsis_id"], row["full_name"]))
    return out
