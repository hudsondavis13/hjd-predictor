"""Walk-forward backtest of the game totals model against the closing total.

    python scripts/run_totals_backtest.py

Prints the model's average miss next to the market's on the same games, and whether the model's
disagreements with the market point the right way.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import totals, weather
from app.data import DEFAULT_PATH, load_games


def main() -> None:
    games = load_games(DEFAULT_PATH)
    wx = weather.load_history(DEFAULT_PATH)
    print(f"Rain history loaded: {weather.precip_loaded(wx)}")
    rows = totals.walk_forward(games, wx)
    b = totals.backtest(rows)
    print(f"\n{b['n_games']} games with a closing total, {b['first_season']} to {b['last_season']}")
    for name in ("model", "market"):
        e = b[name]
        print(f"  {name:7s} average miss {e['mae']:.2f} pts   bias {e['bias']:+.2f}   rmse {e['rmse']:.2f}")
    v = b["value_added"]
    print(f"\nWhen the model sits above the market by 1 point, the actual total ran {v['slope']:+.3f} points higher")
    print(f"  (standard error {v['stderr']:.3f}; 0 means the model's disagreements carry no information, 1 means the model is right)")
    print("\nBetting the model's side of the closing total:")
    for p in b["picks"]:
        if p["bets"]:
            print(f"  gap >= {p['min_gap']:.0f}: {p['bets']:5d} bets, {p['hit_rate']:.1%} hit rate, ROI at -110 {p['roi_at_minus_110']:+.1%}")
    model = totals.train(games, wx)
    print("\nWeather effect on the total, points per unit:")
    for n, bta in zip(totals.WX_NAMES, model.beta):
        print(f"  {n:5s} {bta:+.2f}")


if __name__ == "__main__":
    main()
