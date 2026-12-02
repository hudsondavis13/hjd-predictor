"""Walk-forward backtest and probabilistic scoring.

Games are processed strictly in chronological order: every prediction is made
using only information available before kickoff, then the model is updated.
This is the leakage-free alternative to a random train/test split.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence

from .elo import EloModel

EPS = 1e-12


def log_loss(probs: Sequence[float], outcomes: Sequence[float]) -> float:
    total = 0.0
    for p, y in zip(probs, outcomes):
        p = min(max(p, EPS), 1.0 - EPS)
        total += -(y * math.log(p) + (1.0 - y) * math.log(1.0 - p))
    return total / len(probs)


def brier_score(probs: Sequence[float], outcomes: Sequence[float]) -> float:
    return sum((p - y) ** 2 for p, y in zip(probs, outcomes)) / len(probs)


def calibration_table(
    probs: Sequence[float], outcomes: Sequence[float], bins: int = 10
) -> list[dict]:
    """Bucket predictions and compare mean predicted vs. observed win rate."""
    buckets: list[list[tuple[float, float]]] = [[] for _ in range(bins)]
    for p, y in zip(probs, outcomes):
        idx = min(int(p * bins), bins - 1)
        buckets[idx].append((p, y))
    rows = []
    for i, items in enumerate(buckets):
        if not items:
            continue
        rows.append(
            {
                "bin": f"{i / bins:.1f}-{(i + 1) / bins:.1f}",
                "n": len(items),
                "mean_predicted": sum(p for p, _ in items) / len(items),
                "observed_rate": sum(y for _, y in items) / len(items),
            }
        )
    return rows


@dataclass
class BacktestResult:
    n_games: int
    log_loss: float
    brier: float
    accuracy: float
    baseline_log_loss: float
    calibration: list[dict]
    predictions: list[dict]


def walk_forward(
    games: Iterable[dict], model: EloModel | None = None, warmup_seasons: int = 1
) -> BacktestResult:
    """Run Elo over games sorted by (season, week, date).

    Each game dict needs: season, week, home_team, away_team, home_score,
    away_score. Predictions from the first `warmup_seasons` seasons are used
    to build ratings but excluded from scoring.
    """
    model = model or EloModel()
    ordered = sorted(games, key=lambda g: (g["season"], g["week"], g.get("gameday", "")))
    first_season = ordered[0]["season"]
    current_season = first_season

    probs: list[float] = []
    outcomes: list[float] = []
    records: list[dict] = []

    for g in ordered:
        if g["season"] != current_season:
            model.new_season()
            current_season = g["season"]

        neutral = bool(g.get("neutral", False))
        p = model.predict_home_win(g["home_team"], g["away_team"], neutral)

        if g["home_score"] > g["away_score"]:
            y = 1.0
        elif g["home_score"] < g["away_score"]:
            y = 0.0
        else:
            y = 0.5

        if g["season"] >= first_season + warmup_seasons:
            probs.append(p)
            outcomes.append(y)
            records.append(
                {
                    "game_id": g.get("game_id"),
                    "season": g["season"],
                    "week": g["week"],
                    "market_home_prob": g.get("market_home_prob"),
                    "home_team": g["home_team"],
                    "away_team": g["away_team"],
                    "p_home": p,
                    "home_won": y,
                }
            )

        model.update(
            g["home_team"], g["away_team"], g["home_score"], g["away_score"], neutral
        )

    if not probs:
        raise ValueError("No games left to score after warmup")

    home_rate = sum(outcomes) / len(outcomes)
    baseline = log_loss([home_rate] * len(outcomes), outcomes)
    correct = sum(1 for p, y in zip(probs, outcomes) if y != 0.5 and (p > 0.5) == (y == 1.0))
    decided = sum(1 for y in outcomes if y != 0.5)

    return BacktestResult(
        n_games=len(probs),
        log_loss=log_loss(probs, outcomes),
        brier=brier_score(probs, outcomes),
        accuracy=correct / decided if decided else 0.0,
        baseline_log_loss=baseline,
        calibration=calibration_table(probs, outcomes),
        predictions=records,
    )
