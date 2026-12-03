import csv

from app import lines, slate

FIELDS = ["fetched_at", "event_id", "commence_time", "home_team", "away_team", "bookmaker", "market", "outcome", "player", "point", "price"]


def write(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def book(name, home_pt, home_price, away_price, total, fetched="2026-12-02T18:00:00", ml=(105, -125)):
    base = {"fetched_at": fetched, "event_id": "e", "commence_time": "2026-12-04T01:15:00Z",
            "home_team": "Los Angeles Rams", "away_team": "Kansas City Chiefs", "bookmaker": name, "player": ""}
    return [
        {**base, "market": "spreads", "outcome": "Los Angeles Rams", "point": home_pt, "price": home_price},
        {**base, "market": "spreads", "outcome": "Kansas City Chiefs", "point": -home_pt, "price": away_price},
        {**base, "market": "totals", "outcome": "Over", "point": total, "price": -110},
        {**base, "market": "totals", "outcome": "Under", "point": total, "price": -110},
        {**base, "market": "h2h", "outcome": "Los Angeles Rams", "point": "", "price": ml[0]},
        {**base, "market": "h2h", "outcome": "Kansas City Chiefs", "point": "", "price": ml[1]},
    ]


GAME = {"home_team": "LA", "away_team": "KC", "gameday": "2026-12-03", "home_score": ""}


def test_the_median_across_books_is_used(tmp_path):
    rows = book("A", 1.5, -110, -110, 43.0) + book("B", 1.5, -108, -112, 43.0) + book("C", 2.5, -105, -115, 44.5)
    write(tmp_path / "lines_2026-12-02_1800.csv", rows)
    m = lines.market_for(GAME, tmp_path)
    assert m["home_spread"] == 1.5 and m["total"] == 43.0 and m["books"] == 3
    assert m["home_spread_odds"] in (-110, -109, -108) and m["home_moneyline"] == 105 and m["away_moneyline"] == -125


def test_a_newer_file_replaces_an_older_one(tmp_path):
    write(tmp_path / "lines_2026-12-02_1800.csv", book("A", 1.5, -110, -110, 43.0))
    write(tmp_path / "lines_2026-12-04_1200.csv", book("A", 3.0, -110, -110, 41.5, fetched="2026-12-04T12:00:00"))
    lines._cache.clear()
    m = lines.market_for(GAME, tmp_path)
    assert m["home_spread"] == 3.0 and m["total"] == 41.5 and m["fetched_at"].startswith("2026-12-04")


def test_games_already_played_or_not_in_the_file_get_nothing(tmp_path):
    write(tmp_path / "lines_2026-12-02_1800.csv", book("A", 1.5, -110, -110, 43.0))
    assert lines.market_for({**GAME, "home_score": "24"}, tmp_path) is None
    assert lines.market_for({**GAME, "home_team": "NO"}, tmp_path) is None
    assert lines.market_for({**GAME, "gameday": "2026-12-20"}, tmp_path) is None
    assert lines.market_for(GAME, tmp_path / "nothing") is None


def test_saved_lines_replace_the_nflverse_numbers_in_the_slate(tmp_path, monkeypatch):
    write(tmp_path / "lines_2026-12-02_1800.csv", book("A", 1.5, -110, -110, 43.0))
    monkeypatch.setattr(lines, "LINES_DIR", tmp_path)
    lines._cache.clear()
    raw = {"game_id": "g", "season": "2026", "week": "13", "game_type": "REG", "gameday": "2026-12-03", "gametime": "20:15",
           "away_team": "KC", "home_team": "LA", "home_score": "", "away_score": "", "location": "Home", "roof": "dome",
           "stadium": "x", "spread_line": "-3", "total_line": "47.5", "home_moneyline": "-150", "away_moneyline": "130",
           "home_spread_odds": "-110", "away_spread_odds": "-110", "over_odds": "-110", "under_odds": "-110"}
    m = slate.game_summary(raw)["market"]
    assert m["home_spread"] == 1.5 and m["total"] == 43.0 and "sportsbooks" in m["source"]
    monkeypatch.setattr(lines, "LINES_DIR", tmp_path / "none")
    lines._cache.clear()
    assert slate.game_summary(raw)["market"]["source"] == "nflverse"


def test_the_app_reads_the_folder_the_fetch_script_writes():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import fetch_lines

    assert lines.LINES_DIR == fetch_lines.LINES_DIR


def props_rows(book, player, line, over, under, market="player_rush_yds"):
    base = {"fetched_at": "2026-12-04T12:00:00", "event_id": "e", "commence_time": "2026-12-04T01:15:00Z",
            "home_team": "Los Angeles Rams", "away_team": "Kansas City Chiefs", "bookmaker": book, "market": market,
            "player": player, "point": line}
    return [{**base, "outcome": "Over", "price": over}, {**base, "outcome": "Under", "price": under}]


def test_names_match_without_suffixes_or_punctuation():
    assert lines.norm_name("Kenneth Walker III") == lines.norm_name("Kenneth Walker") == "kenneth walker"
    assert lines.norm_name("Amon-Ra St. Brown") == "amon ra st brown"


def test_prop_consensus_is_the_median_line_with_median_prices_at_it(tmp_path):
    rows = (props_rows("A", "Kenneth Walker III", 67.5, -110, -110) + props_rows("B", "Kenneth Walker III", 67.5, -115, -105)
            + props_rows("C", "Kenneth Walker III", 69.5, -120, 100))
    write(tmp_path / "props_2026-12-04_1200.csv", rows)
    got = lines.props_for(GAME, tmp_path)[("kenneth walker", "rushing_yards")]
    assert got["line"] == 67.5 and got["books"] == 3
    assert abs(got["over_odds"] + 112.5) <= 1 and abs(got["under_odds"] + 107.5) <= 1


def test_a_props_only_file_does_not_replace_the_game_lines(tmp_path):
    write(tmp_path / "lines_2026-12-02_1800.csv", book("A", 1.5, -110, -110, 43.0))
    write(tmp_path / "props_2026-12-04_1200.csv", props_rows("A", "Some Player", 50.5, -110, -110))
    lines._cache.clear()
    assert lines.market_for(GAME, tmp_path)["home_spread"] == 1.5
    assert ("some player", "rushing_yards") in lines.props_for(GAME, tmp_path)


def test_prop_lines_are_attached_to_the_board(tmp_path, monkeypatch):
    from app import props_service

    write(tmp_path / "props_2026-12-04_1200.csv", props_rows("A", "Test Player", 55.5, -110, -110, "player_reception_yds"))
    monkeypatch.setattr(lines, "LINES_DIR", tmp_path)
    lines._cache.clear()
    got = lines.props_for(GAME)
    assert got[("test player", "receiving_yards")]["line"] == 55.5


def test_best_line_is_the_lowest_for_the_over_and_the_highest_for_the_under(tmp_path):
    rows = (props_rows("A", "Some Player", 67.5, -110, -110) + props_rows("B", "Some Player", 66.5, -105, -115)
            + props_rows("C", "Some Player", 69.5, -125, 105) + props_rows("D", "Some Player", 66.5, -112, -108))
    write(tmp_path / "props_2026-12-04_1200.csv", rows)
    got = lines.props_for(GAME, tmp_path)[("some player", "rushing_yards")]
    assert got["best_over"] == {"book": "B", "line": 66.5, "odds": -105}  # same line at B and D, B pays more
    assert got["best_under"] == {"book": "C", "line": 69.5, "odds": 105}
    assert [a["book"] for a in got["all"]][:2] == ["B", "D"] and got["name"] == "Some Player"


def td_rows(player, prices, commence="2026-12-04T01:15:00Z"):
    base = {"fetched_at": "2026-12-02T18:00:00", "event_id": "e", "commence_time": commence,
            "home_team": "Los Angeles Rams", "away_team": "Kansas City Chiefs", "market": "player_anytime_td",
            "outcome": "Yes", "player": player, "point": ""}
    return [{**base, "bookmaker": b, "price": p} for b, p in prices.items()]


def test_anytime_td_prices_are_read_with_the_best_and_the_median(tmp_path):
    write(tmp_path / "props_2026-12-02_1800.csv", td_rows("Puka Nacua", {"A": 110, "B": 120, "C": 100}))
    got = lines.td_for(GAME, tmp_path)["puka nacua"]
    assert got["odds"] == 110 and got["books"] == 3
    assert got["best"] == {"book": "B", "odds": 120} and [x["book"] for x in got["all"]] == ["B", "A", "C"]


def test_anytime_td_rows_do_not_leak_into_over_under_props(tmp_path):
    write(tmp_path / "props_2026-12-02_1800.csv", td_rows("Puka Nacua", {"A": 110}))
    assert lines.props_for(GAME, tmp_path) == {}


def test_implied_probability_includes_the_margin():
    assert round(lines.implied_probability(100), 3) == 0.5
    assert round(lines.implied_probability(-120), 3) == 0.545
    assert round(lines.implied_probability(300), 3) == 0.25
