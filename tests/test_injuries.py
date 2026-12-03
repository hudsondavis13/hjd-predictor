import random

from app import injuries, props


def test_load_injuries_keeps_out_doubtful_questionable_and_ignores_probable(tmp_path):
    (tmp_path / "injuries_2024.csv").write_text(
        "season,game_type,team,week,gsis_id,position,full_name,report_status\n"
        + "2024,REG,OAK,3,00-1,RB,A Back,Out\n2024,REG,OAK,3,00-2,RB,B Back,Questionable\n"
        + "2024,REG,OAK,3,00-3,RB,C Back,Probable\n2024,REG,OAK,3,00-4,RB,D Back,Doubtful\n"
    )
    inj = injuries.load_injuries(tmp_path)
    assert inj["status"][(2024, 3, "00-1")] == "Out" and (2024, 3, "00-3") not in inj["status"]
    assert [g for g, _ in inj["out"][(2024, 3, "LV")]] == ["00-1", "00-4"]  # team aliased, doubtful counts
    assert (2024, 3) in inj["posted"] and (2024, 4) not in inj["posted"]
    assert injuries.load_injuries(tmp_path / "none")["posted"] == set()


def _lineup(seed=2):
    """Two backs share a team. Back A usually takes 70% of snaps; when A is out, B's yards jump."""
    rng = random.Random(seed)
    rows, shares, out_list, status = [], {}, {}, {}
    for season in range(2012, 2019):
        for week in range(1, 18):
            gid = f"{season}_{week}_A_B"
            a_out = rng.random() < 0.2
            if a_out:
                out_list[(season, week, "A")] = [("pa", "Back A")]
            for pid, base, share in (("pa", 90.0, 0.7), ("pb", 30.0, 0.3)):
                if pid == "pa" and a_out:
                    continue
                yards = (base if pid == "pa" else 30.0 + (55.0 if a_out else 0.0)) * rng.uniform(0.9, 1.1)
                shares[(gid, pid)] = (0.9 if (pid == "pb" and a_out) else share)
                rows.append({
                    "player_id": pid, "player_display_name": pid, "position": "RB", "team": "A", "opponent_team": "B",
                    "season": season, "week": week, "season_type": "REG", "game_id": gid, "rushing_yards": yards,
                    "carries": 10.0, "targets": 2.0, "receiving_yards": 0.0, "receptions": 1.0, "passing_yards": 0.0,
                    "attempts": 0.0, "rushing_epa": 0.0, "passing_epa": 0.0, "sacks_suffered": 0.0,
                })
    inj = {"status": {(s, w, g): "Out" for (s, w, t), lst in out_list.items() for g, _ in lst}, "out": out_list,
           "posted": {(s, w) for s in range(2012, 2019) for w in range(1, 18)}}
    return rows, shares, inj


def test_absence_counts_only_teammates_at_his_position_on_his_team():
    state = props.MarketState(props.MARKETS["rushing_yards"])
    state.snap_pct["pa"] = [0.7] * 5
    state.team_of["pa"], state.pos_of["pa"] = "A", "RB"
    inj = {"status": {}, "out": {(2024, 5, "A"): [("pa", "Back A")]}, "posted": {(2024, 5)}}
    units, who = state.absence("pb", "A", "RB", 2024, 5, inj)
    assert abs(units - 1.4) < 1e-9 and who[0]["name"] == "Back A"
    assert state.absence("pb", "A", "WR", 2024, 5, inj)[0] == 0.0  # different position
    assert state.absence("pb", "C", "RB", 2024, 5, inj)[0] == 0.0  # different team
    assert state.absence("pa", "A", "RB", 2024, 5, inj)[0] == 0.0  # not his own absence
    assert state.absence("pb", "A", "RB", 2024, 6, inj)[0] == 0.0  # different week
    assert state.absence("pb", "A", "RB", 2024, 5, None)[0] == 0.0


def test_model_learns_that_a_starter_out_lifts_the_backup():
    rows, shares, inj = _lineup()
    state, recs = props.replay(rows, "rushing_yards", eval_from=2014, snaps=shares, injuries=inj)
    idx = state.active()
    b = dict(zip(idx, state.efficiency_betas(idx)))
    assert b[props.F_ABSENT] > 0
    summary = props.summarize_market(recs)
    starter_out = next(x for x in summary["injury_impact"]["bands"] if x["label"] == "A starter is out at his position")
    assert abs(starter_out["bias_with"]) < abs(starter_out["bias_without"])


def test_without_injuries_the_model_is_unchanged():
    rows, shares, _ = _lineup()
    _, recs = props.replay(rows, "rushing_yards", eval_from=2014, snaps=shares)
    assert all(r["absent"] == 0.0 and r["projection"] == r["projection_no_injury"] for r in recs)


def test_project_player_reports_own_status_teammates_and_exact_chain():
    rows, shares, inj = _lineup()
    inj["status"][(2019, 1, "pb")] = "Questionable"
    inj["out"][(2019, 1, "A")] = [("pa", "Back A")]
    inj["posted"].add((2019, 1))
    state = props.train_state(rows, "rushing_yards", snaps=shares, injuries=inj)
    pb = next(r for r in reversed(rows) if r["player_id"] == "pb")
    out = props.project_player(state, pb, "B", injuries=inj, game=(2019, 1))
    assert out["own_status"] == "Questionable" and out["teammates_out"][0]["name"] == "Back A"
    assert out["report_posted"] and out["injury_used"]
    assert abs(out["projection_with_role"] * out["injury_factor"] - out["projection_without_weather"]) < 1e-6
    quiet = props.project_player(state, pb, "B", injuries=inj, game=(2019, 2))
    assert quiet["injury_factor"] == 1.0 and not quiet["report_posted"]


