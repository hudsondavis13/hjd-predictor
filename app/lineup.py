"""Who is playing: the quarterback and the skill players a team is missing.

Elo and the totals model rate teams from results, so a team's rating reflects the quarterback it has had.
This module measures what changes when the starter is somebody else, in points for that team's offense.

Quarterback
    Each quarterback has a rating: his EPA per play (pass, sack and run plays), shrunk toward a below-average
    replacement until he has several hundred plays, and faded across seasons. A team also carries a baseline,
    a slow average of the quarterbacks who have started for it, which is the quarterback its rating already
    "knows". The adjustment is how much better or worse today's starter is than that baseline, scaled by
    plays per game and a pass-through factor (EPA is partly the offense around him). A backup starting for a
    star is a large negative; the same starter as always is zero.

Skill players
    Running backs, receivers and tight ends listed Out or Doubtful. Each is weighted by his recent
    scrimmage yards per game, and the points lost per 100 yards missing is learned each season from earlier
    seasons only.

Not covered: offensive and defensive linemen, defenders and kickers. The data gives no usable value for them.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

PLAYS_PER_GAME = 38.0
SKILL_POSITIONS = ("RB", "WR", "TE")
RECENT_GAMES = 5


@dataclass
class Adjust:
    """Points added to (or taken from) each team's own offense because of who is playing."""

    home_qb: float = 0.0
    away_qb: float = 0.0
    home_skill: float = 0.0
    away_skill: float = 0.0

    @property
    def home(self) -> float:
        return self.home_qb + self.home_skill

    @property
    def away(self) -> float:
        return self.away_qb + self.away_skill

    @property
    def margin(self) -> float:
        """Net points for the home side."""
        return self.home - self.away


def index_rows(rows: list[dict]) -> dict:
    """Group player-game rows into what the model learns from: quarterback plays and EPA, and scrimmage
    yards for running backs, receivers and tight ends, by game."""
    qb: dict[str, list] = defaultdict(list)
    skill: dict[str, list] = defaultdict(list)
    pos: dict[str, str] = {}
    names: dict[str, str] = {}
    for r in rows:
        pid = r["player_id"]
        pos[pid] = r["position"]
        names[pid] = r["player_display_name"]
        if r["position"] == "QB":
            plays = (r["attempts"] or 0) + (r["sacks_suffered"] or 0) + (r["carries"] or 0)
            if plays > 0:
                qb[r["game_id"]].append((pid, r["team"], plays, (r["passing_epa"] or 0) + (r["rushing_epa"] or 0)))
        elif r["position"] in SKILL_POSITIONS:
            skill[r["game_id"]].append((pid, (r["rushing_yards"] or 0) + (r["receiving_yards"] or 0)))
    return {"qb": qb, "skill": skill, "pos": pos, "names": names}


