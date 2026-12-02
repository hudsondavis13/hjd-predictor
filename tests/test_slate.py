import pytest
from fastapi.testclient import TestClient

from app import model_service, props, props_service, slate
from app.elo import EloModel
from app.main import app
from tests.test_props import make_rows


def sched(game_id, season, week, day, away, home, spread="-3.5", home_score="", **extra):
    row = {
        "game_id": game_id, "season": str(season), "week": str(week), "game_type": "REG", "gameday": day,
        "gametime": "13:00", "away_team": away, "home_team": home, "home_score": home_score,
        "away_score": "20" if home_score else "", "location": "Home", "roof": "outdoors", "stadium": "Test Field",
        "spread_line": spread, "total_line": "44.5", "home_moneyline": "-180", "away_moneyline": "155",
        "home_spread_odds": "-110", "away_spread_odds": "-110", "over_odds": "-105", "under_odds": "-115",
    }
    row.update(extra)
    return row


@pytest.fixture
def schedule(monkeypatch):
    rows = [
        sched("2020_16_A_B", 2020, 16, "2020-12-20", "A", "B", home_score="24"),
        sched("2020_17_BUF_KC", 2020, 17, "2020-12-27", "KC", "BUF", spread="3"),
        sched("2020_17_X_Y", 2020, 17, "2020-12-26", "X", "Y", spread="NA", home_moneyline="NA", away_moneyline="NA"),
    ]
    monkeypatch.setattr(slate, "_schedule", lambda: rows)
    monkeypatch.setattr(model_service, "trained_model", lambda: EloModel())
    return rows


def test_current_week_is_the_earliest_unplayed_game(schedule):
    assert slate.current_week() == (2020, 17)


def test_current_week_when_the_season_is_over(monkeypatch):
    monkeypatch.setattr(slate, "_schedule", lambda: [sched("g", 2020, 16, "2020-12-20", "A", "B", home_score="24")])
    assert slate.current_week() == (2020, 16)


def test_home_spread_sign_follows_the_nflverse_convention(schedule):
    g = slate.game_summary(schedule[1])
    assert g["market"]["home_spread"] == -3.0  # spread_line +3 means the home team is favored by 3
    assert g["market"]["home_moneyline"] == -180 and g["market"]["over_odds"] == -105


def test_slate_orders_games_and_lists_weeks(schedule):
    s = slate.slate()
    assert (s["season"], s["week"]) == (2020, 17)
    assert [g["game_id"] for g in s["games"]] == ["2020_17_X_Y", "2020_17_BUF_KC"]
    assert [w["week"] for w in s["weeks"]] == [16, 17]
    assert slate.slate(2020, 16)["games"][0]["played"] is True


def test_model_side_compares_win_chance_with_the_devigged_market(schedule):
    g = slate.game_summary(schedule[1])
    m = g["model"]
    assert m["home_win_prob"] + m["away_win_prob"] == pytest.approx(1.0)
    assert m["home_edge"] == pytest.approx(-m["away_edge"])
    assert m["home_spread"] < 0  # equal ratings plus home field makes the home team a small favorite


def test_missing_market_lines_leave_the_model_edge_empty(schedule):
    g = slate.game_summary(schedule[2])
    assert g["market"]["home_spread"] is None and g["market"]["home_moneyline"] is None
    assert g["model"]["home_edge"] is None and g["model"]["home_win_prob"] > 0.5


@pytest.fixture
def client(schedule, monkeypatch):
    props_service.rows.cache_clear()
    props_service._replays.cache_clear()
    rows = make_rows([60, 70, 55, 80, 65, 75, 60, 70, 85, 50, 65, 70, 60, 75, 80, 55])
    props_service._recent_cache.clear()
    monkeypatch.setattr(props_service, "rows", lambda: rows)
    monkeypatch.setattr(props_service, "injury_history", lambda: {"status": {}, "out": {}, "posted": set()})
    yield TestClient(app)
    props_service._replays.cache_clear()
    props_service._recent_cache.clear()


def test_api_slate_defaults_to_the_current_week(client):
    body = client.get("/slate").json()
    assert body["week"] == 17 and len(body["games"]) == 2
    assert client.get("/slate", params={"season": 2020, "week": 16}).json()["games"][0]["played"] is True


def test_api_game_has_lines_and_a_props_board(client):
    body = client.get("/games/2020_17_BUF_KC").json()
    assert body["home"] == "BUF" and body["board"] is not None
    board = body["board"]
    assert set(board["markets"]) == set(props.MARKETS)
    entries = board["markets"]["receiving_yards"]
    assert entries and entries[0]["team"] == "BUF" and entries[0]["player"] == "Test Player"
    assert entries[0]["fair_line"] % 1 == 0.5
    assert set(entries[0]["factors"]) == {"matchup", "role", "injuries", "weather"}
    assert board["report_posted"] is False and board["unavailable"] == []


def test_api_played_game_has_no_board_and_unknown_game_is_404(client):
    played = client.get("/games/2020_16_A_B").json()
    assert played["played"] is True and played["board"] is None and played["home_score"] == 24
    assert client.get("/games/nope").status_code == 404


def test_players_ruled_out_are_left_off_the_board(client, monkeypatch):
    out = {"status": {(2020, 17, "p1"): "Out"}, "out": {}, "posted": {(2020, 17)}}
    monkeypatch.setattr(props_service, "injury_history", lambda: out)
    board = client.get("/games/2020_17_BUF_KC").json()["board"]
    assert board["markets"]["receiving_yards"] == []
    assert board["unavailable"] == [{"player": "Test Player", "team": "BUF", "position": "WR", "status": "Out"}]
    assert board["report_posted"] is True


