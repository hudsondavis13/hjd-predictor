"""Game totals: a scoring model for the over/under.

Each team has an offense rating and a defense rating, in points per game above the league average
(a positive defense rating means the team gives up more points than average). A game's projected
points for a team are

    league average + its offense + the opponent's defense (+ half the home-field edge for the home team)

After every game the ratings move toward what happened, like Elo does for wins. Two corrections sit
on top:

    - Weather and roof: wind, cold, rain and domes move scoring. How much is learned from earlier
      seasons only, with a ridge fit on how far past games landed from the ratings' projection.
    - Season change: ratings shrink toward zero each year, because rosters turn over.

The model sees no injuries, quarterback changes or pace, so it is a baseline. The backtest in
`backtest()` compares it to the closing total on the same games, which is the number that matters.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .weather import INDOOR_ROOFS, wx_features

N_WX = 4  # wind, cold, rain, dome
WX_NAMES = ("wind", "cold", "rain", "dome")
SD_FLOOR = 10.0


def wx_vector(wx: dict | None) -> list[float]:
    """[wind, cold, rain, dome] for a game's conditions. All zero when conditions are unknown."""
    if not wx:
        return [0.0] * N_WX
    wind, cold, rain = wx_features(wx)
    return [wind, cold, rain, 1.0 if wx.get("roof") in INDOOR_ROOFS else 0.0]


def solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Solve a x = b by Gaussian elimination with partial pivoting (a is small and positive definite)."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[piv] = m[piv], m[col]
        for r in range(col + 1, n):
            f = m[r][col] / m[col][col]
            for c in range(col, n + 1):
                m[r][c] -= f * m[col][c]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (m[i][n] - sum(m[i][j] * x[j] for j in range(i + 1, n))) / m[i][i]
    return x


def ridge(xs: list[list[float]], ys: list[float], lam: float) -> list[float]:
    """Ridge coefficients (no intercept) for y on x."""
    p = len(xs[0])
    xtx = [[sum(x[i] * x[j] for x in xs) + (lam if i == j else 0.0) for j in range(p)] for i in range(p)]
    xty = [sum(x[i] * y for x, y in zip(xs, ys)) for i in range(p)]
    return solve(xtx, xty)


@dataclass
class TotalsModel:
    k: float = 0.045  # how far a rating moves toward one game's surprise
    home_edge: float = 1.8  # points the home team gains over the visitor, split between the two sides
    regression: float = 0.35  # share of each rating that is lost between seasons
    league_alpha: float = 0.01  # speed of the league-average scoring estimate
    league_start: float = 44.0  # opening estimate of points per game, both teams together
    ridge_lambda: float = 60.0
    min_wx_games: int = 400  # no weather effect is applied until this many games have been seen
    offense: dict[str, float] = field(default_factory=dict)
    defense: dict[str, float] = field(default_factory=dict)
    league_total: float = 44.0
    beta: list[float] = field(default_factory=lambda: [0.0] * N_WX)
    _wx_rows: list[tuple[list[float], float]] = field(default_factory=list)
    _season: int | None = None
    _residuals: list[float] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.league_total = self.league_start

    def weather_effect(self, wx: dict | None) -> float:
        """Points added to the total by conditions (negative for wind, cold and rain)."""
        return sum(b * v for b, v in zip(self.beta, wx_vector(wx)))

    def sides(self, home: str, away: str, neutral: bool = False, extra: tuple[float, float] = (0.0, 0.0)) -> tuple[float, float]:
        """Projected home and away points before weather. `extra` is points each offense gains or loses
        from who is playing (see lineup.py)."""
        half = self.league_total / 2.0
        edge = 0.0 if neutral else self.home_edge / 2.0
        return (
            half + self.offense.get(home, 0.0) + self.defense.get(away, 0.0) + edge + extra[0],
            half + self.offense.get(away, 0.0) + self.defense.get(home, 0.0) - edge + extra[1],
        )

    def predict(self, home: str, away: str, wx: dict | None = None, neutral: bool = False,
                extra: tuple[float, float] = (0.0, 0.0)) -> dict:
        h, a = self.sides(home, away, neutral, extra)
        adj = self.weather_effect(wx)
        return {
            "home_points": h + adj / 2.0, "away_points": a + adj / 2.0,
            "total": h + a + adj, "weather": adj, "sd": self.sd(),
        }

    def sd(self) -> float:
        """How far totals land from the projection, from the games seen so far."""
        if len(self._residuals) < 200:
            return 13.2
        n = len(self._residuals)
        mean = sum(self._residuals) / n
        return max(SD_FLOOR, math.sqrt(sum((r - mean) ** 2 for r in self._residuals) / (n - 1)))

    def new_season(self) -> None:
        keep = 1.0 - self.regression
        for team in self.offense:
            self.offense[team] *= keep
        for team in self.defense:
            self.defense[team] *= keep
        self._refit()

    def _refit(self) -> None:
        if len(self._wx_rows) < self.min_wx_games:
            return
        xs = [x for x, _ in self._wx_rows]
        ys = [y for _, y in self._wx_rows]
        self.beta = ridge(xs, ys, self.ridge_lambda)

    def update(self, game: dict, wx: dict | None = None, extra: tuple[float, float] = (0.0, 0.0)) -> float:
        """Learn from a played game. Returns the miss: actual total minus the projection it had."""
        if self._season is not None and game["season"] != self._season:
            self.new_season()
        self._season = game["season"]
        home, away = game["home_team"], game["away_team"]
        h, a = self.sides(home, away, game["neutral"], extra)
        adj = self.weather_effect(wx)
        actual = game["home_score"] + game["away_score"]
        miss = actual - (h + a + adj)
        # Ratings learn from scoring with the weather taken out, so a rainy 13-10 doesn't sink an offense.
        eh = game["home_score"] - (h + adj / 2.0)
        ea = game["away_score"] - (a + adj / 2.0)
        self.offense[home] = self.offense.get(home, 0.0) + self.k * eh
        self.defense[away] = self.defense.get(away, 0.0) + self.k * eh
        self.offense[away] = self.offense.get(away, 0.0) + self.k * ea
        self.defense[home] = self.defense.get(home, 0.0) + self.k * ea
        self.league_total += self.league_alpha * (actual - self.league_total)
        # The weather fit is on the miss before any weather effect, so it can't chase its own tail.
        self._wx_rows.append((wx_vector(wx), actual - (h + a)))
        self._residuals.append(miss)
        return miss


