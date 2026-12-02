"""FastAPI application."""

from __future__ import annotations

import os
import threading
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import model_service, odds, props, props_service
from .db import get_db, init_db
from .models import Bet
from .schemas import BetCreate, BetOut, BetUpdate
from .stats import summarize


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    if os.environ.get("HJD_WARMUP", "1") == "1":
        threading.Thread(target=props_service.warm, daemon=True).start()
    yield


app = FastAPI(
    title="HJD Predictor",
    description="NFL bet tracker with CLV analytics and an Elo-based probability model.",
    version="0.1.0",
    lifespan=lifespan,
)


_origins = os.environ.get("HJD_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in _origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


# ---- Bets -------------------------------------------------------------------


@app.post("/bets", response_model=BetOut, status_code=201)
def create_bet(payload: BetCreate, db: Session = Depends(get_db)):
    bet = Bet(**payload.model_dump())
    db.add(bet)
    db.commit()
    db.refresh(bet)
    return bet


@app.get("/bets", response_model=list[BetOut])
def list_bets(
    market: str | None = None,
    result: str | None = None,
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(Bet).order_by(Bet.placed_on.desc(), Bet.id.desc())
    if market:
        stmt = stmt.where(Bet.market == market)
    if result:
        stmt = stmt.where(Bet.result == result)
    return db.scalars(stmt.limit(limit).offset(offset)).all()


@app.get("/bets/{bet_id}", response_model=BetOut)
def get_bet(bet_id: int, db: Session = Depends(get_db)):
    bet = db.get(Bet, bet_id)
    if bet is None:
        raise HTTPException(404, "Bet not found")
    return bet


@app.patch("/bets/{bet_id}", response_model=BetOut)
def update_bet(bet_id: int, payload: BetUpdate, db: Session = Depends(get_db)):
    bet = db.get(Bet, bet_id)
    if bet is None:
        raise HTTPException(404, "Bet not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(bet, field, value)
    db.commit()
    db.refresh(bet)
    return bet


@app.delete("/bets/{bet_id}", status_code=204)
def delete_bet(bet_id: int, db: Session = Depends(get_db)):
    bet = db.get(Bet, bet_id)
    if bet is None:
        raise HTTPException(404, "Bet not found")
    db.delete(bet)
    db.commit()


# ---- Analytics --------------------------------------------------------------


@app.get("/stats")
def stats(starting_bankroll: float = Query(1000.0, gt=0), db: Session = Depends(get_db)):
    bets = db.scalars(select(Bet)).all()
    return summarize(bets, starting_bankroll)


# ---- Betting math utilities -------------------------------------------------


@app.get("/tools/kelly")
def kelly(
    bankroll: float = Query(gt=0),
    prob: float = Query(gt=0, lt=1),
    odds_american: int = Query(alias="odds"),
    fraction: float = Query(0.25, gt=0, le=1),
    max_pct: float = Query(0.05, gt=0, le=1),
):
    if abs(odds_american) < 100:
        raise HTTPException(422, "American odds must be <= -100 or >= +100")
    return {
        "edge": odds.edge(prob, odds_american),
        "full_kelly_fraction": odds.kelly_fraction(prob, odds_american),
        "suggested_stake": odds.kelly_stake(bankroll, prob, odds_american, fraction, max_pct),
    }


@app.get("/tools/devig")
def devig(home: int, away: int):
    for o in (home, away):
        if abs(o) < 100:
            raise HTTPException(422, "American odds must be <= -100 or >= +100")
    fair = odds.remove_vig([home, away])
    return {
        "home_fair_prob": fair[0],
        "away_fair_prob": fair[1],
        "overround": odds.overround([home, away]),
    }


# ---- Model ------------------------------------------------------------------


@app.get("/model/predict")
def predict(home: str, away: str, neutral: bool = False):
    try:
        return model_service.predict(home, away, neutral)
    except FileNotFoundError as e:
        raise HTTPException(503, str(e))


@app.get("/model/ratings")
def ratings():
    try:
        return model_service.current_ratings()
    except FileNotFoundError as e:
        raise HTTPException(503, str(e))


@app.get("/model/backtest")
def backtest():
    try:
        return model_service.backtest_summary()
    except FileNotFoundError:
        raise HTTPException(503, "NFL data not found. Run `python scripts/fetch_data.py` first.")


# ------------------------------------------------------------------ player props


@app.get("/props/backtest")
def props_backtest():
    try:
        results = props_service.backtest()
    except FileNotFoundError as e:
        raise HTTPException(503, str(e))
    return {
        "markets": {
            name: {"label": props.MARKETS[name].label, **summary} for name, summary in results.items()
        }
    }


@app.get("/props/players")
def props_players(q: str = Query("", max_length=60)):
    try:
        return props_service.search_players(q)
    except FileNotFoundError as e:
        raise HTTPException(503, str(e))


@app.get("/props/project")
def props_project(
    player: str = Query(..., min_length=2),
    market: str = Query("receiving_yards"),
    opponent: str | None = Query(None, min_length=2, max_length=3),
    line: float | None = Query(None, ge=0),
):
    if market not in props.MARKETS:
        raise HTTPException(422, f"market must be one of {sorted(props.MARKETS)}")
    try:
        result = props_service.project(player, market, opponent, line)
    except FileNotFoundError as e:
        raise HTTPException(503, str(e))
    if result is None:
        raise HTTPException(404, f"No {props.MARKETS[market].label.lower()} projection for '{player}'.")
    return result
