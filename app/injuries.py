"""Weekly injury reports from nflverse.

The report is the one teams file before each game (final status by Friday). Two things come out of it:

    status:  a player's own status that week (Out, Doubtful, Questionable)
    out:     the teammates listed Out or Doubtful, which tells the model whose snaps and touches are
             up for grabs

Reports exist from 2009. Probable (dropped by the league in 2016) counts as healthy.
"""

from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path

from .data import DEFAULT_PATH as GAMES_PATH

INJURY_DIR = Path(GAMES_PATH).parent / "injuries"
ROSTER_DIR = Path(GAMES_PATH).parent / "rosters"
IR_MAX_WEEKS = None  # count a player on injured reserve for at most this many straight weeks (None: all of them)
ALIASES = {"OAK": "LV", "SD": "LAC", "STL": "LA", "LAR": "LA"}
ABSENT = ("Out", "Doubtful", "IR")


def known(inj: dict, season: int, week: int) -> bool:
    """True when the lineup for that week can be read: a posted report or a weekly roster (injured reserve)."""
    return (season, week) in inj["posted"] or (season, week) in inj.get("roster", ())


def empty() -> dict:
    return {"status": {}, "out": {}, "posted": set(), "roster": set(), "active": set()}


@lru_cache(maxsize=4)
def _read_rosters(directory: str) -> tuple[dict[str, list[tuple[int, int, str, str, str]]], frozenset]:
    """One pass over the roster files: each player's (season, week, status, team, name) rows, and the weeks covered."""
    rows: dict[str, list[tuple[int, int, str, str, str]]] = {}
    weeks: set[tuple[int, int]] = set()
    for path in sorted(Path(directory).glob("roster_weekly_*.csv")):
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if not r.get("week") or r.get("game_type", "REG") != "REG":
                    continue
                season, week = int(r["season"]), int(r["week"])
                weeks.add((season, week))
                if r.get("gsis_id"):
                    rows.setdefault(r["gsis_id"], []).append((season, week, r["status"], r["team"], r["full_name"]))
    return rows, frozenset(weeks)


def load_reserve(directory: Path | str, max_weeks: int | None = None) -> dict[tuple[int, int, str], list[tuple[str, str, int]]]:
    """Players on injured reserve from the weekly rosters: {(season, week, team): [(gsis, name, weeks on IR so far)]}.

    The roster's status for a week is set before that week's games, so it is known in advance. `max_weeks`
    keeps only a player's first few weeks on IR: after that the team's ratings have adapted to his absence."""
    rows, _ = _read_rosters(str(directory))
    out: dict[tuple[int, int, str], list[tuple[str, str, int]]] = {}
    for gsis, lst in rows.items():
        streak, prev_season = 0, None
        for season, week, status, team, name in sorted(lst):
            if season != prev_season:
                streak = 0
            prev_season = season
            if status != "RES":
                streak = 0
                continue
            streak += 1
            if max_weeks is None or streak <= max_weeks:
                out.setdefault((season, week, ALIASES.get(team, team)), []).append((gsis, name, streak))
    return out


def load_injuries(directory: Path | str | None = None, rosters: Path | str | None = "default", max_ir_weeks: int | None = "default") -> dict:
    """{"status": {(season, week, gsis): status}, "out": {(season, week, team): [(gsis, name)]},
    "posted": {(season, week)}}. Empty if nothing has been downloaded.

    Players on injured reserve (from the weekly rosters) are added to `out` with status "IR", unless the
    report already lists them. Pass rosters=None to leave them out."""
    if rosters == "default":
        rosters = ROSTER_DIR if directory is None else None
    if max_ir_weeks == "default":
        max_ir_weeks = IR_MAX_WEEKS
    directory = Path(directory) if directory is not None else INJURY_DIR
    out = _load_reports(directory)
    if rosters is not None and Path(rosters).exists():
        rows, weeks = _read_rosters(str(rosters))
        out["roster"] |= set(weeks)
        if weeks:  # who is on the active roster, for the latest season only (that is all the board needs)
            latest = max(w[0] for w in weeks)
            out["active"] = {(s_, w_, g) for g, lst in rows.items() for s_, w_, st, _, _ in lst if s_ == latest and st == "ACT"}
        for key, players in load_reserve(rosters, max_ir_weeks).items():
            season, week, _ = key
            listed = {g for g, _ in out["out"].get(key, [])}
            for gsis, name, _ in players:
                if gsis in listed or (season, week, gsis) in out["status"]:
                    continue
                out["status"][(season, week, gsis)] = "IR"
                out["out"].setdefault(key, []).append((gsis, name))
    return out


def _load_reports(directory: Path) -> dict:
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