@dataclass
class LineupModel:
    qb_scale: float = 0.75  # share of a quarterback's EPA that shows up as his team's points
    prior_plays: float = 300.0  # plays of replacement-level evidence every quarterback starts with
    replacement: float = -0.10  # a new quarterback's EPA per play, below the league average
    baseline_rate: float = 0.15  # how fast a team's baseline follows its newest starter
    absolute: bool = True  # rate quarterbacks against the league average instead of against their team's usual one
    season_decay: float = 0.65  # share of a quarterback's evidence kept from one season to the next
    skill_lambda: float = 500.0
    skill_cap: float = 3.0  # most 100-yard units of missing production that count
    index: dict = field(default_factory=lambda: {"qb": {}, "skill": {}, "pos": {}, "names": {}})
    qb: dict[str, list[float]] = field(default_factory=dict)  # pid -> [plays, epa]
    league: list[float] = field(default_factory=lambda: [0.0, 0.0])
    baseline: dict[str, float] = field(default_factory=dict)
    recent: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    last_starter: dict[str, str] = field(default_factory=dict)
    season_plays: dict[tuple[str, str], float] = field(default_factory=lambda: defaultdict(float))  # (team, pid)
    skill_b: float = 0.0
    _xs: list[float] = field(default_factory=list)
    _ys: list[float] = field(default_factory=list)
    _season: int | None = None

    # --- quarterbacks -------------------------------------------------------------------------------
    def league_epa(self) -> float:
        return self.league[1] / self.league[0] if self.league[0] > 0 else 0.0

    def value(self, pid: str | None) -> float:
        """EPA per play above the league average, shrunk toward replacement."""
        mu = self.league_epa()
        plays, epa = self.qb.get(pid, (0.0, 0.0)) if pid else (0.0, 0.0)
        return (self.prior_plays * (mu + self.replacement) + epa) / (self.prior_plays + plays) - mu

    def qb_points(self, team: str, pid: str | None) -> float:
        v = self.value(pid)
        base = 0.0 if self.absolute else self.baseline.get(team, v)
        return self.qb_scale * PLAYS_PER_GAME * (v - base)

    # --- skill players ------------------------------------------------------------------------------
    def missing(self, out: list[tuple[str, str]]) -> tuple[float, list[dict]]:
        """100-yard units of recent production among players listed out, and who they are."""
        total, who = 0.0, []
        for pid, name in out:
            hist = self.recent.get(pid)
            if self.index["pos"].get(pid) in SKILL_POSITIONS and hist and len(hist) >= 3:
                yards = sum(hist[-RECENT_GAMES:]) / len(hist[-RECENT_GAMES:])
                total += yards / 100.0
                who.append({"player": name, "position": self.index["pos"][pid], "yards": round(yards, 1)})
        return min(total, self.skill_cap), sorted(who, key=lambda w: -w["yards"])

    def skill_points(self, missing: float) -> float:
        return -self.skill_b * missing

    # --- one game -----------------------------------------------------------------------------------
    def adjust(self, home: str, away: str, home_qb: str | None, away_qb: str | None,
               home_out: list | None = None, away_out: list | None = None) -> Adjust:
        return Adjust(
            home_qb=self.qb_points(home, home_qb), away_qb=self.qb_points(away, away_qb),
            home_skill=self.skill_points(self.missing(home_out or [])[0]),
            away_skill=self.skill_points(self.missing(away_out or [])[0]),
        )

    def record_skill_residual(self, home_missing: float, away_missing: float, margin_miss: float) -> None:
        """How far the home margin landed from the quarterback-only expectation, against the
        missing production on each side (positive when the away team was missing more)."""
        self._xs.append(away_missing - home_missing)
        self._ys.append(margin_miss)

    def new_season(self) -> None:
        for v in self.qb.values():
            v[0] *= self.season_decay
            v[1] *= self.season_decay
        for key in self.season_plays:
            self.season_plays[key] *= self.season_decay
        if self._xs:
            self.skill_b = sum(x * y for x, y in zip(self._xs, self._ys)) / (sum(x * x for x in self._xs) + self.skill_lambda)

    def roll(self, season: int) -> None:
        """Move into a season, fading last season's evidence the first time it is called for a new one."""
        if self._season is not None and season != self._season:
            self.new_season()
        self._season = season

    def observe(self, game: dict) -> None:
        """Learn from a played game: quarterbacks' plays and EPA, skill players' yards, team baselines."""
        self.roll(game["season"])
        gid = game["game_id"]
        starters = {game["home_team"]: game.get("home_qb"), game["away_team"]: game.get("away_qb")}
        values = {t: self.value(pid) for t, pid in starters.items()}
        for pid, team, plays, epa in self.index["qb"].get(gid, []):
            q = self.qb.setdefault(pid, [0.0, 0.0])
            q[0] += plays
            q[1] += epa
            self.league[0] += plays
            self.league[1] += epa
            self.season_plays[(team, pid)] += plays
        for pid, yards in self.index["skill"].get(gid, []):
            self.recent[pid].append(yards)
        for team, pid in starters.items():
            v = values[team]
            self.baseline[team] = (1 - self.baseline_rate) * self.baseline.get(team, v) + self.baseline_rate * v
            if pid:
                self.last_starter[team] = pid

    # --- games that haven't been played ---------------------------------------------------------------
    def resolve_starter(self, team: str, listed: str | None, status: dict, season: int, week: int) -> tuple[str | None, bool]:
        """The quarterback to expect for an upcoming game and whether he replaced the listed starter.

        The schedule file names a starter. If that player is ruled out or doubtful on this week's report,
        the team's other quarterback with the most plays this season takes over; with none, a replacement-level
        quarterback does (None)."""
        pid = listed or self.last_starter.get(team)
        if pid and status.get((season, week, pid)) in ("Out", "Doubtful", "IR"):
            backups = sorted(
                ((plays, p) for (t, p), plays in self.season_plays.items() if t == team and p != pid),
                reverse=True,
            )
            return (backups[0][1] if backups else None), True
        return pid, False
