"""Aggregate performance statistics over a list of bets."""

from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from . import odds


def _block(bets: list) -> dict:
    settled = [b for b in bets if b.result != "pending"]
    wins = sum(1 for b in settled if b.result == "win")
    losses = sum(1 for b in settled if b.result == "loss")
    pushes = sum(1 for b in settled if b.result == "push")
    staked = sum(b.stake for b in settled)
    total_profit = sum(b.profit for b in settled)
    clvs = [b.clv for b in bets if b.clv is not None]
    return {
        "bets": len(bets),
        "settled": len(settled),
        "pending": len(bets) - len(settled),
        "wins": wins,
        "losses": losses,
        "pushes": pushes,
        "win_rate": wins / (wins + losses) if (wins + losses) else 0.0,
        "total_staked": round(staked, 2),
        "profit": round(total_profit, 2),
        "roi": odds.roi(total_profit, staked),
        "avg_clv": sum(clvs) / len(clvs) if clvs else None,
        "pct_beating_close": (sum(1 for c in clvs if c > 0) / len(clvs)) if clvs else None,
        "clv_sample": len(clvs),
    }


def summarize(bets: Iterable, starting_bankroll: float = 1000.0) -> dict:
    bets = list(bets)
    out = _block(bets)

    by_market: dict[str, list] = defaultdict(list)
    for b in bets:
        by_market[b.market].append(b)
    out["by_market"] = {m: _block(items) for m, items in sorted(by_market.items())}

    # Bankroll curve over settled bets, in chronological order.
    curve = []
    bankroll = starting_bankroll
    for b in sorted((b for b in bets if b.result != "pending"), key=lambda b: (b.placed_on, b.id)):
        bankroll += b.profit
        curve.append({"date": b.placed_on.isoformat(), "bankroll": round(bankroll, 2)})
    out["bankroll_curve"] = curve
    out["starting_bankroll"] = starting_bankroll
    return out
