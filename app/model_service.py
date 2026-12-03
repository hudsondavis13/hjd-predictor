"""Trains the Elo model on the full game history and serves predictions."""

from __future__ import annotations

from functools import lru_cache

from .backtest import BacktestResult, walk_forward
from .data import DEFAULT_PATH, load_games
from .elo import EloModel
from .odds import decimal_to_american


def train(games: list[dict]) -> EloModel:
    """Run Elo through every completed game; returns ratings as of the last one."""
    model = EloModel()
    current = None
    for g in sorted(games, key=lambda g: (g["season"], g["week"], g["gameday"])):
        if current is not None and g["season"] != current:
            model.new_season()
        current = g["season"]
        model.update(g["home_team"], g["away_team"], g["home_score"], g["away_score"], g["neutral"])
    return model


@lru_cache(maxsize=1)
def trained_model() -> EloModel:
    if not DEFAULT_PATH.exists():
        raise FileNotFoundError(
            "NFL data not found. Run `python scripts/fetch_data.py` first."
        )
    return train(load_games())


@lru_cache(maxsize=1)
def engine():
    """The game engine (Elo, totals and lineup models) run through every completed game."""
    from . import engine as game_engine, props_service, weather

    if not DEFAULT_PATH.exists():
        raise FileNotFoundError("NFL data not found. Run `python scripts/fetch_data.py` first.")
    return game_engine.train(
        load_games(), props_service.rows(), props_service.game_injury_history(), weather.load_history(DEFAULT_PATH)
    )


def fair_american(prob: float) -> int:
    """Fair (no-vig) American odds for a probability."""
    prob = min(max(prob, 1e-6), 1 - 1e-6)
    return int(decimal_to_american(1.0 / prob))


def predict(home: str, away: str, neutral: bool = False) -> dict:
    model = trained_model()
    p_home = model.predict_home_win(home.upper(), away.upper(), neutral)
    return {
        "home": home.upper(),
        "away": away.upper(),
        "home_rating": round(model.rating(home.upper()), 1),
        "away_rating": round(model.rating(away.upper()), 1),
        "home_win_prob": round(p_home, 4),
        "away_win_prob": round(1 - p_home, 4),
        "home_fair_odds": fair_american(p_home),
        "away_fair_odds": fair_american(1 - p_home),
    }


@lru_cache(maxsize=1)
def backtest_summary() -> dict:
    from .backtest import brier_score, calibration_table, log_loss

    games = load_games()
    first = min(g["season"] for g in games)
    result: BacktestResult = walk_forward(games, warmup_seasons=2006 - first)

    elo_p, mkt_p, y = [], [], []
    for r in result.predictions:
        if r["market_home_prob"] is None or r["home_won"] == 0.5:
            continue
        elo_p.append(r["p_home"])
        mkt_p.append(r["market_home_prob"])
        y.append(r["home_won"])

    seasons = [r["season"] for r in result.predictions]
    return {
        "games_scored": len(y),
        "first_season": min(seasons),
        "last_season": max(seasons),
        "elo_log_loss": log_loss(elo_p, y),
        "market_log_loss": log_loss(mkt_p, y),
        "baseline_log_loss": result.baseline_log_loss,
        "elo_brier": brier_score(elo_p, y),
        "market_brier": brier_score(mkt_p, y),
        "calibration": calibration_table(elo_p, y),
        "market_calibration": calibration_table(mkt_p, y),
    }


def latest_season_ratings(model: EloModel, games: list[dict], seasons: int = 2) -> dict:
    """Ratings for teams that played in the most recent `seasons` seasons.

    Looking back two seasons keeps every active team in the list early in a
    season, while still dropping defunct franchise codes (OAK, SD, STL, ...).
    """
    latest = max(g["season"] for g in games)
    active = {
        t
        for g in games
        if g["season"] > latest - seasons
        for t in (g["home_team"], g["away_team"])
    }
    teams = [{"team": t, "rating": round(model.rating(t), 1)} for t in active]
    teams.sort(key=lambda r: (-r["rating"], r["team"]))
    return {"season": latest, "teams": teams}


@lru_cache(maxsize=1)
def current_ratings() -> dict:
    model = trained_model()  # raises FileNotFoundError if data is missing
    return latest_season_ratings(model, load_games())
