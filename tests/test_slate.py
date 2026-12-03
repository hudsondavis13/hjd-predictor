import pytest
from fastapi.testclient import TestClient

from app import model_service, props, props_service, slate
from app.engine import Engine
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
    eng = Engine()
    monkeypatch.setattr(model_service, "engine", lambda: eng)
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
    assert board["unavailable"] == [{"player": "Test Player", "team": "BUF", "position": "WR", "status": "Out", "detail": None}]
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
    monkeypatch.setattr(model_service, "engine", lambda: Engine(totals=tm))
    calm = slate.game_summary(schedule[1])["total"]["projection"]
    wx = {"roof": "outdoors", "temp": 50, "wind": 30, "precip": 0}
    full = slate.game_summary(schedule[1], wx, 1.0)["total"]
    half = slate.game_summary(schedule[1], wx, 0.5)["total"]
    assert full["weather"] < 0 and full["projection"] < calm
    assert half["weather"] == pytest.approx(full["weather"] / 2, abs=0.1)


def test_a_dome_game_gets_the_roof_effect_without_a_forecast(schedule, monkeypatch):
    tm = totals_model_with_wind()
    monkeypatch.setattr(model_service, "engine", lambda: Engine(totals=tm))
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


def test_a_regular_who_vanished_from_recent_games_is_presumed_out(monkeypatch):
    # injured reserve drops players off the weekly report, so a long absence has to be inferred
    def row(pid, wk):
        return {"player_id": pid, "player_display_name": pid.upper(), "position": "WR", "season": 2020, "week": wk}

    by_team = {"BUF": {"p1": [row("p1", 11), row("p1", 12)], "p2": [row(p, wk) for p, wk in [("p2", w) for w in range(11, 17)]]}}
    monkeypatch.setattr(props_service, "_recent_by_team", lambda: (by_team, {}))
    inj = {"status": {}, "out": {}, "posted": set()}
    gone = props_service.presumed_out("BUF", 2020, 17, inj)
    assert [g["player_id"] for g in gone] == ["p1"] and gone[0]["missed"] == 4
    inj["posted"].add((2020, 17))
    inj["status"][(2020, 17, "p1")] = "Questionable"  # practising: back on the board
    assert props_service.presumed_out("BUF", 2020, 17, inj) == []


def test_a_player_on_the_active_roster_with_no_designation_is_assumed_to_play(monkeypatch):
    def row(pid, wk):
        return {"player_id": pid, "player_display_name": pid.upper(), "position": "RB", "season": 2020, "week": wk}

    by_team = {"BUF": {"p1": [row("p1", 11)], "p2": [row("p2", w) for w in range(11, 17)]}}
    monkeypatch.setattr(props_service, "_recent_by_team", lambda: (by_team, {}))
    inj = {"status": {}, "out": {}, "posted": set(), "active": {(2020, 17, "p1")}}
    assert props_service.presumed_out("BUF", 2020, 17, inj) == []
    back = props_service.returning("BUF", 2020, 17, inj)
    assert [b["player_id"] for b in back] == ["p1"] and back[0]["missed"] == 5
    inj["active"] = set()  # not on the roster file for the week: back to presumed out
    assert [g["player_id"] for g in props_service.presumed_out("BUF", 2020, 17, inj)] == ["p1"]


def test_player_tail_returns_a_players_latest_rows_in_order(monkeypatch):
    data = [{"player_id": "q1", "week": w} for w in range(1, 7)] + [{"player_id": "q2", "week": 1}]
    monkeypatch.setattr(props_service, "rows", lambda: data)
    props_service._tail_cache.clear()
    assert [r["week"] for r in props_service._player_tail("q1", 3)] == [4, 5, 6]
    assert props_service._player_tail("nobody") == []


def test_the_scheduled_starter_replaces_the_recent_leader_on_the_passing_board(client, schedule):
    game = dict(schedule[1], home_qb_id="", away_qb_id="")
    plain = client.get("/games/2020_17_BUF_KC").json()["board"]["markets"]["passing_yards"]
    assert all(e["player"] != "Ghost" for e in plain)
    from app.props_service import game_board
    board = game_board(dict(game, home_qb_id="nobody-with-history"))
    assert board["markets"]["passing_yards"] == [] or all(e["team"] != "KC" for e in board["markets"]["passing_yards"])


def test_players_a_sportsbook_lists_get_a_projection_even_outside_the_top_few(client, monkeypatch):
    from app import lines

    # Test Player is the board's only receiver; ask for a line on someone else with the same history
    saved = {("test player", "receiving_yards"): {"name": "Test Player", "line": 40.5, "over_odds": -110, "under_odds": -110, "books": 3},
             ("ghost nobody", "receiving_yards"): {"name": "Ghost Nobody", "line": 22.5, "over_odds": -110, "under_odds": -110, "books": 3}}
    monkeypatch.setattr(lines, "props_for", lambda game, directory=None: saved)
    board = client.get("/games/2020_17_BUF_KC").json()["board"]
    assert any(e["player"] == "Test Player" and e["book"]["line"] == 40.5 for e in board["markets"]["receiving_yards"])
    assert board["no_projection"] == [{"player": "Ghost Nobody", "market": "receiving_yards", "line": 22.5,
                                       "reason": "not found in the stats data (a rookie or a new signing)"}]


def test_board_has_touchdown_chances_for_every_game(client):
    td = client.get("/games/2020_17_BUF_KC").json()["board"]["touchdowns"]
    assert td["players"] and td["has_prices"] is False
    p = td["players"][0]
    assert 0 < p["probability"] < 1 and p["book"] is None and p["team"] == "BUF"
    assert p["fair_odds"] > 0 or p["fair_odds"] < 0


def test_touchdown_board_shows_the_book_price_and_edge(client, monkeypatch):
    saved = {"test player": {"name": "Test Player", "odds": 150, "books": 2, "best": {"book": "B", "odds": 160},
                             "all": [{"book": "B", "odds": 160}, {"book": "A", "odds": 140}]},
             "nobody here": {"name": "Nobody Here", "odds": 400, "books": 1, "best": {"book": "A", "odds": 400}, "all": []}}
    monkeypatch.setattr(props_service.lines_mod, "td_for", lambda game: saved)
    td = client.get("/games/2020_17_BUF_KC").json()["board"]["touchdowns"]
    p = td["players"][0]
    assert p["book"]["best"]["odds"] == 160 and abs(p["book"]["implied"] - 100 / 260) < 1e-9
    assert abs(p["book"]["edge"] - (p["probability"] - 100 / 260)) < 1e-9
    assert td["no_projection"] == [{"player": "Nobody Here", "reason": "not found in the stats data (a rookie or a new signing)"}]


def test_players_ruled_out_are_left_off_the_touchdown_board(client, monkeypatch):
    out = {"status": {(2020, 17, "p1"): "Out"}, "out": {}, "posted": {(2020, 17)}}
    monkeypatch.setattr(props_service, "injury_history", lambda: out)
    assert client.get("/games/2020_17_BUF_KC").json()["board"]["touchdowns"]["players"] == []
