"""Would betting the model's biggest disagreements with the book have made money?

    python scripts/run_edges_backtest.py

Walk-forward Elo from 2012 on. For every game the model's favorite side of the moneyline and of the
spread is bet at the posted price whenever its edge (model chance minus the book's no-vig chance)
clears each threshold. Totals are covered by scripts/run_totals_backtest.py.
"""

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import edges, odds
from app.data import DEFAULT_PATH
from app.elo import EloModel

THRESHOLDS = (0.02, 0.04, 0.06, 0.08, 0.10)
FIRST_SEASON = 2012


def num(x: str) -> float | None:
    return None if x in ("", "NA") else float(x)


def main() -> None:
    with open(DEFAULT_PATH, newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["home_score"] not in ("", "NA")]
    rows.sort(key=lambda r: (int(r["season"]), int(r["week"]), r["gameday"]))
    model, current = EloModel(), None
    results = {k: {t: [0, 0, 0.0] for t in THRESHOLDS} for k in ("Moneyline", "Spread")}  # bets, wins, profit

    def record(kind: str, edge: float, price: float, won: bool) -> None:
        for t in THRESHOLDS:
            if edge >= t:
                bets = results[kind][t]
                bets[0] += 1
                bets[1] += won
                bets[2] += (odds.american_to_decimal(price) - 1) if won else -1

    for r in rows:
        season = int(r["season"])
        if current is not None and season != current:
            model.new_season()
        current = season
        home, away = r["home_team"], r["away_team"]
        neutral = r["location"] == "Neutral"
        hs, as_ = int(float(r["home_score"])), int(float(r["away_score"]))
        if season >= FIRST_SEASON:
            diff = model.rating(home) - model.rating(away) + (0 if neutral else model.home_advantage)
            p_home = 1 / (1 + 10 ** (-diff / 400))
            hm, am = num(r["home_moneyline"]), num(r["away_moneyline"])
            if hm and am and hs != as_:
                mh, ma = odds.remove_vig([hm, am])
                record("Moneyline", p_home - mh, hm, hs > as_)
                record("Moneyline", (1 - p_home) - ma, am, as_ > hs)
            line = num(r["spread_line"])  # positive: the home team is favored by that many
            if line is not None and (hs - as_) != line:
                hso, aso = num(r["home_spread_odds"]) or -110, num(r["away_spread_odds"]) or -110
                bh, ba = odds.remove_vig([hso, aso])
                p_cover = edges.cover_probability(diff / 25, -line)
                cover = (hs - as_) - line > 0
                record("Spread", p_cover - bh, hso, cover)
                record("Spread", (1 - p_cover) - ba, aso, not cover)
        model.update(home, away, hs, as_, neutral)

    print(f"Betting the model's side whenever its edge clears a threshold, {FIRST_SEASON} to now (break-even is ROI 0%)")
    for kind, by in results.items():
        print(f"\n{kind}")
        for t, (n, w, profit) in by.items():
            if n:
                print(f"  edge >= {t:.0%}: {n:5d} bets, {w / n:.1%} won, ROI {profit / n:+.1%}")


if __name__ == "__main__":
    main()
