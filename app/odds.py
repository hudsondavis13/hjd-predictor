"""Core betting math. Pure functions, no I/O, fully unit tested.

Conventions
-----------
- American odds are ints (e.g. -110, +150).
- Decimal odds are floats >= 1.0 (total return per 1 unit staked).
- Probabilities are floats in (0, 1).
"""

from __future__ import annotations

from typing import Sequence


def american_to_decimal(american: float) -> float:
    if american == 0:
        raise ValueError("American odds cannot be 0")
    if american > 0:
        return 1.0 + american / 100.0
    return 1.0 + 100.0 / abs(american)


def decimal_to_american(decimal: float) -> float:
    if decimal <= 1.0:
        raise ValueError("Decimal odds must be greater than 1.0")
    if decimal >= 2.0:
        return round((decimal - 1.0) * 100.0)
    return round(-100.0 / (decimal - 1.0))


def implied_probability(american: float) -> float:
    """Raw implied probability, vig included."""
    return 1.0 / american_to_decimal(american)


def remove_vig(american_odds: Sequence[float]) -> list[float]:
    """Proportional (multiplicative) de-vig across all outcomes of one market.

    Returns fair probabilities that sum to 1. Simple and standard; more
    sophisticated methods (power, Shin) exist but differ little on 2-way markets.
    """
    if len(american_odds) < 2:
        raise ValueError("Need at least two outcomes to remove vig")
    raw = [implied_probability(o) for o in american_odds]
    total = sum(raw)
    return [p / total for p in raw]


def overround(american_odds: Sequence[float]) -> float:
    """Bookmaker margin: sum of implied probabilities minus 1."""
    return sum(implied_probability(o) for o in american_odds) - 1.0


def expected_value(prob: float, american: float, stake: float = 1.0) -> float:
    """Expected profit of a bet given your own win probability."""
    profit_if_win = stake * (american_to_decimal(american) - 1.0)
    return prob * profit_if_win - (1.0 - prob) * stake


def edge(prob: float, american: float) -> float:
    """Expected profit per unit staked (EV / stake)."""
    return expected_value(prob, american, stake=1.0)


def kelly_fraction(prob: float, american: float) -> float:
    """Full Kelly fraction of bankroll. Clamped at 0 (never bet negative edge)."""
    b = american_to_decimal(american) - 1.0
    q = 1.0 - prob
    f = (b * prob - q) / b
    return max(0.0, f)


def kelly_stake(
    bankroll: float,
    prob: float,
    american: float,
    fraction: float = 0.25,
    max_pct: float = 0.05,
) -> float:
    """Fractional Kelly stake with a hard cap as a share of bankroll."""
    if bankroll <= 0:
        return 0.0
    f = kelly_fraction(prob, american) * fraction
    f = min(f, max_pct)
    return round(bankroll * f, 2)


def profit(stake: float, american: float, result: str) -> float:
    """Net profit for a settled bet. result in {'win', 'loss', 'push'}."""
    if result == "win":
        return round(stake * (american_to_decimal(american) - 1.0), 2)
    if result == "loss":
        return -round(stake, 2)
    if result == "push":
        return 0.0
    raise ValueError(f"Unknown result: {result!r}")


def clv(bet_american: float, closing_american: float) -> float:
    """Closing line value in probability points.

    Positive means you got a better price than the close. Computed on raw
    implied probability of the same side: closing_prob - bet_prob.
    """
    return implied_probability(closing_american) - implied_probability(bet_american)


def roi(total_profit: float, total_staked: float) -> float:
    return 0.0 if total_staked == 0 else total_profit / total_staked
