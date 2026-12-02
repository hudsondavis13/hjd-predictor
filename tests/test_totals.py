import pytest

from app import totals


def game(i, season, home, away, hs, as_, total_line=None, neutral=False):
    return {
        "game_id": f"g{i}", "season": season, "week": (i % 17) + 1, "gameday": f"{season}-09-{(i % 28) + 1:02d}",
        "home_team": home, "away_team": away, "home_score": hs, "away_score": as_, "neutral": neutral,
        "total_line": total_line,
    }


def test_solve_and_ridge_recover_a_known_line():
    assert totals.solve([[2.0, 0.0], [0.0, 4.0]], [2.0, 8.0]) == pytest.approx([1.0, 2.0])
    xs = [[float(i)] for i in range(1, 30)]
    ys = [-2.0 * x[0] for x in xs]
    assert totals.ridge(xs, ys, 1e-6)[0] == pytest.approx(-2.0, rel=1e-3)


def test_wx_vector_flags_domes_and_zeroes_unknowns():
    assert totals.wx_vector(None) == [0.0, 0.0, 0.0, 0.0]
    assert totals.wx_vector({"roof": "dome", "temp": None, "wind": None, "precip": None})[3] == 1.0
    wind, cold, rain, dome = totals.wx_vector({"roof": "outdoors", "temp": 30, "wind": 20, "precip": 5})
    assert (wind, cold, rain, dome) == pytest.approx((1.0, 1.0, 1.0, 0.0))


def test_a_high_scoring_team_raises_the_projection_for_its_games():
    m = totals.TotalsModel()
    before = m.predict("AAA", "BBB")["total"]
    for i in range(30):
        m.update(game(i, 2020, "AAA", "CCC", 35, 17))
    assert m.predict("AAA", "BBB")["total"] > before + 2
    assert m.offense["AAA"] > 0 and m.defense["CCC"] > 0


def test_home_edge_is_zero_on_a_neutral_field_and_does_not_change_the_total():
    m = totals.TotalsModel()
    h, a = m.sides("A", "B")
    assert h - a == pytest.approx(m.home_edge)
    assert m.sides("A", "B", neutral=True)[0] == m.sides("A", "B", neutral=True)[1]
    assert h + a == pytest.approx(m.league_total)


def test_season_change_shrinks_ratings():
    m = totals.TotalsModel()
    m.update(game(1, 2020, "A", "B", 40, 10))
    before = m.offense["A"]
    m.update(game(2, 2021, "C", "D", 20, 20))
    assert m.offense["A"] == pytest.approx(before * (1 - m.regression))


def test_weather_effect_is_learned_from_past_games_only():
    games = []
    for i in range(900):
        windy = i % 3 == 0
        games.append(game(i, 2010 + i // 150, "H%d" % (i % 8), "V%d" % (i % 7), 12 if windy else 24, 10 if windy else 22))
    wx = {g["game_id"]: {"roof": "outdoors", "temp": 60, "wind": 25 if i % 3 == 0 else 5, "precip": 0} for i, g in enumerate(games)}
    rows = totals.walk_forward(games, wx)
    assert rows[0]["weather"] == 0.0  # nothing known before the first game
    by_id = {r["game_id"]: r for r in rows}
    assert by_id["g897"]["weather"] < -5.0  # a gusty game is learned to score far less
    assert by_id["g898"]["weather"] == 0.0
    m = totals.train(games, wx)
    assert m.beta[0] < -3.0


def test_prob_over_is_even_at_the_projection_and_drops_pushes():
    over, under = totals.prob_over(44.5, 44.5, 13.0)
    assert over == pytest.approx(0.5, abs=0.02) and over + under == pytest.approx(1.0)
    o, u = totals.prob_over(44.0, 44.0, 13.0)
    assert o + u == pytest.approx(1.0)
    assert totals.prob_over(40.5, 48.0, 13.0)[0] > 0.7


def test_fair_line_rounds_to_half_points():
    assert totals.fair_line(44.2) == 44.0
    assert totals.fair_line(44.3) == 44.5
    assert totals.fair_line(44.74) == 44.5


def test_backtest_scores_model_and_market_on_the_same_games():
    rows = [
        {"game_id": str(i), "season": 2020, "week": 1, "projection": 40.0 + (i % 3), "weather": 0.0, "sd": 13.0,
         "actual": 41 + (i % 5), "market": 41.5}
        for i in range(60)
    ] + [{"game_id": "x", "season": 2020, "week": 1, "projection": 40.0, "weather": 0.0, "sd": 13.0, "actual": 50, "market": None}]
    b = totals.backtest(rows, eval_from=2020)
    assert b["n_games"] == 60  # the game without a closing total is left out
    assert b["market"]["mae"] > 0 and b["model"]["mae"] > 0
    assert {p["min_gap"] for p in b["picks"]} == {1.0, 2.0, 3.0}
    assert totals.backtest(rows, eval_from=2030) == {"n_games": 0}