def test_questionable_players_stay_on_the_board_with_their_status(client, monkeypatch):
    q = {"status": {(2020, 17, "p1"): "Questionable"}, "out": {}, "posted": {(2020, 17)}}
    monkeypatch.setattr(props_service, "injury_history", lambda: q)
    entry = client.get("/games/2020_17_BUF_KC").json()["board"]["markets"]["receiving_yards"][0]
    assert entry["status"] == "Questionable"


def test_key_injuries_are_listed_with_status_and_worst_first(client, monkeypatch):
    q = {"status": {(2020, 17, "p1"): "Questionable"}, "out": {}, "posted": {(2020, 17)}}
    monkeypatch.setattr(props_service, "injury_history", lambda: q)
    inj = client.get("/games/2020_17_BUF_KC").json()["board"]["injuries"]
    assert [(i["player"], i["team"], i["status"]) for i in inj] == [("Test Player", "BUF", "Questionable")]
    assert inj[0]["position"] == "WR" and inj[0]["average"] > 0


def test_no_injuries_are_listed_before_the_report_is_posted(client):
    assert client.get("/games/2020_17_BUF_KC").json()["board"]["injuries"] == []


def test_summary_has_a_model_total_with_probabilities_against_the_market_line(schedule):
    t = slate.game_summary(schedule[1])["total"]
    assert t["fair_line"] % 0.5 == 0
    assert t["p_over"] + t["p_under"] == pytest.approx(1.0)
    assert t["market_over_prob"] == pytest.approx(0.5, abs=0.05)


def test_forecast_weather_moves_the_total_and_reliability_scales_it(schedule, monkeypatch):
    tm = totals_model_with_wind()
    monkeypatch.setattr(model_service, "totals_model", lambda: tm)
    calm = slate.game_summary(schedule[1])["total"]["projection"]
    wx = {"roof": "outdoors", "temp": 50, "wind": 30, "precip": 0}
    full = slate.game_summary(schedule[1], wx, 1.0)["total"]
    half = slate.game_summary(schedule[1], wx, 0.5)["total"]
    assert full["weather"] < 0 and full["projection"] < calm
    assert half["weather"] == pytest.approx(full["weather"] / 2, abs=0.1)


def test_a_dome_game_gets_the_roof_effect_without_a_forecast(schedule, monkeypatch):
    tm = totals_model_with_wind()
    monkeypatch.setattr(model_service, "totals_model", lambda: tm)
    schedule[1]["roof"] = "dome"
    assert slate.game_summary(schedule[1])["total"]["weather"] == pytest.approx(tm.beta[3], abs=0.1)


def totals_model_with_wind():
    from app import totals

    tm = totals.TotalsModel()
    tm.beta = [-3.0, -0.3, -1.0, 1.8]
    return tm


def test_api_game_total_block(client):
    body = client.get("/games/2020_17_BUF_KC").json()
    assert body["total"]["projection"] > 0 and body["total"]["p_over"] is not None


def test_game_summary_includes_ranked_edges_for_an_upcoming_game(schedule):
    g = slate.game_summary(schedule[1])
    assert {e["market"] for e in g["edges"]} == {"Spread", "Moneyline", "Total"}
    assert [e["edge"] for e in g["edges"]] == sorted((e["edge"] for e in g["edges"]), reverse=True)
    assert slate.game_summary(schedule[0])["edges"] == []


def test_api_edges_ranks_the_weeks_games(client):
    body = client.get("/edges").json()
    assert body["week"] == 17 and body["edges"]
    assert {e["game_id"] for e in body["edges"]} <= {"2020_17_BUF_KC", "2020_17_X_Y"}
    assert [e["edge"] for e in body["edges"]] == sorted((e["edge"] for e in body["edges"]), reverse=True)
    assert client.get("/edges", params={"season": 2020, "week": 16}).json()["edges"] == []


def test_typed_in_numbers_replace_the_files_lines(schedule):
    g = slate.game_summary(schedule[1], book={"home_moneyline": 250, "away_moneyline": -300, "total": 50.5})
    assert g["market"]["home_moneyline"] == 250 and g["market"]["total"] == 50.5
    assert g["market"]["home_spread"] == -3.0  # left alone
    ml = next(e for e in g["edges"] if e["market"] == "Moneyline")
    assert ml["price"] in (250, -300)


def test_api_compare_recomputes_edges_from_a_books_prices(client):
    base = client.get("/games/2020_17_BUF_KC").json()
    body = client.get("/games/2020_17_BUF_KC/compare", params={"total": 60.5, "over_odds": -110, "under_odds": -110}).json()
    t = next(e for e in body["edges"] if e["market"] == "Total")
    assert t["pick"] == "Under" and t["line"] == "60.5"
    assert body["market"]["total"] == 60.5 and body["market"]["home_spread"] == base["market"]["home_spread"]
    nothing = client.get("/games/2020_17_BUF_KC/compare").json()
    assert {(e["market"], e["pick"]) for e in nothing["edges"]} == {(e["market"], e["pick"]) for e in base["edges"]}


def test_api_compare_rejects_impossible_odds_and_unknown_games(client):
    assert client.get("/games/2020_17_BUF_KC/compare", params={"home_moneyline": 50}).status_code == 422
    assert client.get("/games/nope/compare").status_code == 404
