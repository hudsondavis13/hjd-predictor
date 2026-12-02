from datetime import date

import pytest

from app.models import Bet
from app.stats import summarize


def bet(id_, market, odds, stake, result, closing=None, day=1):
    return Bet(
        id=id_,
        placed_on=date(2025, 9, day),
        market=market,
        selection="X",
        odds=odds,
        closing_odds=closing,
        stake=stake,
        result=result,
    )


def test_summary_core_numbers():
    bets = [
        bet(1, "moneyline", 100, 10, "win"),   # +10
        bet(2, "moneyline", -110, 11, "loss"),  # -11
        bet(3, "spread", -110, 22, "pending"),
    ]
    s = summarize(bets)
    assert s["bets"] == 3 and s["settled"] == 2 and s["pending"] == 1
    assert s["total_staked"] == 21.0  # pending bets are not counted as staked
    assert s["profit"] == -1.0
    assert s["roi"] == pytest.approx(-1 / 21)
    assert s["win_rate"] == 0.5


def test_pushes_do_not_count_toward_win_rate():
    s = summarize([bet(1, "moneyline", 100, 10, "win"), bet(2, "moneyline", 100, 10, "push")])
    assert s["win_rate"] == 1.0
    assert s["pushes"] == 1


def test_clv_aggregation_ignores_bets_without_closing_line():
    bets = [
        bet(1, "moneyline", 150, 10, "win", closing=130),    # beat the close
        bet(2, "moneyline", -120, 10, "loss", closing=-110),  # lost to the close
        bet(3, "moneyline", -110, 10, "win"),                 # no closing line
    ]
    s = summarize(bets)
    assert s["clv_sample"] == 2
    assert s["pct_beating_close"] == 0.5


def test_clv_is_none_when_no_closing_lines():
    s = summarize([bet(1, "moneyline", 100, 10, "win")])
    assert s["avg_clv"] is None and s["pct_beating_close"] is None


def test_breakdown_by_market_and_bankroll_curve():
    bets = [
        bet(1, "moneyline", 100, 10, "win", day=1),
        bet(2, "spread", -110, 11, "loss", day=2),
    ]
    s = summarize(bets, starting_bankroll=1000)
    assert set(s["by_market"]) == {"moneyline", "spread"}
    assert s["by_market"]["spread"]["profit"] == -11.0
    assert [p["bankroll"] for p in s["bankroll_curve"]] == [1010.0, 999.0]


def test_empty_input():
    s = summarize([])
    assert s["bets"] == 0 and s["roi"] == 0.0 and s["bankroll_curve"] == []
