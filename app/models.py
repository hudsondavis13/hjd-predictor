"""ORM models."""

from __future__ import annotations

from datetime import date

from sqlalchemy import Date, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from . import odds
from .db import Base


class Bet(Base):
    __tablename__ = "bets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    placed_on: Mapped[date] = mapped_column(Date)
    sport: Mapped[str] = mapped_column(String(10), default="NFL")
    game_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    market: Mapped[str] = mapped_column(String(12))  # moneyline | spread | total
    selection: Mapped[str] = mapped_column(String(64))
    odds: Mapped[int] = mapped_column(Integer)  # American odds at time of bet
    closing_odds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stake: Mapped[float] = mapped_column(Float)
    sportsbook: Mapped[str | None] = mapped_column(String(32), nullable=True)
    model_prob: Mapped[float | None] = mapped_column(Float, nullable=True)
    result: Mapped[str] = mapped_column(String(8), default="pending")

    # Derived values (not stored, so they can never drift out of sync).
    @property
    def profit(self) -> float | None:
        if self.result == "pending":
            return None
        return odds.profit(self.stake, self.odds, self.result)

    @property
    def clv(self) -> float | None:
        if self.closing_odds is None:
            return None
        return odds.clv(self.odds, self.closing_odds)

    @property
    def edge(self) -> float | None:
        if self.model_prob is None:
            return None
        return odds.edge(self.model_prob, self.odds)
