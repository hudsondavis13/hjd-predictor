import math

import pytest
from fastapi.testclient import TestClient

from app import props, props_service
from app.main import app


def make_rows(values_by_week, player="p1", position="WR", opponent="KC"):
    rows = []
    for i, v in enumerate(values_by_week):
        rows.append(
            {
                "player_id": player, "player_display_name": "Test Player", "position": position,
                "season": 2020 + i // 17, "week": i % 17 + 1, "season_type": "REG", "team": "BUF",
                "opponent_team": opponent, "attempts": 0.0, "carries": 0.0, "targets": 5.0,
                "passing_yards": 0.0, "rushing_yards": 0.0, "receiving_yards": float(v), "receptions": 3.0,
                "rushing_epa": 0.0, "passing_epa": 0.0, "sacks_suffered": 0.0,
                "touches": 5.0, "tds": 1.0 if i % 3 == 0 else 0.0,
            }
        )
    return rows


def test_gamma_cdf_matches_exponential():
    # shape 1 is the exponential distribution
    for x in (0.1, 1.0, 3.0, 10.0):
        assert gamma_cdf_close(x, 1.0, 2.0)


def gamma_cdf_close(x, shape, scale):
    return props.gamma_cdf(x, shape, scale) == pytest.approx(1 - math.exp(-x / scale), abs=1e-9)


def test_gamma_cdf_matches_known_values():
    # Erlang(k=3, scale=1): P(X <= 2) = 1 - e^-2 (1 + 2 + 2)
    assert props.gamma_cdf(2.0, 3.0, 1.0) == pytest.approx(1 - math.exp(-2) * 5, abs=1e-9)
    # continued-fraction branch (x well above shape)
    assert props.gamma_cdf(20.0, 3.0, 1.0) == pytest.approx(1 - math.exp(-20) * (1 + 20 + 200), abs=1e-9)
    assert props.gamma_cdf(0.0, 2.0, 1.0) == 0.0


def test_prob_over_is_monotonic_and_bounded():
    ps = [props.prob_over(line, 60.0, 0.4) for line in (20, 40, 60, 80, 120)]
    assert ps == sorted(ps, reverse=True)
    assert all(0 < p < 1 for p in ps)
    assert props.prob_over(10, 0.0, 0.4) == 0.0


def test_gamma_over_line_at_mean_is_below_half():
    # Right-skewed: the mean sits above the median.
    assert props.prob_over(60.0, 60.0, 0.4) < 0.5


def test_pseudo_line_is_half_point_near_median():
    assert props._pseudo_line([50, 60, 70, 80, 90]) == 70.5
    assert props._pseudo_line([4, 4, 5, 5]) == 4.5
    assert props._pseudo_line([2, 3]) == 2.5


def test_no_projection_without_history():
    state = props.MarketState(props.MARKETS["receiving_yards"])
    assert state.project("p1", "WR", "KC") is None


def test_projection_shrinks_toward_position_mean_with_short_history():
    state = props.MarketState(props.MARKETS["receiving_yards"])
    for r in make_rows([100, 100, 100]):
        state.learn(r, r["receiving_yards"], None)
    # position mean is 100 here, so push it away with other players
    for i in range(30):
        state.learn({"player_id": f"o{i}", "position": "WR", "opponent_team": "KC"}, 20.0, None)
    _, base = state.project("p1", "WR", "KC")
    assert 20 < base < 100


def test_walk_forward_ignores_the_future():
    """Changing games after week N must not change any prediction made at or before week N."""
    spec_values = [60, 70, 55, 80, 65, 75, 60, 70, 85, 50, 65, 70]
    a = props.walk_forward_market(make_rows(spec_values), "receiving_yards", eval_from=2020)
    changed = spec_values[:9] + [500, 500, 500]
    b = props.walk_forward_market(make_rows(changed), "receiving_yards", eval_from=2020)
    assert len(a) == len(b) > 0
    for ra, rb in zip(a[:4], b[:4]):
        assert ra["projection"] == rb["projection"]
        assert ra["p_over"] == rb["p_over"]
        assert ra["line"] == rb["line"]
    # and the very game being predicted never leaks into its own projection
    spiked = make_rows(spec_values)
    spiked[8]["receiving_yards"] = 9999.0
    c = props.walk_forward_market(spiked, "receiving_yards", eval_from=2020)
    idx = next(i for i, r in enumerate(a) if r["week"] == 9)
    assert c[idx]["projection"] == a[idx]["projection"]


