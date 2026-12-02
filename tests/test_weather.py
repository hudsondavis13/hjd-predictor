from datetime import datetime, timedelta, timezone

import pytest

from app import props, props_service, weather


# ---------------------------------------------------------------- weather inputs


def test_calm_or_indoor_games_have_no_weather_effect():
    assert weather.wx_features({"roof": "outdoors", "temp": 60.0, "wind": 5.0}) == (0.0, 0.0, 0.0)
    assert weather.wx_features({"roof": "dome", "temp": 10.0, "wind": 30.0}) == (0.0, 0.0, 0.0)
    assert weather.wx_features({"roof": "closed", "temp": 10.0, "wind": 30.0}) == (0.0, 0.0, 0.0)
    assert weather.wx_features(None) == (0.0, 0.0, 0.0)


def test_wind_and_cold_scale_and_clip():
    assert weather.wx_features({"roof": "outdoors", "temp": 20.0, "wind": 20.0}) == pytest.approx((1.0, 2.0, 0.0))
    assert weather.wx_features({"roof": "open", "temp": 40.0, "wind": 10.0}) == (0.0, 0.0, 0.0)
    assert weather.wx_features({"roof": "outdoors", "temp": -6.0, "wind": 71.0}) == (2.5, 3.0, 0.0)


def test_missing_conditions_count_as_zero_not_as_calm_or_cold():
    assert weather.wx_features({"roof": "outdoors", "temp": None, "wind": 20.0}) == (1.0, 0.0, 0.0)
    assert weather.wx_features({"roof": "outdoors", "temp": 20.0, "wind": None}) == (0.0, 2.0, 0.0)


def test_history_loads_roof_temp_and_wind(tmp_path):
    f = tmp_path / "games.csv"
    f.write_text("game_id,roof,temp,wind\n2024_01_A_B,outdoors,41,12\n2024_01_C_D,dome,NA,NA\n")
    h = weather.load_history(f)
    assert h["2024_01_A_B"] == {"roof": "outdoors", "temp": 41.0, "wind": 12.0, "precip": None}
    assert h["2024_01_C_D"] == {"roof": "dome", "temp": None, "wind": None, "precip": None}


# ---------------------------------------------------------------- forecast


def test_kickoff_is_converted_from_eastern_time_with_daylight_saving():
    assert weather.kickoff_utc("2026-12-06", "13:00") == datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc)
    assert weather.kickoff_utc("2026-09-13", "13:00") == datetime(2026, 9, 13, 17, 0, tzinfo=timezone.utc)


