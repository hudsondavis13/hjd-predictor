"""Backtest the Elo model against the de-vigged market on real NFL history.

Usage: python scripts/run_backtest.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.backtest import brier_score, calibration_table, log_loss, walk_forward
from app.data import load_games

FIRST_SCORED_SEASON = 2006  # first season with moneylines in the source data


def main() -> None:
    games = load_games()
    first_season = min(g["season"] for g in games)
    result = walk_forward(games, warmup_seasons=FIRST_SCORED_SEASON - first_season)

    # Head-to-head on games that have a market price and a decisive result.
    elo_p, mkt_p, y = [], [], []
    for r in result.predictions:
        if r["market_home_prob"] is None or r["home_won"] == 0.5:
            continue
        elo_p.append(r["p_home"])
        mkt_p.append(r["market_home_prob"])
        y.append(r["home_won"])

    summary = {
        "games_scored": len(y),
        "elo": {"log_loss": round(log_loss(elo_p, y), 4), "brier": round(brier_score(elo_p, y), 4)},
        "market_devigged": {
            "log_loss": round(log_loss(mkt_p, y), 4),
            "brier": round(brier_score(mkt_p, y), 4),
        },
        "home_rate_baseline_log_loss": round(result.baseline_log_loss, 4),
        "elo_calibration": [
            {k: (round(v, 3) if isinstance(v, float) else v) for k, v in row.items()}
            for row in calibration_table(elo_p, y)
        ],
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
