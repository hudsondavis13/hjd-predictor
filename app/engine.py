"""The game model: Elo for who wins, a scoring model for the total, and a lineup model for who is playing.

One engine runs all three in step, game by game, so a backtest and the live app see exactly the same
numbers. Before each game it asks the lineup model how much the quarterback and the skill players on the
injury report change each offense. Elo gets that as rating points, the totals model as points. After the
game, both learn against the expectation that included those changes, so a backup quarterback's loss
doesn't drag a team's rating down the way it would without them.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import injuries as injuries_mod
from .elo import EloModel
from .lineup import Adjust, LineupModel, index_rows
from .totals import TotalsModel

ELO_PER_POINT = 25.0


@dataclass
class Prediction:
    home_win_prob: float
    margin: float  # expected home margin, points
    total: float
    weather: float
    sd: float
    adjust: Adjust
    home_points: float
    away_points: float


class Engine:
    def __init__(self, rows: list[dict] | None = None, injuries: dict | None = None, *,
                 lineup: bool = True, elo: EloModel | None = None, totals: TotalsModel | None = None,
                 lineup_model: LineupModel | None = None):
        self.elo = elo or EloModel()
        self.totals = totals or TotalsModel()
        self.lineup = lineup_model or LineupModel()
        if rows:
            self.lineup.index = index_rows(rows)
        self.injuries = injuries or {"status": {}, "out": {}, "posted": set()}
        self.use_lineup = lineup
        self._season: int | None = None

    # --- lineups --------------------------------------------------------------------------------------
    def _out(self, season: int, week: int, team: str) -> list:
        return self.injuries["out"].get((season, week, team), []) if injuries_mod.known(self.injuries, season, week) else []

    def adjust(self, g: dict, home_qb: str | None, away_qb: str | None) -> Adjust:
        if not self.use_lineup:
            return Adjust()
        s, w = g["season"], g["week"]
        return self.lineup.adjust(g["home_team"], g["away_team"], home_qb, away_qb,
                                  self._out(s, w, g["home_team"]), self._out(s, w, g["away_team"]))

    # --- predicting -----------------------------------------------------------------------------------
    def predict(self, g: dict, wx: dict | None = None, home_qb: str | None = None, away_qb: str | None = None,
                reliability: float = 1.0) -> Prediction:
        """Project a game from everything known before it. `home_qb` and `away_qb` default to the
        starters named on the game (past games) and may be passed for upcoming ones."""
        home_qb = home_qb if home_qb is not None else g.get("home_qb")
        away_qb = away_qb if away_qb is not None else g.get("away_qb")
        adj = self.adjust(g, home_qb, away_qb)
        h, a, n = g["home_team"], g["away_team"], g["neutral"]
        offset = ELO_PER_POINT * adj.margin
        p = self.elo.predict_home_win(h, a, n, offset)
        diff = self.elo.rating(h) - self.elo.rating(a) + offset + (0.0 if n else self.elo.home_advantage)
        t = self.totals.predict(h, a, wx, n, (adj.home, adj.away))
        weather = t["weather"] * reliability
        return Prediction(
            home_win_prob=p, margin=diff / ELO_PER_POINT,
            total=t["total"] - t["weather"] + weather, weather=weather, sd=t["sd"], adjust=adj,
            home_points=t["home_points"] - (t["weather"] - weather) / 2.0,
            away_points=t["away_points"] - (t["weather"] - weather) / 2.0,
        )

    # --- learning -------------------------------------------------------------------------------------
    def start_game(self, g: dict) -> None:
        """Roll every model into this game's season if it is a new one. Call before predicting."""
        if self._season is not None and g["season"] != self._season:
            self.elo.new_season()
            self.totals.new_season()
        self._season = g["season"]
        self.totals._season = g["season"]
        self.lineup.roll(g["season"])

    def learn(self, g: dict, wx: dict | None = None) -> None:
        """Learn from a played game, judged against the expectation that included who was playing."""
        adj = self.adjust(g, g.get("home_qb"), g.get("away_qb"))
        h, a, n = g["home_team"], g["away_team"], g["neutral"]
        s, w = g["season"], g["week"]
        if self.use_lineup and injuries_mod.known(self.injuries, s, w):
            qb_only = ELO_PER_POINT * (adj.home_qb - adj.away_qb)
            exp = (self.elo.rating(h) - self.elo.rating(a) + qb_only + (0.0 if n else self.elo.home_advantage)) / ELO_PER_POINT
            hm = self.lineup.missing(self._out(s, w, h))[0]
            am = self.lineup.missing(self._out(s, w, a))[0]
            self.lineup.record_skill_residual(hm, am, (g["home_score"] - g["away_score"]) - exp)
        self.elo.update(h, a, g["home_score"], g["away_score"], n, ELO_PER_POINT * adj.margin)
        self.totals.update(g, wx, (adj.home, adj.away))
        if self.use_lineup:
            self.lineup.observe(g)


def order(games: list[dict]) -> list[dict]:
    return sorted(games, key=lambda g: (g["season"], g["week"], g["gameday"]))


def train(games: list[dict], rows: list[dict] | None = None, injuries: dict | None = None,
          weather: dict[str, dict] | None = None, **kwargs) -> Engine:
    """Run the engine through every completed game; returns it as of the last one."""
    eng = Engine(rows, injuries, **kwargs)
    weather = weather or {}
    for g in order(games):
        eng.start_game(g)
        eng.learn(g, weather.get(g["game_id"]))
    return eng


def walk_forward(games: list[dict], rows: list[dict] | None = None, injuries: dict | None = None,
                 weather: dict[str, dict] | None = None, **kwargs) -> list[dict]:
    """Project every game from what was known before it, then learn from it."""
    eng = Engine(rows, injuries, **kwargs)
    weather = weather or {}
    out = []
    for g in order(games):
        eng.start_game(g)
        wx = weather.get(g["game_id"])
        p = eng.predict(g, wx)
        out.append({"game": g, "pred": p})
        eng.learn(g, wx)
    return out