def fake_response(day: datetime) -> dict:
    """The shape Open-Meteo returns: parallel hourly arrays in UTC."""
    times = [(day + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(48)]
    return {
        "hourly": {
            "time": times,
            "temperature_2m": [30.0 + h for h in range(48)],
            "wind_speed_10m": [10.0 + h for h in range(48)],
            "wind_gusts_10m": [20.0 + h for h in range(48)],
            "precipitation_probability": [h for h in range(48)],
        }
    }


def test_forecast_averages_the_hours_of_the_game():
    midnight = datetime(2026, 12, 6, 0, 0, tzinfo=timezone.utc)
    kickoff = midnight + timedelta(hours=18)
    out = weather.parse_forecast(fake_response(midnight), kickoff)
    assert out["temp"] == pytest.approx(30 + 19)  # hours 18, 19, 20 average to hour 19
    assert out["wind"] == pytest.approx(10 + 19)
    assert out["gust"] == 20 + 20  # peak of the three hours
    assert out["precip_chance"] == 20


def test_forecast_outside_the_data_returns_none():
    midnight = datetime(2026, 12, 6, 0, 0, tzinfo=timezone.utc)
    assert weather.parse_forecast(fake_response(midnight), midnight + timedelta(days=10)) is None


def soon() -> datetime:
    return (datetime.now(timezone.utc) + timedelta(days=2)).replace(hour=18, minute=0, second=0, microsecond=0)


def test_forecast_is_cached_and_failures_are_remembered_briefly():
    kickoff = soon()
    calls = []

    def get(url):
        calls.append(url)
        return fake_response(kickoff.replace(hour=0))

    first = weather.fetch_forecast(40.0, -75.0, kickoff, get=get)
    again = weather.fetch_forecast(40.0, -75.0, kickoff, get=get)
    assert first == again and len(calls) == 1
    assert "temperature_unit=fahrenheit" in calls[0] and "wind_speed_unit=mph" in calls[0]

    def broken(url):
        raise OSError("offline")

    assert weather.fetch_forecast(41.0, -75.0, kickoff, get=broken) is None
    assert weather.fetch_forecast(41.0, -75.0, kickoff, get=get) is None  # failure cached for a few minutes
    assert len(calls) == 1


def test_forecast_beyond_sixteen_days_makes_no_request():
    def get(url):
        raise AssertionError("should not call the API")

    far = datetime.now(timezone.utc) + timedelta(days=30)
    assert weather.fetch_forecast(40.0, -75.0, far, get=get) is None


def game(**kw):
    day = soon().astimezone(weather.ZoneInfo("America/New_York"))
    base = {"home_team": "BUF", "gameday": day.strftime("%Y-%m-%d"), "gametime": "13:00", "roof": "outdoors", "location": "Home"}
    return {**base, **kw}


def test_domes_and_neutral_sites_skip_the_forecast_call():
    def get(url):
        raise AssertionError("should not call the API")

    indoors = weather.forecast_for_game(game(home_team="DET", roof="dome"), get=get)
    assert indoors["indoors"] and indoors["available"]
    assumed = weather.forecast_for_game(game(home_team="ATL", roof=""), get=get)  # roof missing from the schedule
    assert assumed["indoors"] and assumed["stadium_roof_assumed"]
    neutral = weather.forecast_for_game(game(location="Neutral"), get=get)
    assert neutral["available"] is False


def test_outdoor_game_returns_the_forecast():
    kickoff = weather.kickoff_utc(game()["gameday"], "13:00")
    out = weather.forecast_for_game(game(), get=lambda url: fake_response(kickoff.replace(hour=0)))
    assert out["available"] and not out["indoors"] and out["wind"] is not None


def test_unavailable_forecast_is_reported_not_raised():
    def broken(url):
        raise OSError("offline")

    out = weather.forecast_for_game(game(home_team="GB"), get=broken)
    assert out["available"] is False and out["temp"] is None


# ---------------------------------------------------------------- the model's use of weather


def windy_rows(market_stat: str, windy_value: float, calm_value: float, weeks=70, players=12):
    """Every week, half the games are windy and players do much worse (or better) in them."""
    rows, wx = [], {}
    for w in range(weeks):
        season, week = 2010 + w // 17, w % 17 + 1
        windy = w % 2 == 0
        gid = f"{season}_{week:02d}_X"
        wx[gid] = {"roof": "outdoors", "temp": 50.0, "wind": 25.0 if windy else 3.0}
        for p in range(players):
            rows.append(
                {
                    "player_id": f"p{p}", "player_display_name": f"Player {p}", "position": "WR",
                    "season": season, "week": week, "season_type": "REG", "team": "BUF", "opponent_team": "KC",
                    "game_id": gid, "attempts": 0.0, "carries": 5.0, "targets": 6.0, "passing_yards": 0.0,
                    "rushing_yards": 0.0, "receiving_yards": 0.0, "receptions": 4.0, "rushing_epa": 0.0,
                    "passing_epa": 0.0, "sacks_suffered": 0.0, **{market_stat: windy_value if windy else calm_value},
                }
            )
    return rows, wx


def test_model_learns_that_wind_lowers_receiving_yards():
    rows, wx = windy_rows("receiving_yards", windy_value=35.0, calm_value=70.0)
    records = props.walk_forward_market(rows, "receiving_yards", eval_from=2012, weather=wx)
    windy = [r for r in records if r["adverse_weather"]]
    assert windy and len(windy) > 50
    late = windy[len(windy) // 2 :]
    # in windy games the weather-aware projection sits below the one without weather
    assert sum(r["projection"] for r in late) < sum(r["projection_team"] for r in late)


def test_without_weather_data_the_model_is_unchanged():
    rows, _ = windy_rows("receiving_yards", windy_value=35.0, calm_value=70.0)
    for r in props.walk_forward_market(rows, "receiving_yards", eval_from=2012):
        assert r["projection"] == r["projection_team"]


def test_rushing_ignores_weather_because_it_did_not_help():
    assert props.MARKETS["rushing_yards"].weather is False
    rows, wx = windy_rows("rushing_yards", windy_value=20.0, calm_value=80.0)
    for r in rows:
        r["position"] = "RB"
    records = props.walk_forward_market(rows, "rushing_yards", eval_from=2012, weather=wx)
    assert records and all(r["projection"] == r["projection_team"] for r in records)


def test_domes_get_no_weather_adjustment_even_if_wind_was_recorded():
    rows, wx = windy_rows("receiving_yards", windy_value=35.0, calm_value=70.0)
    for g in wx.values():
        g["roof"] = "dome"
    records = props.walk_forward_market(rows, "receiving_yards", eval_from=2012, weather=wx)
    assert records and all(r["projection"] == r["projection_team"] for r in records)


def test_summary_reports_weather_impact():
    rows, wx = windy_rows("receiving_yards", windy_value=35.0, calm_value=70.0)
    summary = props.summarize_market(props.walk_forward_market(rows, "receiving_yards", eval_from=2012, weather=wx))
    impact = summary["weather_impact"]
    assert impact["adverse_n"] > 0 and 0 < impact["adverse_share"] < 1
    assert impact["adverse_mae_with"] is not None
    assert "model_no_weather" in summary["errors"]


def test_service_weather_block_covers_each_case():
    out = {"weather_used": True, "weather_factor": 0.97, "weather_reliability": 1.0, "lead_days": 2}
    block = props_service._weather_block({"available": True, "indoors": False, "roof": "outdoors", "temp": 35.0, "wind": 18.0}, out, None)
    assert block["status"] == "forecast" and block["factor"] == 0.97 and block["temp"] == 35.0
    assert props_service._weather_block({"indoors": True, "roof": "dome"}, out, None)["status"] == "indoors"
    assert props_service._weather_block(None, out, "KC")["status"] == "hypothetical"
    assert props_service._weather_block({"available": False, "reason": "x"}, out, None)["status"] == "unavailable"
    off = props_service._weather_block({"available": True, "temp": 35.0, "wind": 18.0}, {"weather_used": False, "weather_factor": 0.9, "weather_reliability": 1.0, "lead_days": 2}, None)
    assert off["used"] is False and off["factor"] == 1.0


def test_projection_weather_factor_is_exactly_one_indoors_and_in_calm_weather():
    rows, wx = windy_rows("receiving_yards", windy_value=35.0, calm_value=70.0)
    state = props.train_state(rows, "receiving_yards", wx)
    row = rows[-1]
    calm = props.project_player(state, row, "KC", wx={"roof": "outdoors", "temp": 60.0, "wind": 4.0})
    dome = props.project_player(state, row, "KC", wx={"roof": "dome", "temp": 10.0, "wind": 40.0})
    windy = props.project_player(state, row, "KC", wx={"roof": "outdoors", "temp": 50.0, "wind": 25.0})
    assert calm["weather_factor"] == 1.0 and dome["weather_factor"] == 1.0
    assert windy["weather_factor"] < 1.0
    assert windy["projection"] == pytest.approx(windy["projection_without_weather"] * windy["weather_factor"])


def test_severity_is_graded_so_light_and_heavy_rain_and_wind_differ():
    def f(**kw):
        return weather.wx_features({"roof": "outdoors", "temp": 60.0, "wind": 5.0, **kw})

    assert f(precip=0.0)[2] == 0.0
    assert 0 < f(precip=0.5)[2] < f(precip=5.0)[2] < f(precip=12.0)[2] <= weather.RAIN_CLIP
    assert f(precip=100.0)[2] == weather.RAIN_CLIP
    assert f(wind=12.0)[0] < f(wind=20.0)[0] < f(wind=30.0)[0]


def test_rain_is_zero_indoors_and_when_unknown():
    assert weather.wx_features({"roof": "dome", "precip": 9.0})[2] == 0.0
    assert weather.wx_features({"roof": "outdoors", "precip": None, "wind": 20.0})[2] == 0.0


def test_history_merges_precip_file(tmp_path):
    g = tmp_path / "games.csv"
    g.write_text("game_id,roof,temp,wind\nA,outdoors,50,5\nB,outdoors,50,5\n")
    (tmp_path / "precip_history.csv").write_text("game_id,precip_mm\nA,3.2\nZ,1.0\n")
    h = weather.load_history(g)
    assert h["A"]["precip"] == 3.2 and h["B"]["precip"] is None
    assert weather.precip_loaded(h)


def test_archive_parsing_sums_game_hours_and_rejects_gaps():
    from datetime import datetime, timezone

    times = [f"2024-09-08T{h:02d}:00" for h in range(12, 20)]
    data = {"hourly": {"time": times, "precipitation": [0, 0, 1.0, 2.0, 0.5, 0, 0, 0], "snowfall": [0] * 8}}
    ko = datetime(2024, 9, 8, 14, 25, tzinfo=timezone.utc)
    assert weather.game_precip(data, ko)["precip"] == 3.5
    assert weather.game_precip(data, datetime(2024, 9, 8, 19, 0, tzinfo=timezone.utc)) is None


def test_stadium_location_follows_team_moves():
    assert weather.stadium_location("OAK", 2018) == weather.stadium_location("LV", 2018)
    assert weather.stadium_location("LV", 2018) != weather.stadium_location("LV", 2021)
    assert weather.stadium_location("XXX", 2020) is None


def test_summary_reports_severity_bands_and_rain_is_learned():
    import random

    from app import props

    rng = random.Random(3)
    rows, wx = [], {}
    for season in range(2008, 2014):
        for week in range(1, 18):
            gid = f"{season}_{week}_A_B"
            rain = rng.choice([0.0, 0.0, 1.0, 4.0, 12.0])
            wx[gid] = {"roof": "outdoors", "temp": 60.0, "wind": 6.0, "precip": rain}
            for i in range(12):
                base = 70 + 3 * i
                rows.append({
                    "player_id": f"p{i}", "player_display_name": f"P{i}", "position": "WR", "team": "A",
                    "opponent_team": "B", "season": season, "week": week, "season_type": "REG", "game_id": gid,
                    "receiving_yards": base * (1 - 0.04 * min(rain / 5.0, 3.0)), "targets": 8, "receptions": 5,
                    "passing_yards": 0, "attempts": 0, "carries": 0, "rushing_yards": 0,
                    "rushing_epa": 0.0, "passing_epa": 0.0, "sacks_suffered": 0,
                })
    state, recs = props.replay(rows, "receiving_yards", eval_from=2010, weather=wx)
    summary = props.summarize_market(recs)
    labels = [b["label"] for b in summary["weather_impact"]["rain_bands"]]
    assert labels[0] == "Dry" and len(labels) == 4
    b = state.efficiency_betas(props.N_FEATURES)
    assert b[4] < 0  # more rain, fewer yards


def test_project_with_weather_switched_off_ignores_the_forecast(monkeypatch):
    seen = {}

    def fake_project_player(state, row, defense, line, wx=None, **kw):
        seen["wx"] = wx
        return {"weather_used": True, "weather_factor": 1.0, "weather_reliability": 1.0, "lead_days": 3}

    monkeypatch.setattr(props_service.props, "find_player", lambda rows, player, market: {"team": "BUF", "player_id": "p", "season": 2026, "week": 12})
    monkeypatch.setattr(props_service, "rows", lambda: [{"season": 2026, "week": 12}])
    monkeypatch.setattr(props_service, "state", lambda market: None)
    monkeypatch.setattr(props_service, "next_game", lambda team: {
        "season": 2026, "week": 13, "opponent": "MIA", "home": True, "gameday": "2026-12-06", "gametime": "13:00",
        "home_team": "BUF", "roof": "outdoors", "location": "Home"})
    monkeypatch.setattr(props_service, "recent_games", lambda *a, **k: [])
    monkeypatch.setattr(props_service, "injury_history", lambda: {"status": {}, "out": {}, "posted": set()})
    monkeypatch.setattr(props_service.props, "project_player", fake_project_player)
    monkeypatch.setattr(props_service.weather, "forecast_for_game",
                        lambda game: {"available": True, "indoors": False, "roof": "outdoors", "temp": 30.0, "wind": 25.0})
    on = props_service.project("x", "passing_yards")
    assert seen["wx"]["wind"] == 25.0 and on["weather"]["enabled"] is True
    off = props_service.project("x", "passing_yards", use_weather=False)
    assert seen["wx"] is None and off["weather"]["enabled"] is False and off["weather"]["status"] == "forecast"
