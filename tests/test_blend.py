import pytest

from app import props


def test_blend_weight_drops_where_the_model_is_least_trustworthy():
    plain = {"median": 50.0, "injury_factor": 1.05, "snap_factor": 1.0}
    assert props.blend_weight(plain, 52.0) == props.MODEL_WEIGHT
    boosted = {"median": 50.0, "injury_factor": 1.40, "snap_factor": 1.0}
    assert props.blend_weight(boosted, 52.0) == props.LOW_CONFIDENCE_WEIGHT
    assert props.blend_weight(plain, 20.0) == props.BIG_GAP_WEIGHT  # model more than 35% away from the book


def test_blend_pulls_the_mean_toward_the_book_without_overshooting():
    cv2 = 0.5
    mean = 60.0
    median = props.gamma_median(mean, cv2)
    assert props.blend_mean(mean, median, cv2, 0.35) == pytest.approx(mean)  # the book agrees: nothing moves
    low = props.blend_mean(mean, 30.0, cv2, 0.35)
    assert 30.0 < low < mean
    assert props.blend_mean(mean, 30.0, cv2, 0.0) < low < props.blend_mean(mean, 30.0, cv2, 1.0)


def test_a_line_far_below_the_model_gives_a_smaller_over_chance_than_the_model_alone():
    cv2, mean, line = 0.5, 60.0, 30.0
    model_alone = props.prob_over(line, mean, cv2)
    blended = props.prob_over(line, props.blend_mean(mean, line, cv2, props.BIG_GAP_WEIGHT), cv2)
    assert blended < model_alone
    assert blended < props.prob_over(line, props.blend_mean(mean, line, cv2, props.MODEL_WEIGHT), cv2)


def test_role_split_is_used_for_receiving_and_receptions_only():
    on = {n for n, m in props.MARKETS.items() if m.role_split}
    assert on == {"receiving_yards", "receptions"}


def test_a_bigger_role_scales_the_teammates_out_features():
    state = props.MarketState(props.MARKETS["receiving_yards"])
    state.snap_pct["star"] = [0.9] * 5
    state.snap_pct["bit"] = [0.1] * 5
    assert state.role("star") > 0 > state.role("bit") and state.role("nobody") == 0.0
    star = state.features("A", None, passout=2.0, role=state.role("star"))
    bit = state.features("A", None, passout=2.0, role=state.role("bit"))
    assert star[props.F_PASS_ROLE] > 0 > bit[props.F_PASS_ROLE]
