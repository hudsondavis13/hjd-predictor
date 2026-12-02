"""Snap shares from nflverse's weekly snap counts.

A player's snap share is the fraction of his team's offensive snaps he was on the field for. The
model compares his share over the last two games with his usual share, so it can react when a role
grows or shrinks (a starter hurt, a rookie taking over) before his yardage catches up.

Snap counts exist from 2012. Earlier games, and players missing from the file, simply have no snap
data and get no adjustment.
"""

from __future__ import annotations

import csv
from pathlib import Path

from .data import DEFAULT_PATH as GAMES_PATH

SNAP_DIR = Path(GAMES_PATH).parent / "snaps"
PLAYERS_FILE = "players.csv"


def load_snaps(directory: Path | str | None = None) -> dict[tuple[str, str], float]:
    """(game_id, gsis player_id) -> offensive snap share (0 to 1). Empty if nothing has been downloaded."""
    directory = Path(directory) if directory is not None else SNAP_DIR
    players = directory / PLAYERS_FILE
    if not players.exists():
        return {}
    gsis_by_pfr: dict[str, str] = {}
    with open(players, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("pfr_id") and row.get("gsis_id"):
                gsis_by_pfr[row["pfr_id"]] = row["gsis_id"]
    out: dict[tuple[str, str], float] = {}
    for path in sorted(directory.glob("snap_counts_*.csv")):
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                gsis = gsis_by_pfr.get(row["pfr_player_id"])
                if gsis is None or row["offense_pct"] in ("", "NA"):
                    continue
                out[(row["game_id"], gsis)] = float(row["offense_pct"])
    return out
