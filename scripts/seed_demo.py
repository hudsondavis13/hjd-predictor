"""Seed the database with a simulated NFL paper-trading history.

This is DEMO data, clearly labeled as such (sportsbook = "DemoBook"). It uses
real game results and real historical moneylines from nflverse, but the
"bet-time" prices are synthetic: the recorded closing line with small random
noise, so CLV is meaningful but not a claim about real-world price shopping.

Bets are placed when the Elo model sees a >= 3% edge over the closing price,
sized with capped quarter Kelly. Idempotent: re-running replaces demo bets.

Usage: python scripts/seed_demo.py
"""

import random
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import odds
from app.backtest import walk_forward
from app.data import load_games
from app.db import SessionLocal, init_db
from app.models import Bet

SEASONS = (2024, 2025)
MIN_EDGE = 0.03
START_BANKROLL = 1000.0
DEMO_BOOK = "DemoBook"


def main() -> None:
    rng = random.Random(42)
    games = load_games()
    by_id = {g["game_id"]: g for g in games}
    first = min(g["season"] for g in games)
    result = walk_forward(games, warmup_seasons=2006 - first)

    init_db()
    bankroll = START_BANKROLL
    new_bets: list[Bet] = []

    for r in result.predictions:
        if r["season"] not in SEASONS:
            continue
        g = by_id[r["game_id"]]
        if not g["home_moneyline"] or not g["away_moneyline"]:
            continue

        sides = [
            (g["home_team"], r["p_home"], g["home_moneyline"], g["home_score"] - g["away_score"]),
            (g["away_team"], 1 - r["p_home"], g["away_moneyline"], g["away_score"] - g["home_score"]),
        ]
        team, prob, close_ml, margin = max(sides, key=lambda s: odds.edge(s[1], s[2]))
        if odds.edge(prob, close_ml) < MIN_EDGE:
            continue

        # Synthetic bet-time price: closing price plus ~1.5% noise in decimal odds.
        dec = max(1.02, odds.american_to_decimal(close_ml) * (1 + rng.gauss(0, 0.015)))
        bet_ml = int(odds.decimal_to_american(dec))
        stake = odds.kelly_stake(bankroll, prob, bet_ml, fraction=0.25, max_pct=0.03)
        if stake < 1:
            continue

        outcome = "win" if margin > 0 else "loss" if margin < 0 else "push"
        bankroll += odds.profit(stake, bet_ml, outcome)

        new_bets.append(
            Bet(
                placed_on=date.fromisoformat(g["gameday"]),
                sport="NFL",
                game_id=g["game_id"],
                market="moneyline",
                selection=f"{team} ML",
                odds=bet_ml,
                closing_odds=int(close_ml),
                stake=stake,
                sportsbook=DEMO_BOOK,
                model_prob=round(prob, 4),
                result=outcome,
            )
        )

    with SessionLocal() as db:
        db.query(Bet).filter(Bet.sportsbook == DEMO_BOOK).delete()
        db.add_all(new_bets)
        db.commit()

    print(f"Seeded {len(new_bets)} demo bets. Simulated bankroll: ${START_BANKROLL:,.0f} -> ${bankroll:,.2f}")


if __name__ == "__main__":
    main()
