"""Load NFL games (with historical moneylines) from the nflverse games file.

Source: https://github.com/nflverse/nfldata (data/games.csv). Download it with
`python scripts/fetch_data.py`; the raw file is gitignored.
"""

from __future__ import annotations

import csv
from pathlib import Path

from .odds import remove_vig

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "nflverse" / "games.csv"


def _num(value: str) -> float | None:
    if value in ("", "NA", None):
        return None
    return float(value)


def load_games(path: Path | str = DEFAULT_PATH, include_playoffs: bool = True) -> list[dict]:
    """Return completed games as dicts, with de-vigged market probability if available."""
    games: list[dict] = []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            home_score = _num(row["home_score"])
            away_score = _num(row["away_score"])
            if home_score is None or away_score is None:
                continue  # not played yet
            if not include_playoffs and row["game_type"] != "REG":
                continue

            home_ml = _num(row["home_moneyline"])
            away_ml = _num(row["away_moneyline"])
            market_home = None
            if home_ml and away_ml:
                market_home = remove_vig([home_ml, away_ml])[0]

            games.append(
                {
                    "game_id": row["game_id"],
                    "season": int(row["season"]),
                    "week": int(row["week"]),
                    "game_type": row["game_type"],
                    "gameday": row["gameday"],
                    "home_team": row["home_team"],
                    "away_team": row["away_team"],
                    "home_score": int(home_score),
                    "away_score": int(away_score),
                    "neutral": row["location"] == "Neutral",
                    "home_moneyline": home_ml,
                    "away_moneyline": away_ml,
                    "market_home_prob": market_home,
                    "total_line": _num(row["total_line"]),
                    "spread_line": _num(row["spread_line"]),  # positive when the home team is favored
                    "home_qb": row["home_qb_id"] or None,
                    "away_qb": row["away_qb_id"] or None,
                }
            )
    return games
