import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import fetch_lines  # noqa: E402


def test_flatten_makes_one_row_per_book_market_and_outcome():
    event = {"id": "e1", "commence_time": "t", "home_team": "A", "away_team": "B", "bookmakers": [
        {"key": "dk", "title": "DraftKings", "markets": [
            {"key": "spreads", "outcomes": [{"name": "A", "price": -110, "point": -3.5}, {"name": "B", "price": -110, "point": 3.5}]},
            {"key": "player_pass_yds", "outcomes": [{"name": "Over", "description": "Q One", "price": -115, "point": 250.5}]},
        ]}]}
    rows = fetch_lines.flatten(event, "now")
    assert len(rows) == 3
    assert rows[0]["bookmaker"] == "DraftKings" and rows[0]["point"] == -3.5 and rows[0]["player"] == ""
    assert rows[2]["player"] == "Q One" and rows[2]["market"] == "player_pass_yds"


def test_no_key_stops_with_a_clear_message(monkeypatch, tmp_path):
    monkeypatch.delenv("ODDS_API_KEY", raising=False)
    monkeypatch.setattr(fetch_lines, "KEY_FILE", tmp_path / "missing.txt")
    try:
        fetch_lines.api_key()
    except SystemExit as e:
        assert "API key" in str(e)
    else:
        raise AssertionError("expected an exit")


def test_a_second_run_within_hours_is_refused_so_no_credits_are_spent(monkeypatch, tmp_path):
    monkeypatch.setattr(fetch_lines, "LINES_DIR", tmp_path)
    assert fetch_lines.recent_file() is None
    (tmp_path / "lines_2026-12-04_1200.csv").write_text("x")
    assert fetch_lines.recent_file().name == "lines_2026-12-04_1200.csv"


def test_prop_cost_is_one_credit_per_market_per_game():
    assert fetch_lines.prop_cost(16) == 80  # five markets: four over/unders and anytime touchdown


def test_only_games_starting_soon_get_props():
    from datetime import datetime, timezone

    now = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
    assert fetch_lines.starts_within({"commence_time": "2026-12-04T01:15:00Z"}, 5, now)
    assert not fetch_lines.starts_within({"commence_time": "2026-12-13T18:00:00Z"}, 5, now)
    assert not fetch_lines.starts_within({"commence_time": "2026-12-01T18:00:00Z"}, 5, now)  # already started