def prob_over(line: float, total: float, sd: float) -> tuple[float, float]:
    """(P over, P under) for a line, treating points as whole numbers and dropping the push."""
    def cdf(x: float) -> float:
        return 0.5 * (1.0 + math.erf((x - total) / (sd * math.sqrt(2.0))))

    if float(line).is_integer():
        under, over = cdf(line - 0.5), 1.0 - cdf(line + 0.5)
        rest = under + over
        return over / rest, under / rest
    over = 1.0 - cdf(line)
    return over, 1.0 - over


def fair_line(total: float) -> float:
    """The model total rounded to the nearest half point, the way books post it."""
    return math.floor(total * 2.0 + 0.5) / 2.0


def train(games: list[dict], weather: dict[str, dict] | None = None, **params) -> TotalsModel:
    """Run the model through every completed game in order; returns it as of the last one."""
    model = TotalsModel(**params)
    weather = weather or {}
    for g in sorted(games, key=lambda g: (g["season"], g["week"], g["gameday"])):
        model.update(g, weather.get(g["game_id"]))
    return model


def walk_forward(games: list[dict], weather: dict[str, dict] | None = None, **params) -> list[dict]:
    """Project every game from what was known before it, then learn from it."""
    model = TotalsModel(**params)
    weather = weather or {}
    rows = []
    for g in sorted(games, key=lambda g: (g["season"], g["week"], g["gameday"])):
        wx = weather.get(g["game_id"])
        # Season rollover has to happen before the projection, not inside update().
        if model._season is not None and g["season"] != model._season:
            model.new_season()
            model._season = g["season"]
        pred = model.predict(g["home_team"], g["away_team"], wx, g["neutral"])
        rows.append({
            "game_id": g["game_id"], "season": g["season"], "week": g["week"],
            "projection": pred["total"], "weather": pred["weather"], "sd": pred["sd"],
            "actual": g["home_score"] + g["away_score"], "market": g.get("total_line"),
        })
        model.update(g, wx)
    return rows


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs)


def ols(xs: list[float], ys: list[float]) -> tuple[float, float, float]:
    """(intercept, slope, slope standard error) for y on a single x."""
    n = len(xs)
    mx, my = _mean(xs), _mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    intercept = my - slope * mx
    sse = sum((y - intercept - slope * x) ** 2 for x, y in zip(xs, ys))
    return intercept, slope, math.sqrt(sse / (n - 2) / sxx)


def backtest(rows: list[dict], eval_from: int = 2012, edge_points: tuple[float, ...] = (1.0, 2.0, 3.0)) -> dict:
    """Score the projections against what happened and against the closing total.

    Only games with a posted closing total count, so both predictors are scored on the same games.
    `value_added` regresses the actual total on the market total and on how far the model sits from
    it. A slope near zero says the model's disagreements with the market carry no information.
    """
    rows = [r for r in rows if r["season"] >= eval_from and r["market"] is not None]
    if not rows:
        return {"n_games": 0}
    model_err = [r["actual"] - r["projection"] for r in rows]
    market_err = [r["actual"] - r["market"] for r in rows]
    gap = [r["projection"] - r["market"] for r in rows]
    _, slope, se = ols(gap, [r["actual"] - r["market"] for r in rows])
    picks = []
    for pts in edge_points:
        wins = losses = 0
        for r, d in zip(rows, gap):
            if abs(d) < pts or r["actual"] == r["market"]:
                continue
            over = d > 0
            if (r["actual"] > r["market"]) == over:
                wins += 1
            else:
                losses += 1
        n = wins + losses
        picks.append({
            "min_gap": pts, "bets": n, "wins": wins,
            "hit_rate": wins / n if n else None,
            # At -110 a bettor needs 52.4% to break even.
            "roi_at_minus_110": (wins * (100 / 110) - losses) / n if n else None,
        })
    return {
        "n_games": len(rows), "first_season": rows[0]["season"], "last_season": rows[-1]["season"],
        "model": {"mae": _mean([abs(e) for e in model_err]), "bias": _mean(model_err), "rmse": math.sqrt(_mean([e * e for e in model_err]))},
        "market": {"mae": _mean([abs(e) for e in market_err]), "bias": _mean(market_err), "rmse": math.sqrt(_mean([e * e for e in market_err]))},
        "value_added": {"slope": slope, "stderr": se, "mean_abs_gap": _mean([abs(d) for d in gap])},
        "picks": picks,
    }
