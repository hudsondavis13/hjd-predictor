import random

from app import props, snaps


def test_snap_trend_is_zero_until_enough_games_then_signed():
    state = props.MarketState(props.MARKETS["rushing_yards"])
    assert state.snap_trend("a") == 0.0
    state.snap_pct["a"] = [0.5, 0.5]
    assert state.snap_trend("a") == 0.0  # too few games
    state.snap_pct["a"] = [0.5] * 8 + [0.8, 0.8]
    assert state.snap_trend("a") > 0
    state.snap_pct["a"] = [0.8] * 8 + [0.4, 0.4]
    assert state.snap_trend("a") < 0
    state.snap_pct["a"] = [0.1] * 8 + [1.0, 1.0]
    assert state.snap_trend("a") == props.SNAP_CLIP  # clipped


def test_load_snaps_joins_pfr_to_gsis_and_skips_unknown_players(tmp_path):
    (tmp_path / "players.csv").write_text("gsis_id,pfr_id\n00-1,AAAA00\n00-2,\n")
    (tmp_path / "snap_counts_2024.csv").write_text(
        "game_id,pfr_player_id,offense_pct\n2024_01_A_B,AAAA00,0.75\n2024_01_A_B,ZZZZ00,0.5\n2024_01_A_B,AAAA00,NA\n"
    )
    assert snaps.load_snaps(tmp_path) == {("2024_01_A_B", "00-1"): 0.75}
    assert snaps.load_snaps(tmp_path / "missing") == {}


def _role_rows():
    """One back whose yards follow his snap share, which changes in streaks, plus a few steady backs."""
    rng = random.Random(1)
    rows, shares = [], {}
    share = {i: 0.5 for i in range(6)}
    for season in range(2008, 2016):
        for week in range(1, 18):
            gid = f"{season}_{week}_A_B"
            for i in range(6):
                if rng.random() < 0.12:
                    share[i] = rng.choice([0.25, 0.5, 0.75])
                yards = 120 * share[i] * rng.uniform(0.9, 1.1)
                shares[(gid, f"p{i}")] = share[i]
                rows.append({
                    "player_id": f"p{i}", "player_display_name": f"P{i}", "position": "RB", "team": "A",
                    "opponent_team": "B", "season": season, "week": week, "season_type": "REG", "game_id": gid,
                    "rushing_yards": yards, "carries": 10.0, "targets": 2.0, "receiving_yards": 0.0, "receptions": 1.0,
                    "passing_yards": 0.0, "attempts": 0.0, "rushing_epa": 0.0, "passing_epa": 0.0, "sacks_suffered": 0.0,
                })
    return rows, shares


def test_model_learns_that_growing_snap_share_raises_projection():
    rows, shares = _role_rows()
    state, recs = props.replay(rows, "rushing_yards", eval_from=2010, snaps=shares)
    b = dict(zip(state.active(), state.efficiency_betas(state.active())))
    assert b[props.F_SNAP] > 0
    summary = props.summarize_market(recs)
    assert summary["errors"]["model"]["mae"] < summary["errors"]["model_no_snap"]["mae"]
    assert {band["label"].split(",")[0] for band in summary["snap_impact"]["bands"]} >= {"Role shrinking", "Role growing"}


def test_without_snaps_the_model_is_unchanged():
    rows, _ = _role_rows()
    _, with_none = props.replay(rows, "rushing_yards", eval_from=2010)
    assert all(r["snap_trend"] == 0.0 and r["projection"] == r["projection_no_snap"] for r in with_none)


def test_project_player_separates_matchup_role_and_weather():
    rows, shares = _role_rows()
    state = props.train_state(rows, "rushing_yards", snaps=shares)
    out = props.project_player(state, rows[-1], "B")
    assert out["snap_used"] and out["snap_recent"] is not None
    chain = out["projection_with_matchup"] * out["snap_factor"]; assert abs(chain - out["projection_with_role"]) < 1e-6
    assert abs(chain - out["projection_without_weather"]) < 1e-6


def test_small_snap_swings_are_treated_as_steady():
    state = props.MarketState(props.MARKETS["passing_yards"])
    state.snap_pct["qb"] = [0.97] * 8 + [1.0, 1.0]  # garbage-time drive, a 3-point swing
    assert state.snap_trend("qb") == 0.0
    state.snap_pct["qb"] = [0.50] * 8 + [0.80, 0.80]  # a real jump
    assert state.snap_trend("qb") > 0.5
