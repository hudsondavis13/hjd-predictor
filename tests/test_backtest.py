import math

import pytest

from app.backtest import brier_score, calibration_table, log_loss, walk_forward
from app.elo import EloModel


def game(season, week, home, away, hs, as_):
    return {
        "season": season,
        "week": week,
        "gameday": f"{season}-09-{week:02d}",
        "home_team": home,
        "away_team": away,
        "home_score": hs,
        "away_score": as_,
        "game_id": f"{season}_{week}_{home}_{away}",
        "market_home_prob": None,
    }


def test_log_loss_known_value():
    assert log_loss([0.5, 0.5], [1, 0]) == pytest.approx(math.log(2))


def test_log_loss_penalizes_confident_mistakes():
    assert log_loss([0.9], [0]) > log_loss([0.6], [0])


def test_log_loss_handles_extreme_probabilities():
    assert math.isfinite(log_loss([0.0, 1.0], [1, 0]))


def test_brier_score_known_value():
    assert brier_score([0.5, 0.5], [1, 0]) == pytest.approx(0.25)
    assert brier_score([1.0], [1]) == 0.0


def test_calibration_table_buckets():
    rows = calibration_table([0.05, 0.08, 0.95], [0, 0, 1], bins=10)
    assert [r["n"] for r in rows] == [2, 1]
    assert rows[0]["observed_rate"] == 0.0
    assert rows[1]["mean_predicted"] == pytest.approx(0.95)


def test_first_scored_prediction_uses_only_prior_information():
    # With no warmup, the very first prediction must come from a fresh model.
    games = [game(2020, 1, "A", "B", 30, 10), game(2020, 2, "A", "B", 30, 10)]
    result = walk_forward(games, warmup_seasons=0)
    fresh = EloModel().predict_home_win("A", "B")
    assert result.predictions[0]["p_home"] == pytest.approx(fresh)
    # After A won big at home, the second prediction must be higher.
    assert result.predictions[1]["p_home"] > result.predictions[0]["p_home"]


def test_warmup_seasons_are_excluded_from_scoring():
    games = [
        game(2019, 1, "A", "B", 24, 17),
        game(2019, 2, "B", "A", 20, 21),
        game(2020, 1, "A", "B", 24, 17),
    ]
    result = walk_forward(games, warmup_seasons=1)
    assert result.n_games == 1
    assert result.predictions[0]["season"] == 2020


def test_warmup_still_trains_the_model():
    games = [game(2019, w, "A", "B", 35, 7) for w in range(1, 6)] + [game(2020, 1, "A", "B", 24, 17)]
    scored = walk_forward(games, warmup_seasons=1).predictions[0]["p_home"]
    cold = EloModel().predict_home_win("A", "B")
    assert scored > cold


def test_no_games_after_warmup_raises():
    with pytest.raises(ValueError):
        walk_forward([game(2019, 1, "A", "B", 24, 17)], warmup_seasons=1)


def test_input_order_does_not_matter():
    games = [game(2020, 1, "A", "B", 24, 17), game(2020, 2, "B", "A", 10, 14), game(2020, 3, "A", "B", 3, 6)]
    forward = walk_forward(games, warmup_seasons=0)
    shuffled = walk_forward(list(reversed(games)), warmup_seasons=0)
    assert forward.log_loss == pytest.approx(shuffled.log_loss)
