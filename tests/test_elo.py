import pytest

from app.elo import EloModel


def test_equal_teams_favor_home():
    m = EloModel()
    p = m.predict_home_win("A", "B")
    assert p == pytest.approx(1 / (1 + 10 ** (-48 / 400)))
    assert p > 0.5


def test_neutral_site_is_a_coin_flip_for_equal_teams():
    assert EloModel().predict_home_win("A", "B", neutral=True) == pytest.approx(0.5)


def test_update_conserves_total_rating():
    m = EloModel()
    m.update("A", "B", 27, 10)
    assert m.rating("A") + m.rating("B") == pytest.approx(3000.0)


def test_winner_gains_loser_drops():
    m = EloModel()
    m.update("A", "B", 24, 17)
    assert m.rating("A") > 1500
    assert m.rating("B") < 1500


def test_blowout_moves_ratings_more_than_close_game():
    close, blowout = EloModel(), EloModel()
    close.update("A", "B", 21, 20)
    blowout.update("A", "B", 45, 10)
    assert blowout.rating("A") > close.rating("A")


def test_upset_moves_ratings_more_than_expected_win():
    expected, upset = EloModel(), EloModel()
    expected.ratings = {"A": 1650.0, "B": 1350.0}
    upset.ratings = {"A": 1650.0, "B": 1350.0}
    expected.update("A", "B", 24, 17)  # favorite wins
    upset.update("B", "A", 24, 17)  # underdog wins at home
    gain_expected = expected.rating("A") - 1650.0
    gain_upset = upset.rating("B") - 1350.0
    assert gain_upset > gain_expected


def test_tie_is_nearly_neutral_for_equal_teams_with_home_edge():
    m = EloModel()
    m.update("A", "B", 20, 20)
    # Home team was a slight favorite, so a tie costs it a little.
    assert m.rating("A") < 1500
    assert m.rating("B") > 1500


def test_new_season_regresses_toward_mean():
    m = EloModel()
    m.ratings = {"A": 1700.0, "B": 1300.0}
    m.new_season()
    assert m.rating("A") == pytest.approx(1700 + (1505 - 1700) / 3)
    assert m.rating("B") == pytest.approx(1300 + (1505 - 1300) / 3)


def test_unseen_team_starts_at_initial_rating():
    assert EloModel().rating("NEW") == 1500.0
