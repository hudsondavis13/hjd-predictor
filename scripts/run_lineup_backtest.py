"""What do quarterback and injury adjustments add? Same games, with and without them.

    python scripts/run_lineup_backtest.py

Runs the game engine walk-forward over every completed game twice, once treating every lineup as the
usual one and once adjusting for the starting quarterback and skill players on the injury report, and
compares both with the closing moneyline and total.
"""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import edges, engine, injuries, odds, props_service, totals, weather
from app.backtest import log_loss
from app.data import DEFAULT_PATH, load_games

SPLIT = 2020  # the settings were tuned on 2012-2019, so 2020 on is the untouched test


def result(g: dict) -> float:
    return 1.0 if g["home_score"] > g["away_score"] else 0.0 if g["home_score"] < g["away_score"] else 0.5


def summarize(label: str, runs: list[dict], lo: int, hi: int) -> dict:
    rows = [r for r in runs if lo <= r["game"]["season"] <= hi and r["game"]["market_home_prob"] is not None]
    y = [result(r["game"]) for r in rows]
    ll = log_loss([r["pred"].home_win_prob for r in rows], y)
    margin_mae = sum(abs((r["game"]["home_score"] - r["game"]["away_score"]) - r["pred"].margin) for r in rows) / len(rows)
    tot = [r for r in rows if r["game"]["total_line"] is not None]
    tmae = sum(abs(r["game"]["home_score"] + r["game"]["away_score"] - r["pred"].total) for r in tot) / len(tot)
    return {"label": label, "n": len(rows), "ll": ll, "margin_mae": margin_mae, "total_mae": tmae, "rows": rows, "tot": tot}


def spread_roi(rows: list[dict], threshold: float) -> tuple[int, float, float]:
    bets = wins = 0
    profit = 0.0
    for r in rows:
        g = r["game"]
        line = g["spread_line"]
        if line is None or (g["home_score"] - g["away_score"]) == line:
            continue
        p_cover = edges.cover_probability(r["pred"].margin, -line)
        for p, won in ((p_cover, (g["home_score"] - g["away_score"]) - line > 0), (1 - p_cover, (g["home_score"] - g["away_score"]) - line < 0)):
            if p - 0.5 >= threshold:
                bets += 1
                wins += won
                profit += (100 / 110) if won else -1
    return bets, (wins / bets if bets else 0.0), (profit / bets if bets else 0.0)


def main() -> None:
    games = load_games(DEFAULT_PATH)
    rows = props_service.rows()
    inj = injuries.load_injuries()
    wx = weather.load_history(DEFAULT_PATH)
    plain = engine.walk_forward(games, rows, inj, wx, lineup=False)
    adj = engine.walk_forward(games, rows, inj, wx, lineup=True)
    print("Win probability log loss (lower is better), against the closing moneyline\n")
    for lo, hi, name in ((2012, SPLIT - 1, f"2012-{SPLIT - 1} (tuning)"), (SPLIT, 2100, f"{SPLIT} on (test)")):
        a, b = summarize("plain", plain, lo, hi), summarize("lineup", adj, lo, hi)
        mkt = log_loss([r["game"]["market_home_prob"] for r in a["rows"]], [result(r["game"]) for r in a["rows"]])
        print(f"{name}: {a['n']} games")
        print(f"  Elo only             {a['ll']:.4f}   margin miss {a['margin_mae']:.2f}   total miss {a['total_mae']:.2f}")
        print(f"  + QB and injuries    {b['ll']:.4f}   margin miss {b['margin_mae']:.2f}   total miss {b['total_mae']:.2f}")
        print(f"  closing moneyline    {mkt:.4f}")
        mt = sum(abs(r["game"]["home_score"] + r["game"]["away_score"] - r["game"]["total_line"]) for r in b["tot"]) / len(b["tot"])
        print(f"  closing total miss   {mt:.2f}\n")
    print("Betting the model's side of the spread whenever its cover chance beats 50% by the threshold (-110):")
    for label, runs in (("Elo only", plain), ("+ QB and injuries", adj)):
        s = summarize(label, runs, 2012, 2100)
        for t in (0.02, 0.05, 0.10):
            n, hit, roi = spread_roi(s["rows"], t)
            print(f"  {label:18s} edge >= {t:.0%}: {n:5d} bets, {hit:.1%} won, ROI {roi:+.1%}")
    print("\nWeather and lineups are learned from earlier seasons only; no game sees its own result.")
    eng = engine.train(games, rows, inj, wx)
    print(f"Skill players: {eng.lineup.skill_b:.2f} points lost per 100 scrimmage yards of listed-out production")


if __name__ == "__main__":
    main()
