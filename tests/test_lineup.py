import pytest

from app import engine, lineup, slate
from app.engine import Engine
from app.lineup import LineupModel, index_rows


def qb_row(pid, team, game_id, attempts, epa, name=None):
    return {
        "player_id": pid, "position": "QB", "team": team, "game_id": game_id, "attempts": attempts,
        "sacks_suffered": 2, "carries": 3, "passing_epa": epa, "rushing_epa": 0.0, "rushing_yards": 5,
        "receiving_yards": 0, "player_display_name": name or pid,
    }


def skill_row(pid, team, game_id, yards, pos="WR"):
    return {
        "player_id": pid, "position": pos, "team": team, "game_id": game_id, "attempts": 0, "sacks_suffered": 0,
        "carries": 0, "passing_epa": 0.0, "rushing_epa": 0.0, "rushing_yards": 0, "receiving_yards": yards,
        "player_display_name": pid,
    }


def game(i, season, home, away, hs, as_, home_qb=None, away_qb=None, week=None):
    return {
        "game_id": f"g{i}", "season": season, "week": week or i + 1, "gameday": f"{season}-09-{(i % 28) + 1:02d}",
        "home_team": home, "away_team": away, "home_score": hs, "away_score": as_, "neutral": False,
        "home_qb": home_qb, "away_qb": away_qb, "total_line": None,
    }


def season_of_games(n=40, a_epa=12.0, b_epa=-8.0):
    """A is quarterbacked by a star (qa), B by a poor starter (qb), C by a backup (qc)."""
    games, rows = [], []
    for i in range(n):
        gid = f"g{i}"
        games.append(game(i, 2020, "A", "B", 27, 17, "qa", "qb"))
        rows += [qb_row("qa", "A", gid, 30, a_epa, "Ace Arm"), qb_row("qb", "B", gid, 30, b_epa, "Bo Backup")]
    return games, rows


def test_new_quarterbacks_start_at_replacement_and_good_ones_rise():
    games, rows = season_of_games()
    m = LineupModel(index=index_rows(rows))
    assert m.value("nobody") == pytest.approx(m.replacement)
    for g in games:
        m.observe(g)
    assert m.value("qa") > 0.05 > -0.05 > m.value("qb")
    assert m.value("qa") > m.value("nobody") > m.value("qb") - 0.2


def test_quarterback_points_are_absolute_by_default_and_relative_to_the_team_when_asked():
    games, rows = season_of_games()
    absolute, relative = LineupModel(index=index_rows(rows)), LineupModel(index=index_rows(rows), absolute=False)
    for g in games:
        absolute.observe(g)
        relative.observe(g)
    assert absolute.qb_points("A", "qa") > 1.0  # a star is worth points no matter who played before him
    assert abs(relative.qb_points("A", "qa")) < abs(absolute.qb_points("A", "qa"))
    # a backup in for the star is a big negative against the star either way
    assert absolute.qb_points("A", "nobody") < absolute.qb_points("A", "qa") - 2.0


def test_missing_production_counts_only_skill_players_with_history_and_is_capped():
    games, rows = [], []
    for i in range(6):
        games.append(game(i, 2020, "A", "B", 20, 17, "qa", "qb"))
        rows += [qb_row("qa", "A", f"g{i}", 30, 0.0), skill_row("wr1", "A", f"g{i}", 90), skill_row("rb1", "A", f"g{i}", 60, "RB"),
                 skill_row("rookie", "A", f"g{i}", 80) if i >= 4 else skill_row("x", "A", f"g{i}", 0)]
    m = LineupModel(index=index_rows(rows))
    for g in games:
        m.observe(g)
    units, who = m.missing([("wr1", "Star WR"), ("rb1", "Back"), ("rookie", "Rookie"), ("qa", "Quarterback")])
    assert units == pytest.approx(1.5)  # 90 + 60 yards; the rookie has under 3 games and the QB isn't a skill player
    assert [w["player"] for w in who] == ["Star WR", "Back"]
    assert m.missing([("wr1", "Star WR")] * 10)[0] == m.skill_cap


def test_skill_coefficient_is_learned_from_earlier_seasons_only():
    m = LineupModel()
    assert m.skill_b == 0.0
    for _ in range(300):
        m.record_skill_residual(0.0, 1.0, 2.0)  # when the visitor was missing 100 yards the home team won by 2 more
    assert m.skill_b == 0.0  # nothing applies until the season turns
    m.new_season()
    assert 0.5 < m.skill_b < 1.0
    assert m.skill_points(1.0) == pytest.approx(-m.skill_b)


def test_starter_who_is_out_is_replaced_by_the_backup_with_the_most_plays():
    m = LineupModel()
    m.season_plays[("A", "starter")] = 500.0
    m.season_plays[("A", "backup1")] = 90.0
    m.season_plays[("A", "backup2")] = 20.0
    m.season_plays[("B", "other")] = 300.0
    status = {(2020, 5, "starter"): "Out"}
    assert m.resolve_starter("A", "starter", status, 2020, 5) == ("backup1", True)
    assert m.resolve_starter("A", "starter", {(2020, 5, "starter"): "IR"}, 2020, 5) == ("backup1", True)
    assert m.resolve_starter("A", "starter", {(2020, 5, "starter"): "Questionable"}, 2020, 5) == ("starter", False)
    assert m.resolve_starter("A", "starter", {}, 2020, 5) == ("starter", False)
    assert m.resolve_starter("C", "solo", {(2020, 5, "solo"): "Doubtful"}, 2020, 5) == (None, True)
    m.last_starter["A"] = "starter"
    assert m.resolve_starter("A", None, {}, 2020, 5) == ("starter", False)