def test_players_below_the_floor_get_no_line():
    out = props.walk_forward_market(make_rows([5] * 12), "receiving_yards", eval_from=2020)
    assert out == []


def test_summary_reports_benchmarks():
    rows = make_rows([60, 70, 55, 80, 65, 75, 60, 70, 85, 50, 65, 70, 60, 75, 80, 55])
    summary = props.summarize_market(props.walk_forward_market(rows, "receiving_yards", eval_from=2020))
    assert summary["n"] > 0
    assert {"model", "last5", "season_avg", "position_mean", "model_with_opponent"} <= set(summary["errors"])
    assert summary["brier_constant"] == pytest.approx(summary["over_rate"] * (1 - summary["over_rate"]))
    assert summary["calibration"]


def test_calibration_bins_cover_every_record():
    recs = [{"p_over": p, "went_over": p > 0.5} for p in (0.05, 0.15, 0.55, 0.95, 1.0)]
    table = props.calibration(recs)
    assert sum(b["n"] for b in table) == 5


@pytest.fixture
def client(monkeypatch):
    props_service.rows.cache_clear()
    props_service._replays.cache_clear()
    props_service._summaries.cache_clear()
    rows = make_rows([60, 70, 55, 80, 65, 75, 60, 70, 85, 50, 65, 70, 60, 75, 80, 55])
    monkeypatch.setattr(props_service, "rows", lambda: rows)
    monkeypatch.setattr(props_service, "backtest", lambda: props.backtest_all(rows, eval_from=2020))
    yield TestClient(app)
    props_service._replays.cache_clear()
    props_service._summaries.cache_clear()


def test_api_backtest_lists_every_market(client):
    body = client.get("/props/backtest").json()
    assert set(body["markets"]) == set(props.MARKETS)
    assert body["markets"]["receiving_yards"]["label"] == "Receiving yards"


def test_api_project_returns_probabilities(client):
    r = client.get("/props/project", params={"player": "test", "market": "receiving_yards", "line": 60.5, "opponent": "kc"})
    assert r.status_code == 200
    body = r.json()
    assert body["p_over"] + body["p_under"] == pytest.approx(1.0)
    assert body["projection"] > 0
    assert body["data_through"] == {"season": 2021, "week": 8} or set(body["data_through"]) == {"season", "week"}


def test_api_project_errors(client):
    assert client.get("/props/project", params={"player": "nobody", "market": "receiving_yards"}).status_code == 404
    assert client.get("/props/project", params={"player": "test", "market": "bogus"}).status_code == 422


def week_of(team, opponent, carries, rush_epa, attempts=30.0, pass_epa=0.0):
    return {
        "team": team, "opponent_team": opponent, "carries": carries, "rushing_epa": rush_epa,
        "attempts": attempts, "passing_epa": pass_epa, "sacks_suffered": 2.0,
    }


def test_team_efficiency_rates_offense_and_defense():
    eff = props.TeamEfficiency()
    for _ in range(6):
        # AAA runs well against BBB; the other two teams are average
        eff.update_week([week_of("AAA", "BBB", 30, 6.0), week_of("BBB", "AAA", 25, 0.0),
                         week_of("CCC", "DDD", 28, 0.0), week_of("DDD", "CCC", 28, 0.0)])
    assert eff.rating("AAA", "off", "run") > 0
    assert eff.rating("BBB", "def", "run") > 0  # BBB allows a lot of EPA per play
    assert eff.rating("CCC", "off", "run") < eff.rating("AAA", "off", "run")


def test_efficiency_rating_is_shrunk_for_short_samples():
    short, long = props.TeamEfficiency(), props.TeamEfficiency()
    league = [week_of("CCC", "DDD", 28, 0.0), week_of("DDD", "CCC", 28, 0.0)]
    short.update_week(league + [week_of("AAA", "BBB", 30, 6.0)])
    for _ in range(8):
        long.update_week(league + [week_of("AAA", "BBB", 30, 6.0)])
    assert 0 < short.rating("AAA", "off", "run") < long.rating("AAA", "off", "run")


def test_efficiency_betas_start_at_zero_and_learn_direction():
    state = props.MarketState(props.MARKETS["rushing_yards"])
    assert state.efficiency_betas() == (0.0, 0.0)
    for _ in range(2000):  # weak defenses (positive feature) always give 20% more yards
        state.learn_efficiency((0.0, 1.0), 50.0, 60.0)
        state.learn_efficiency((0.0, -1.0), 50.0, 40.0)
    assert state.efficiency_betas()[1] > 0.1
    assert abs(state.efficiency_betas()[0]) < 1e-9


