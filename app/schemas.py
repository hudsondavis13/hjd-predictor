"""Request/response schemas."""

from __future__ import annotations

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

Market = Literal["moneyline", "spread", "total"]
Result = Literal["pending", "win", "loss", "push"]


def _check_american(v: Optional[int]) -> Optional[int]:
    if v is not None and abs(v) < 100:
        raise ValueError("American odds must be <= -100 or >= +100")
    return v


class BetBase(BaseModel):
    placed_on: date
    sport: str = "NFL"
    game_id: Optional[str] = None
    market: Market
    selection: str = Field(min_length=1, max_length=64)
    odds: int
    closing_odds: Optional[int] = None
    stake: float = Field(gt=0)
    sportsbook: Optional[str] = None
    model_prob: Optional[float] = Field(default=None, gt=0, lt=1)
    result: Result = "pending"

    _odds_ok = field_validator("odds", "closing_odds")(_check_american)


class BetCreate(BetBase):
    pass


class BetUpdate(BaseModel):
    """All fields optional; used for settling bets and adding closing lines."""

    placed_on: Optional[date] = None
    game_id: Optional[str] = None
    market: Optional[Market] = None
    selection: Optional[str] = Field(default=None, min_length=1, max_length=64)
    odds: Optional[int] = None
    closing_odds: Optional[int] = None
    stake: Optional[float] = Field(default=None, gt=0)
    sportsbook: Optional[str] = None
    model_prob: Optional[float] = Field(default=None, gt=0, lt=1)
    result: Optional[Result] = None

    _odds_ok = field_validator("odds", "closing_odds")(_check_american)


class BetOut(BetBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    profit: Optional[float] = None
    clv: Optional[float] = None
    edge: Optional[float] = None
