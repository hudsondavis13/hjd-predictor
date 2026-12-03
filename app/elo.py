"""NFL Elo ratings.

A margin-of-victory-adjusted Elo model with home-field advantage and
between-season regression to the mean. Parameters follow the widely
published FiveThirtyEight-style NFL Elo setup and are all tunable.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass
class EloModel:
    k: float = 20.0
    home_advantage: float = 48.0
    initial_rating: float = 1500.0
    mean_rating: float = 1505.0
    season_regression: float = 1.0 / 3.0
    ratings: dict[str, float] = field(default_factory=dict)

    def rating(self, team: str) -> float:
        return self.ratings.get(team, self.initial_rating)

    def predict_home_win(self, home: str, away: str, neutral: bool = False, offset: float = 0.0) -> float:
        """Probability the home team wins, before the game is played. `offset` is extra rating points for
        the home side from things the ratings don't know, such as who is playing quarterback."""
        diff = self.rating(home) - self.rating(away) + offset
        if not neutral:
            diff += self.home_advantage
        return 1.0 / (1.0 + 10.0 ** (-diff / 400.0))

    def _mov_multiplier(self, margin: float, winner_elo_diff: float) -> float:
        # Dampens blowouts and corrects for favorites running up the score.
        return math.log(abs(margin) + 1.0) * (2.2 / (winner_elo_diff * 0.001 + 2.2))

    def update(
        self,
        home: str,
        away: str,
        home_score: int,
        away_score: int,
        neutral: bool = False,
        offset: float = 0.0,
    ) -> None:
        """Update both teams' ratings after a completed game. With an `offset`, the result is judged against
        the expectation that included it, so a backup quarterback's loss costs the team's rating less."""
        p_home = self.predict_home_win(home, away, neutral, offset)
        if home_score > away_score:
            actual = 1.0
        elif home_score < away_score:
            actual = 0.0
        else:
            actual = 0.5

        margin = home_score - away_score
        if actual == 0.5:
            mult = 1.0
        else:
            diff = self.rating(home) - self.rating(away) + offset + (0 if neutral else self.home_advantage)
            winner_diff = diff if actual == 1.0 else -diff
            mult = self._mov_multiplier(margin, winner_diff)

        delta = self.k * mult * (actual - p_home)
        self.ratings[home] = self.rating(home) + delta
        self.ratings[away] = self.rating(away) - delta

    def new_season(self) -> None:
        """Pull every team part of the way back toward the league mean."""
        for team, r in list(self.ratings.items()):
            self.ratings[team] = r + (self.mean_rating - r) * self.season_regression