def test_efficiency_factor_is_clipped():
    state = props.MarketState(props.MARKETS["rushing_yards"])
    state.xtx[1][1], state.xty[1] = 1e9, 1e9 * 5
    state.efficiency.games[("DEF", "def", "run")] = [(30.0, 60.0)] * 10
    state.efficiency.league_plays["run"], state.efficiency.league_epa["run"] = 1000.0, 0.0
    assert state.efficiency_factor("OFF", "DEF") == props.EFF_CLIP[1]


def test_future_efficiency_never_changes_earlier_projections():
    base = make_rows([60, 70, 55, 80, 65, 75, 60, 70, 85, 50, 65, 70])
    other = make_rows([60, 70, 55, 80, 65, 75, 60, 70, 85, 50, 65, 70])
    for r in other[9:]:  # wildly different passing efficiency in the last three weeks only
        r["passing_epa"] = 40.0
        r["attempts"] = 30.0
    a = props.walk_forward_market(base, "receiving_yards", eval_from=2020)
    b = props.walk_forward_market(other, "receiving_yards", eval_from=2020)
    cutoff = [x for x in a if (x["season"], x["week"]) <= (2020, 9)]
    for ra, rb in zip(cutoff, b):
        assert ra["projection"] == rb["projection"]


def test_gamma_median_is_below_mean_and_splits_probability():
    median = props.gamma_median(60.0, 0.5)
    assert median < 60.0
    assert props.gamma_cdf(median, 1 / 0.5, 60.0 * 0.5) == pytest.approx(0.5, abs=1e-6)


def test_project_player_reports_fair_line_and_odds():
    state = props.train_state(make_rows([60, 70, 55, 80, 65, 75, 60, 70, 85, 50, 65, 70]), "receiving_yards")
    row = make_rows([60])[0]
    out = props.project_player(state, row, "KC", line=60.5)
    assert out["fair_line"] % 1 == 0.5
    assert abs(out["fair_line"] - out["median"]) <= 0.5
    assert out["over_fair_odds"] != out["under_fair_odds"]
    assert out["p_over"] + out["p_under"] == pytest.approx(1.0)


def test_api_players_and_recent_games(client, monkeypatch):
    monkeypatch.setattr(props_service, "next_game", lambda team: {"season": 2020, "week": 18, "opponent": "LAC", "home": True, "home_team": "BUF", "gameday": "2099-01-01", "gametime": "13:00", "roof": "outdoors", "location": "Home"})
    assert client.get("/props/players", params={"q": "te"}).json()[0]["markets"] == ["receiving_yards", "receptions"]
    assert client.get("/props/players", params={"q": "x"}).json() == []
    body = client.get("/props/project", params={"player": "test", "market": "receiving_yards"}).json()
    assert body["opponent"] == "LAC" and body["opponent_source"] == "next game"
    assert len(body["recent_games"]) == 8 and body["recent_games"][-1]["value"] > 0



def test_forecast_reliability_falls_with_lead_time_and_has_a_floor():
    assert props.forecast_reliability(None) == 1.0
    assert props.forecast_reliability(1) == 1.0
    assert 0.5 < props.forecast_reliability(3) < 1.0
    assert props.forecast_reliability(5) == 0.5 == props.forecast_reliability(14)


def test_forecast_weather_effect_is_scaled_toward_none_for_distant_games():
    rows = make_rows([60, 70, 55, 80, 65, 75, 60, 70, 85, 50, 65, 70] * 3)
    state = props.train_state(rows, "receiving_yards")
    state.xtx[props.F_WIND][props.F_WIND] = 500.0
    state.xty[props.F_WIND] = -60.0  # wind has hurt in the past
    state._betas.clear()
    wx = {"roof": "outdoors", "temp": 50.0, "wind": 30.0, "precip": 0.0}
    near = props.project_player(state, rows[-1], "KC", wx=wx, lead_days=0)
    far = props.project_player(state, rows[-1], "KC", wx=wx, lead_days=6)
    assert near["weather_factor"] < 1.0
    assert abs(far["weather_factor"] - (1 + 0.5 * (near["weather_factor"] - 1))) < 1e-9
    assert far["projection"] > near["projection"]
