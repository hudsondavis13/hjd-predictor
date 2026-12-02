import pytest

from app import odds


def test_american_to_decimal():
    assert odds.american_to_decimal(-110) == pytest.approx(1.909090909)
    assert odds.american_to_decimal(150) == pytest.approx(2.5)
    assert odds.american_to_decimal(-200) == pytest.approx(1.5)
    assert odds.american_to_decimal(100) == pytest.approx(2.0)


def test_zero_odds_rejected():
    with pytest.raises(ValueError):
        odds.american_to_decimal(0)


def test_decimal_to_american_round_trip():
    assert odds.decimal_to_american(2.5) == 150
    assert odds.decimal_to_american(1.5) == -200
    for american in (-250, -110, 100, 175, 400):
        assert odds.decimal_to_american(odds.american_to_decimal(american)) == american


def test_decimal_to_american_rejects_non_positive_return():
    with pytest.raises(ValueError):
        odds.decimal_to_american(1.0)


def test_implied_probability_includes_vig():
    assert odds.implied_probability(-110) == pytest.approx(0.5238095)
    assert odds.implied_probability(200) == pytest.approx(1 / 3)


def test_remove_vig_even_market():
    assert odds.remove_vig([-110, -110]) == pytest.approx([0.5, 0.5])


def test_remove_vig_sums_to_one_and_preserves_order():
    fair = odds.remove_vig([-150, 130])
    assert sum(fair) == pytest.approx(1.0)
    assert fair[0] > fair[1]
    # Fair probability for the favorite is below its raw implied probability.
    assert fair[0] < odds.implied_probability(-150)


def test_remove_vig_needs_two_outcomes():
    with pytest.raises(ValueError):
        odds.remove_vig([-110])


def test_overround():
    assert odds.overround([-110, -110]) == pytest.approx(0.047619, abs=1e-5)


def test_expected_value_and_edge():
    # 55% to win at -110: EV on a $100 stake is +$5.
    assert odds.expected_value(0.55, -110, stake=100) == pytest.approx(5.0)
    assert odds.edge(0.55, -110) == pytest.approx(0.05)
    assert odds.edge(0.50, -110) < 0


def test_kelly_fraction():
    assert odds.kelly_fraction(0.6, 100) == pytest.approx(0.2)
    assert odds.kelly_fraction(0.4, 100) == 0.0  # never bet negative edge


def test_kelly_stake_fraction_and_cap():
    assert odds.kelly_stake(1000, 0.6, 100, fraction=0.25, max_pct=0.5) == pytest.approx(50.0)
    assert odds.kelly_stake(1000, 0.6, 100, fraction=1.0, max_pct=0.03) == pytest.approx(30.0)
    assert odds.kelly_stake(0, 0.6, 100) == 0.0
    assert odds.kelly_stake(1000, 0.4, 100) == 0.0


def test_profit():
    assert odds.profit(110, -110, "win") == pytest.approx(100.0)
    assert odds.profit(110, -110, "loss") == pytest.approx(-110.0)
    assert odds.profit(110, -110, "push") == 0.0
    assert odds.profit(100, 150, "win") == pytest.approx(150.0)
    with pytest.raises(ValueError):
        odds.profit(100, -110, "void")


def test_clv_sign():
    # Took -110, line closed -120: market moved toward us, positive CLV.
    assert odds.clv(-110, -120) > 0
    # Took +150, closed +130: better price than the close, positive CLV.
    assert odds.clv(150, 130) == pytest.approx(1 / 2.3 - 0.4)
    # Took -120, closed -110: worse price, negative CLV.
    assert odds.clv(-120, -110) < 0
    assert odds.clv(-110, -110) == 0


def test_roi():
    assert odds.roi(10, 100) == pytest.approx(0.1)
    assert odds.roi(0, 0) == 0.0