def test_adjust_sums_quarterback_and_skill_points_into_a_home_margin():
    a = lineup.Adjust(home_qb=2.0, away_qb=-1.0, home_skill=-0.5, away_skill=-1.5)
    assert (a.home, a.away, a.margin) == (1.5, -2.5, 4.0)


def test_engine_predictions_never_see_the_game_they_predict():
    games, rows = season_of_games(30)
    base = engine.walk_forward(games, rows)
    changed = [dict(g) for g in games]
    changed[-1]["home_score"], changed[-1]["away_score"] = 0, 60
    alt = engine.walk_forward(changed, rows)
    assert base[-1]["pred"].home_win_prob == pytest.approx(alt[-1]["pred"].home_win_prob)
    assert base[-1]["pred"].total == pytest.approx(alt[-1]["pred"].total)


def test_a_backup_quarterback_loss_costs_the_teams_rating_less_than_it_would_without_the_lineup_model():
    games, rows = season_of_games(40)
    # In the last game A's star sits and a backup loses badly.
    backup_game = game(99, 2020, "A", "B", 3, 31, "backup", "qb")
    rows.append(qb_row("backup", "A", "g99", 30, -6.0))
    drops = []
    for eng in (Engine(rows), Engine(rows, lineup=False)):
        for g in games:
            eng.start_game(g)
            eng.learn(g)
        before = eng.elo.rating("A")
        eng.start_game(backup_game)
        eng.learn(backup_game)
        drops.append(before - eng.elo.rating("A"))
    with_lineup, without = drops
    assert 0 < with_lineup < without


def test_lineup_off_gives_exactly_the_plain_models():
    games, rows = season_of_games(20)
    eng = Engine(rows, lineup=False)
    for g in games:
        eng.start_game(g)
        eng.learn(g)
    p = eng.predict(games[0])
    assert p.adjust.margin == 0.0 and p.margin == pytest.approx((eng.elo.rating("A") - eng.elo.rating("B") + eng.elo.home_advantage) / 25)


def test_engine_adjusts_an_upcoming_game_for_a_quarterback_who_is_out():
    games, rows = season_of_games(40)
    inj = {"status": {(2020, 18, "qa"): "Out"}, "out": {}, "posted": {(2020, 18)}}
    eng = engine.train(games, rows, inj)
    upcoming = {"season": 2020, "week": 18, "home_team": "A", "away_team": "B", "neutral": False}
    star = eng.predict(upcoming, home_qb="qa", away_qb="qb")
    backup = eng.predict(upcoming, home_qb="", away_qb="qb")  # nobody left: replacement level
    assert backup.home_win_prob < star.home_win_prob and backup.total < star.total
    assert backup.adjust.home_qb < star.adjust.home_qb - 2.0


@pytest.fixture
def slate_with_report(monkeypatch):
    games, rows = season_of_games(40)
    status = {(2020, 17, "qa"): "Out"}
    inj = {"status": status, "out": {(2020, 17, "A"): [("wr1", "Star WR")]}, "posted": {(2020, 17)}}
    eng = engine.train(games, rows, inj)
    eng.lineup.season_plays[("A", "backup")] = 60.0
    eng.lineup.index["names"]["backup"] = "Ben Backup"
    row = {
        "game_id": "2020_17_B_A", "season": "2020", "week": "17", "game_type": "REG", "gameday": "2020-12-27", "gametime": "13:00",
        "away_team": "B", "home_team": "A", "home_score": "", "away_score": "", "location": "Home", "roof": "outdoors",
        "stadium": "S", "spread_line": "3", "total_line": "44.5", "home_moneyline": "-150", "away_moneyline": "130",
        "home_spread_odds": "-110", "away_spread_odds": "-110", "over_odds": "-110", "under_odds": "-110",
        "home_qb_id": "qa", "home_qb_name": "Ace Arm", "away_qb_id": "qb", "away_qb_name": "Bo Backup",
    }
    monkeypatch.setattr(slate, "_schedule", lambda: [row])
    monkeypatch.setattr(slate.model_service, "engine", lambda: eng)
    return row


def test_game_summary_swaps_in_the_backup_and_reports_the_lineup(slate_with_report):
    g = slate.game_summary(slate_with_report)
    home = g["lineup"]["home"]
    assert g["lineup"]["report_posted"] is True
    assert home["replaced"] is True and home["listed_qb"] == "Ace Arm" and home["qb"] == "Ben Backup"
    assert home["qb_points"] < 0
    assert home["skill_out"] == []  # Star WR has no history in this fixture, so he adds nothing
    eng = slate.model_service.engine()
    eng.injuries["posted"].clear()  # without the report the same game is projected with the listed star
    healthy = slate.game_summary(slate_with_report)
    assert g["model"]["home_win_prob"] < healthy["model"]["home_win_prob"]
    assert g["total"]["projection"] < healthy["total"]["projection"]


def test_game_summary_ignores_the_report_before_it_is_posted(slate_with_report, monkeypatch):
    eng = slate.model_service.engine()
    eng.injuries["posted"].clear()
    g = slate.game_summary(slate_with_report)
    assert g["lineup"]["report_posted"] is False and g["lineup"]["home"]["replaced"] is False
    assert g["lineup"]["home"]["qb"] == "Ace Arm" and g["lineup"]["home"]["skill_out"] == []