def test_related_out_separates_qb_and_other_pass_catchers():
    state = props.MarketState(props.MARKETS["receiving_yards"])
    for pid, pos in (("qb", "QB"), ("wr2", "WR"), ("rb", "RB"), ("te", "TE"), ("wr1", "WR")):
        state.snap_pct[pid] = [0.8] * 5
        state.team_of[pid], state.pos_of[pid] = "A", pos
    inj = {
        "status": {}, "posted": {(2024, 5)},
        "out": {(2024, 5, "A"): [("qb", "QB"), ("wr2", "Other WR"), ("rb", "Back")]},
    }
    qb, qb_who, passing, pass_who = state.related_out("wr1", "A", "WR", 2024, 5, inj)
    assert qb == 0.8 and qb_who[0]["name"] == "QB"  # quarterback share, capped at 1.5
    assert abs(passing - 1.6) < 1e-9  # the RB only; the other WR is same-position and counted by `absence`
    assert [w["name"] for w in pass_who] == ["Back"]
    qb2, _, pass2, _ = state.related_out("qb", "A", "QB", 2024, 5, inj)
    assert qb2 == 0.0 and pass2 > 0  # a quarterback is not helped by his own absence; receivers out matter to him
    assert state.related_out("wr1", "A", "WR", 2024, 6, inj)[0] == 0.0


def test_a_backups_history_is_deflated_for_games_the_starter_missed():
    rows, shares, inj = _lineup()
    state, _ = props.replay(rows, "rushing_yards", eval_from=2014, snaps=shares, injuries=inj)
    state0, _ = props.replay(rows, "rushing_yards", eval_from=2014, snaps=shares)
    assert state.player_mean("pb", "RB") < state0.player_mean("pb", "RB")  # his hot games no longer count at face value
    assert max(state.snap_pct["pb"][-60:]) < 0.9  # nor does the snap share earned while the starter was out


def test_a_regular_who_simply_was_not_there_counts_as_absent_even_if_unreported():
    state = props.MarketState(props.MARKETS["rushing_yards"])
    state.snap_pct["pa"] = [0.7] * 5
    state.team_of["pa"], state.pos_of["pa"] = "A", "RB"
    state.players_by_team["A"].add("pa")
    state.last_seen["pa"], state.clock = (2024, 4), 5
    inj = {"status": {}, "out": {}, "posted": set()}
    units, who = state.absence("pb", "A", "RB", 2024, 5, inj, played={"pb"})
    assert units > 0 and who[0]["status"] == "Missed"
    assert state.absence("pb", "A", "RB", 2024, 5, inj, played={"pb", "pa"})[0] == 0.0
    state.last_seen["pa"] = (2023, 17)  # last played the previous season: could have left, so not counted
    state.clock += 1  # a new week, so the earlier scan is not reused
    assert state.absence("pb", "A", "RB", 2024, 5, inj, played={"pb"})[0] == 0.0


def _roster(tmp_path):
    head = "season,team,position,status,full_name,gsis_id,week,game_type\n"
    rows = [f"2024,OAK,RB,RES,A Back,00-1,{w},REG" for w in (3, 4, 5, 6)] + [
        "2024,OAK,RB,ACT,A Back,00-1,2,REG", "2024,OAK,WR,INA,B Wide,00-2,3,REG", "2024,OAK,WR,RES,C Wide,00-3,3,REG"]
    (tmp_path / "roster_weekly_2024.csv").write_text(head + "\n".join(rows) + "\n")
    return tmp_path


def test_injured_reserve_players_come_from_the_weekly_roster(tmp_path):
    inj = injuries.load_injuries(tmp_path / "none", rosters=_roster(tmp_path))
    assert [g for g, _ in inj["out"][(2024, 3, "LV")]] == ["00-1", "00-3"]  # INA is a game-day scratch, not IR
    assert inj["status"][(2024, 3, "00-1")] == "IR"
    assert injuries.known(inj, 2024, 3) and not injuries.known(inj, 2024, 9)  # known without a posted report


def test_ir_can_be_capped_to_a_players_first_weeks(tmp_path):
    inj = injuries.load_injuries(tmp_path / "none", rosters=_roster(tmp_path), max_ir_weeks=2)
    assert (2024, 4, "00-1") in inj["status"] and (2024, 5, "00-1") not in inj["status"]


def test_a_report_status_beats_the_roster(tmp_path):
    (tmp_path / "injuries_2024.csv").write_text("season,game_type,team,week,gsis_id,position,full_name,report_status\n2024,REG,OAK,3,00-1,RB,A Back,Doubtful\n")
    inj = injuries.load_injuries(tmp_path, rosters=_roster(tmp_path))
    assert inj["status"][(2024, 3, "00-1")] == "Doubtful"
    assert [g for g, _ in inj["out"][(2024, 3, "LV")]].count("00-1") == 1
