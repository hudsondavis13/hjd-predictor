"""Player-prop projections and a leakage-free walk-forward backtest.

Source: nflverse weekly player stats (https://github.com/nflverse/nflverse-data, release
`stats_player`), downloaded by `scripts/fetch_data.py`. The free data has game results but
no historical prop lines, so this module does two honest things instead of one dishonest one:

1. It scores the projections themselves (MAE / RMSE) against simple baselines.
2. It scores the over/under probabilities against a *pseudo-line* set from each player's
   recent average. That tests whether the model knows something a naive average does not.
   It is not a comparison with a sportsbook, and nothing here claims it beats one.

Projection = recency-weighted average of the player's past games, shrunk toward the
position average when history is short, times an optional opponent factor. Everything is
computed from games strictly before the one being predicted.
"""

from __future__ import annotations

import csv
import math
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .odds import decimal_to_american
from .weather import wx_features

PLAYER_DIR = Path(__file__).resolve().parent.parent / "data" / "nflverse" / "player_stats"

# Franchise moves, so a defense keeps one history across relocations.
TEAM_ALIASES = {"OAK": "LV", "SD": "LAC", "STL": "LA", "LAR": "LA"}

HALF_LIFE_GAMES = 6.0  # recency weighting of a player's own games
PRIOR_GAMES = 2.0  # pseudo-games of position-average a new player starts with
OPP_HALF_LIFE = 8.0
OPP_PRIOR_GAMES = 4.0
OPP_CLIP = (0.8, 1.25)
MIN_HISTORY = 3  # prior games needed before we project at all
MIN_EVAL_HISTORY = 4
PRIOR_CV2 = 0.35  # starting squared coefficient of variation until enough games are scored
PRIOR_CV2_WEIGHT = 20
EFF_HALF_LIFE = 6.0  # games, for a team's trailing efficiency
EFF_PRIOR_PLAYS = {"run": 75.0, "pass": 105.0}  # about three games of plays pulled toward the league
EFF_SCALE = 0.1  # EPA per play that counts as one unit in the regression
EFF_RIDGE = 300.0
EFF_CLIP = (0.7, 1.4)
N_TEAM_FEATURES = 2  # own offense, opposing defense
N_FEATURES = 12  # plus wind, cold, rain, snap trend, teammates out, own status, QB out, pass catchers out, and two role interactions
F_WIND, F_COLD, F_WET, F_SNAP, F_ABSENT, F_STATUS, F_QB, F_PASS = 2, 3, 4, 5, 6, 7, 8, 9  # positions in the feature vector
F_PASS_ROLE, F_ABSENT_ROLE = 10, 11  # teammates out times his own usual role: bigger roles absorb more of what is missing
QB_CLIP = 1.5  # a starting quarterback's whole usual share is about one unit
PASS_CLIP = 3.0
PASS_POSITIONS = frozenset({"WR", "TE", "RB"})
ABSENT_SCALE = 0.5  # half a lineup spot's worth of snaps missing counts as one unit
ABSENT_CLIP = 2.0
SNAP_RECENT = 2  # games that count as "lately" for snap share
SNAP_MIN = 3  # games with snap data before the trend is used
SNAP_SCALE = 0.25  # a 25-point swing in snap share counts as one unit in the regression
SNAP_CLIP = 2.0
SNAP_DEADBAND = 0.05  # swings smaller than 5 points of snap share are noise (garbage time, one-play injuries)
MODEL_WEIGHT = 0.35  # weight on the model when a sportsbook line is known; the book has the news, the model has the numbers
LOW_CONFIDENCE_WEIGHT = 0.2  # ... when a role or injury adjustment moved the projection by a quarter or more
BIG_GAP = 0.35  # ... and when the model's median is this far from the line, which usually means news the model lacks
BIG_GAP_WEIGHT = 0.1
ABSENT_HISTORY = 0.4  # a backup's games with the starter out run about this much hotter per unit of absence
INFER_MIN_SHARE = 0.3  # a teammate with this usual snap share who is missing from a game counts as out
PARTIAL_BELOW = 0.5  # a regular who played under this share of his usual snaps left early or was limited
INFER_RECENT = 4  # ... if he played for the team within this many weeks, same season
ADVERSE_WIND = 15.0  # mph
ADVERSE_TEMP = 32.0  # F
WIND_BANDS = [("Calm, under 10 mph", 0, 10), ("Breezy, 10 to 15", 10, 15), ("Windy, 15 to 20", 15, 20), ("Very windy, 20+", 20, 1e9)]
RAIN_BANDS = [("Dry", 0, 0.25), ("Light rain, under 0.1 in", 0.25, 2.5), ("Steady rain, 0.1 to 0.3 in", 2.5, 7.5), ("Heavy rain, 0.3 in+", 7.5, 1e9)]
ADVERSE_PRECIP = 2.5  # mm over the game, a steady light rain or more


@dataclass(frozen=True)
class MarketSpec:
    name: str
    label: str
    stat: str
    positions: frozenset[str]
    usage: str  # column that says the player actually took part
    usage_min: float
    floor: float  # recent average below this would not get a posted line
    kind: str = "pass"  # which team efficiency drives it: "run" or "pass"
    weather: bool = True  # False where weather did not improve the backtest (rushing yards)
    snaps: bool = True  # False where snap share did not improve the backtest
    injuries: bool = True  # False where injury inputs did not improve the backtest
    role_split: bool = True  # False where giving bigger roles a bigger share of what is missing did not help
    absent_history: float = ABSENT_HISTORY  # how much hotter a fill-in's games run per unit of absence; 0 where cleaning did not help


MARKETS: dict[str, MarketSpec] = {
    m.name: m
    for m in [
        MarketSpec("passing_yards", "Passing yards", "passing_yards", frozenset({"QB"}), "attempts", 1, 150.0, role_split=False, absent_history=0.0),
        MarketSpec("rushing_yards", "Rushing yards", "rushing_yards", frozenset({"RB", "QB"}), "carries", 1, 30.0, "run", False, role_split=False),
        MarketSpec("receiving_yards", "Receiving yards", "receiving_yards", frozenset({"WR", "TE", "RB"}), "targets", 1, 25.0),
        MarketSpec("receptions", "Receptions", "receptions", frozenset({"WR", "TE", "RB"}), "targets", 1, 2.5, absent_history=0.0),
    ]
}

# Markets that are modeled with the same machinery but are not over/under yardage props (they have their own
# probability and board section), so they stay out of MARKETS and the pages built on it.
EXTRA_MARKETS: dict[str, MarketSpec] = {
    "touchdowns": MarketSpec(
        "touchdowns", "Anytime touchdown", "tds", frozenset({"QB", "RB", "WR", "TE"}), "touches", 1, 0.0,
        "pass", weather=False, role_split=True, absent_history=0.0,
    ),
}


def market_spec(name: str) -> MarketSpec:
    return MARKETS[name] if name in MARKETS else EXTRA_MARKETS[name]


# ---------------------------------------------------------------- data


def load_player_games(directory: Path | str = PLAYER_DIR) -> list[dict]:
    """Weekly player rows (regular season and playoffs), in chronological order."""
    needed = {
        "player_id", "player_display_name", "position", "season", "week", "season_type", "team",
        "opponent_team", "attempts", "carries", "targets", "passing_yards", "rushing_yards",
        "receiving_yards", "receptions", "rushing_epa", "passing_epa", "sacks_suffered", "game_id",
        "rushing_tds", "receiving_tds",
    }
    rows: list[dict] = []
    for path in sorted(Path(directory).glob("*.csv")):
        with open(path, newline="") as f:
            reader = csv.reader(f)
            header = next(reader)
            idx = {c: header.index(c) for c in needed if c in header}
            if len(idx) < len(needed):
                continue
            for r in reader:
                if r[idx["season_type"]] not in ("REG", "POST"):
                    continue
                rec = {c: r[i] for c, i in idx.items()}
                for c in (
                    "attempts", "carries", "targets", "passing_yards", "rushing_yards", "receiving_yards",
                    "receptions", "rushing_epa", "passing_epa", "sacks_suffered", "rushing_tds", "receiving_tds",
                ):
                    rec[c] = float(rec[c]) if rec[c] not in ("", "NA") else 0.0
                rec["tds"] = rec["rushing_tds"] + rec["receiving_tds"]  # an anytime-touchdown prop counts both
                rec["touches"] = rec["carries"] + rec["targets"]
                rec["season"] = int(rec["season"])
                rec["week"] = int(rec["week"])
                rec["team"] = TEAM_ALIASES.get(rec["team"], rec["team"])
                rec["opponent_team"] = TEAM_ALIASES.get(rec["opponent_team"], rec["opponent_team"])
                rows.append(rec)
    rows.sort(key=lambda r: (r["season"], r["week"]))
    return rows


# ---------------------------------------------------------------- distribution


def gamma_cdf(x: float, shape: float, scale: float) -> float:
    """CDF of a gamma distribution (regularized lower incomplete gamma), stdlib only."""
    if x <= 0:
        return 0.0
    a, z = shape, x / scale
    gln = math.lgamma(a)
    if z < a + 1:  # series
        term = total = 1.0 / a
        n = a
        for _ in range(500):
            n += 1
            term *= z / n
            total += term
            if abs(term) < abs(total) * 1e-12:
                break
        return min(1.0, total * math.exp(-z + a * math.log(z) - gln))
    # continued fraction (modified Lentz)
    tiny = 1e-300
    b = z + 1 - a
    c = 1 / tiny
    d = 1 / b
    h = d
    for i in range(1, 500):
        an = -i * (i - a)
        b += 2
        d = an * d + b
        d = tiny if abs(d) < tiny else d
        c = b + an / c
        c = tiny if abs(c) < tiny else c
        d = 1 / d
        delta = d * c
        h *= delta
        if abs(delta - 1) < 1e-12:
            break
    return max(0.0, 1.0 - math.exp(-z + a * math.log(z) - gln) * h)


def prob_over(line: float, mean: float, cv2: float) -> float:
    """P(stat > line) when the stat is gamma distributed with the given mean and squared CV."""
    if mean <= 0:
        return 0.0
    shape = 1.0 / cv2
    return 1.0 - gamma_cdf(line, shape, mean * cv2)


def gamma_median(mean: float, cv2: float) -> float:
    """Median of the gamma distribution with this mean and squared CV (bisection, stdlib only)."""
    if mean <= 0:
        return 0.0
    shape, scale = 1.0 / cv2, mean * cv2
    lo, hi = 0.0, mean * 2
    while gamma_cdf(hi, shape, scale) < 0.5:
        hi *= 2
    for _ in range(60):
        mid = (lo + hi) / 2
        if gamma_cdf(mid, shape, scale) < 0.5:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def fair_american(prob: float) -> int:
    prob = min(max(prob, 1e-6), 1 - 1e-6)
    return int(decimal_to_american(1.0 / prob))


# ---------------------------------------------------------------- projection state


def _weighted_mean(values: list[float], half_life: float) -> tuple[float, float]:
    """Return (sum of weight * value, sum of weight), newest value weighted 1."""
    n = len(values)
    num = den = 0.0
    for i, v in enumerate(values):
        w = 0.5 ** ((n - 1 - i) / half_life)
        num += w * v
        den += w
    return num, den


class TeamEfficiency:
    """Trailing EPA per play for every team's offense and defense, run and pass separately."""

    def __init__(self) -> None:
        # (team, side, kind) -> list of (plays, epa), oldest first; side is "off" or "def"
        self.games: dict[tuple[str, str, str], list[tuple[float, float]]] = defaultdict(list)
        self.league_plays = {"run": 0.0, "pass": 0.0}
        self.league_epa = {"run": 0.0, "pass": 0.0}

    def league_mean(self, kind: str) -> float:
        return self.league_epa[kind] / self.league_plays[kind] if self.league_plays[kind] else 0.0

    def rating(self, team: str, side: str, kind: str) -> float:
        """Shrunk trailing EPA per play minus the league average (positive = better for the offense)."""
        games = self.games[(team, side, kind)][-24:]
        n = len(games)
        w_plays = w_epa = 0.0
        for i, (plays, epa) in enumerate(games):
            w = 0.5 ** ((n - 1 - i) / EFF_HALF_LIFE)
            w_plays += w * plays
            w_epa += w * epa
        lg = self.league_mean(kind)
        prior = EFF_PRIOR_PLAYS[kind]
        return (prior * lg + w_epa) / (prior + w_plays) - lg

    def update_week(self, week_rows: list[dict]) -> None:
        off: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0.0])
        for r in week_rows:
            run = off[(r["team"], "run")]
            run[0] += r["carries"]
            run[1] += r["rushing_epa"]
            through = off[(r["team"], "pass")]
            through[0] += r["attempts"] + r["sacks_suffered"]
            through[1] += r["passing_epa"]
        # what each defense allowed is what its opponent's offense did that week
        opponent_of = {r["team"]: r["opponent_team"] for r in week_rows}
        for (team, kind), (plays, epa) in off.items():
            if plays <= 0:
                continue
            self.games[(team, "off", kind)].append((plays, epa))
            self.league_plays[kind] += plays
            self.league_epa[kind] += epa
            defense = opponent_of.get(team)
            if defense:
                self.games[(defense, "def", kind)].append((plays, epa))


@dataclass
class MarketState:
    spec: MarketSpec
    use_opponent: bool = True
    history: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    position_sum: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    position_n: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    opp_ratios: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    cv2_sum: float = 0.0
    cv2_n: int = 0
    efficiency: TeamEfficiency = field(default_factory=TeamEfficiency)
    snap_pct: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))  # offensive snap share per game
    team_of: dict[str, str] = field(default_factory=dict)  # latest team and position per player
    pos_of: dict[str, str] = field(default_factory=dict)
    name_of: dict[str, str] = field(default_factory=dict)
    last_seen: dict[str, tuple[int, int]] = field(default_factory=dict)  # (season, week index) he last played
    clock: int = 0  # weeks replayed so far
    players_by_team: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    _missing_cache: dict = field(default_factory=dict, repr=False)
    missing_last: dict[str, list[dict]] = field(default_factory=dict)  # per team, regulars who missed its latest game
    # ridge regression of (actual / projection - 1) on [own offense, opposing defense, wind, cold, rain, snap trend]
    xtx: list[list[float]] = field(default_factory=lambda: [[0.0] * N_FEATURES for _ in range(N_FEATURES)])
    xty: list[float] = field(default_factory=lambda: [0.0] * N_FEATURES)
    _betas: dict = field(default_factory=dict, repr=False)

    def position_mean(self, position: str) -> float:
        n = self.position_n[position]
        return self.position_sum[position] / n if n else self.spec.floor

    def player_mean(self, player_id: str, position: str) -> float | None:
        hist = self.history[player_id]
        if len(hist) < MIN_HISTORY:
            return None
        num, den = _weighted_mean(hist, HALF_LIFE_GAMES)
        prior = self.position_mean(position)
        return (PRIOR_GAMES * prior + num) / (PRIOR_GAMES + den)

    def opponent_factor(self, defense: str) -> float:
        ratios = self.opp_ratios[defense][-24:]
        num, den = _weighted_mean(ratios, OPP_HALF_LIFE)
        factor = (OPP_PRIOR_GAMES * 1.0 + num) / (OPP_PRIOR_GAMES + den)
        return min(max(factor, OPP_CLIP[0]), OPP_CLIP[1])

    def project(self, player_id: str, position: str, defense: str | None) -> tuple[float, float] | None:
        """(projection with opponent adjustment if enabled, projection without) or None."""
        base = self.player_mean(player_id, position)
        if base is None:
            return None
        if self.use_opponent and defense:
            return base * self.opponent_factor(defense), base
        return base, base

    # --- team efficiency and weather
    def snap_trend(self, player_id: str) -> float:
        """How his snap share lately compares with his usual, in 25-point units (0 until enough games)."""
        hist = self.snap_pct.get(player_id)
        if not hist or len(hist) < SNAP_MIN:
            return 0.0
        num, den = _weighted_mean(hist, HALF_LIFE_GAMES)
        delta = sum(hist[-SNAP_RECENT:]) / len(hist[-SNAP_RECENT:]) - num / den
        delta = math.copysign(max(abs(delta) - SNAP_DEADBAND, 0.0), delta)  # only the part beyond the dead zone counts
        return min(max(delta / SNAP_SCALE, -SNAP_CLIP), SNAP_CLIP)

    def usual_share(self, player_id: str) -> float | None:
        hist = self.snap_pct.get(player_id)
        if not hist or len(hist) < SNAP_MIN:
            return None
        num, den = _weighted_mean(hist, HALF_LIFE_GAMES)
        return num / den

    def absence(
        self, player_id: str, team: str, position: str, season: int, week: int, injuries: dict | None,
        played: set[str] | None = None, shares: dict[str, float] | None = None,
    ) -> tuple[float, list[dict]]:
        """Teammates at his position who are out: (units of missing usual snap share, who).

        Listed Out or Doubtful counts. When `played` (everyone who appeared for his team that game) is
        given, a regular who simply wasn't there counts too, which catches absences the report missed.
        """
        total, who, seen = 0.0, [], set()
        if injuries:
            for gsis, name in injuries["out"].get((season, week, team), []):
                if gsis == player_id or self.team_of.get(gsis) != team or self.pos_of.get(gsis) != position:
                    continue
                share = self.usual_share(gsis)
                if share:
                    seen.add(gsis)
                    total += share
                    who.append({"name": name, "usual_snap_share": share, "status": injuries["status"].get((season, week, gsis))})
        if played is not None and injuries:  # inference rides on having injury data at all
            for gsis in self.regulars_missing(team, position, season, played):
                if gsis == player_id or gsis in seen:
                    continue
                share = self.usual_share(gsis)
                total += share
                who.append({"name": self.name_of.get(gsis, gsis), "usual_snap_share": share, "status": "Missed"})
            if shares:  # a regular who started but left early or was limited: the snaps he lost went to someone else
                for gsis, lost in self.partial_games(team, season, played, shares):
                    if gsis == player_id or gsis in seen or self.pos_of.get(gsis) != position or any(w["name"] == self.name_of.get(gsis) for w in who):
                        continue
                    total += lost
                    who.append({"name": self.name_of.get(gsis, gsis), "usual_snap_share": lost, "status": "Left early"})
        return min(total / ABSENT_SCALE, ABSENT_CLIP), who

    def partial_games(self, team: str, season: int, played: set[str], shares: dict[str, float]) -> list[tuple[str, float]]:
        """Regulars who played well under their usual snap share in this game, with the share they lost."""
        key = ("partial", team, season, self.clock, len(played))
        cached = self._missing_cache.get(key)
        if cached is None:
            cached = []
            for gsis in self.players_by_team.get(team, ()):
                if gsis not in played or gsis not in shares:
                    continue
                usual = self.usual_share(gsis)
                if usual and usual >= INFER_MIN_SHARE and shares[gsis] < PARTIAL_BELOW * usual:
                    cached.append((gsis, usual - shares[gsis]))
            self._missing_cache[key] = cached
        return cached

    def regulars_missing(self, team: str, position: str | None, season: int, played: set[str]) -> list[str]:
        """Players with a real role who played for `team` lately but are not in `played`.

        The scan is per team and week, so it is computed once and filtered by position after."""
        key = (team, season, self.clock, len(played))
        cached = self._missing_cache.get(key)
        if cached is None:
            cached = []
            for gsis in self.players_by_team.get(team, ()):
                if gsis in played:
                    continue
                seen = self.last_seen.get(gsis)
                if not seen or seen[0] != season or self.clock - seen[1] > INFER_RECENT:
                    continue
                share = self.usual_share(gsis)
                if share and share >= INFER_MIN_SHARE:
                    cached.append(gsis)
            if len(self._missing_cache) > 200:
                self._missing_cache.clear()
            self._missing_cache[key] = cached
        return [g for g in cached if position is None or self.pos_of.get(g) == position]

    def role(self, player_id: str) -> float:
        """His usual snap share against a typical starter's, from -1 (a bit player) to +1 (an every-down player)."""
        share = self.usual_share(player_id)
        return 0.0 if share is None else min(max(share / 0.5 - 1.0, -1.0), 1.0)

    def related_out(
        self, player_id: str, team: str, position: str, season: int, week: int, injuries: dict | None
    ) -> tuple[float, list[dict], float, list[dict]]:
        """The passing game around him: (QB units out, who, pass-catcher units out, who).

        A quarterback out matters to everyone but quarterbacks. Receivers, tight ends and backs out
        matter to the other positions in that group, and to the quarterback; same-position absences
        are handled by `absence`.
        """
        if not injuries:
            return 0.0, [], 0.0, []
        qb_total = pass_total = 0.0
        qb_who: list[dict] = []
        pass_who: list[dict] = []
        for gsis, name in injuries["out"].get((season, week, team), []):
            if gsis == player_id or self.team_of.get(gsis) != team:
                continue
            their = self.pos_of.get(gsis)
            share = self.usual_share(gsis)
            if not share:
                continue
            entry = {"name": name, "usual_snap_share": share, "status": injuries["status"].get((season, week, gsis)), "position": their}
            if their == "QB" and position != "QB":
                qb_total += share
                qb_who.append(entry)
            elif their in PASS_POSITIONS and their != position:
                pass_total += share
                pass_who.append(entry)
        return min(qb_total, QB_CLIP), qb_who, min(pass_total / ABSENT_SCALE, PASS_CLIP), pass_who

    def features(
        self, team: str, defense: str | None, wx: dict | None = None, trend: float = 0.0,
        absent: float = 0.0, status: float = 0.0, qb: float = 0.0, passout: float = 0.0, role: float = 0.0,
    ) -> tuple[float, ...]:
        kind = self.spec.kind
        own = self.efficiency.rating(team, "off", kind) / EFF_SCALE
        # a defense that allows more EPA per play is a better matchup, so the sign is already "good for us"
        against = self.efficiency.rating(defense, "def", kind) / EFF_SCALE if defense else 0.0
        wind, cold, wet = wx_features(wx)
        return own, against, wind, cold, wet, trend, absent, status, qb, passout, passout * role, absent * role

    def active(
        self, weather: bool | None = None, snaps: bool | None = None, injuries: bool | None = None
    ) -> tuple[int, ...]:
        """Which features are switched on for this market (None means the market's own setting)."""
        use_weather = self.spec.weather if weather is None else weather
        use_snaps = self.spec.snaps if snaps is None else snaps
        idx = [0, 1]
        if use_weather:
            idx += [F_WIND, F_COLD, F_WET]
        if use_snaps:
            idx.append(F_SNAP)
        if self.spec.injuries if injuries is None else injuries:
            idx += [F_ABSENT, F_STATUS, F_QB, F_PASS] + ([F_PASS_ROLE, F_ABSENT_ROLE] if self.spec.role_split else [])
        return tuple(idx)

    def efficiency_betas(self, which: int | tuple[int, ...] = N_TEAM_FEATURES) -> tuple[float, ...]:
        """Ridge weights for a subset of the features (an int k means the first k), in the order given."""
        idx = tuple(range(which)) if isinstance(which, int) else tuple(which)
        cached = self._betas.get(idx)
        if cached is not None:
            return cached
        k = len(idx)
        a = [[self.xtx[i][j] + (EFF_RIDGE if i == j else 0.0) for j in idx] + [self.xty[i]] for i in idx]
        for col in range(k):  # Gaussian elimination with partial pivoting
            pivot = max(range(col, k), key=lambda r: abs(a[r][col]))
            a[col], a[pivot] = a[pivot], a[col]
            for r in range(k):
                if r != col:
                    f = a[r][col] / a[col][col]
                    a[r] = [x - f * y for x, y in zip(a[r], a[col])]
        betas = tuple(a[i][k] / a[i][i] for i in range(k))
        self._betas[idx] = betas  # the weights only change when learn_efficiency runs
        return betas

    def efficiency_factor(
        self, team: str, defense: str | None, wx: dict | None = None, weather: bool | None = None,
        snaps: bool | None = None, trend: float = 0.0, injuries: bool | None = None, absent: float = 0.0,
        status: float = 0.0, qb: float = 0.0, passout: float = 0.0, role: float = 0.0,
    ) -> float:
        """Multiplier on the projection. Weather and snaps count only where the market uses them, unless overridden."""
        x = self.features(team, defense, wx, trend, absent, status, qb, passout, role)
        idx = self.active(weather, snaps, injuries)
        b = self.efficiency_betas(idx)
        factor = 1.0 + sum(bi * x[i] for bi, i in zip(b, idx))
        return min(max(factor, EFF_CLIP[0]), EFF_CLIP[1])

    def weather_only_factor(self, wx: dict | None) -> float:
        """How much this game's weather moved results, from the weights learned so far (1.0 = none)."""
        wind, cold, wet = wx_features(wx)
        idx = self.active(True)
        b = dict(zip(idx, self.efficiency_betas(idx)))
        return min(max(1.0 + b[F_WIND] * wind + b[F_COLD] * cold + b[F_WET] * wet, 0.75), 1.25)

    def learn_efficiency(self, x: tuple[float, ...], base: float, value: float) -> None:
        if base <= 0:
            return
        x = tuple(x) + (0.0,) * (N_FEATURES - len(x))
        y = min(max(value / base - 1.0, -1.0), 2.0)
        self._betas.clear()
        for i in range(N_FEATURES):
            self.xty[i] += x[i] * y
            for j in range(N_FEATURES):
                self.xtx[i][j] += x[i] * x[j]

    @property
    def cv2(self) -> float:
        return (PRIOR_CV2 * PRIOR_CV2_WEIGHT + self.cv2_sum) / (PRIOR_CV2_WEIGHT + self.cv2_n)

    def learn(self, row: dict, value: float, base: float | None) -> None:
        pid = row["player_id"]
        if base and base > 0:
            self.opp_ratios[row["opponent_team"]].append(min(value / base, 3.0))
        self.history[pid].append(value)
        self.position_sum[row["position"]] += value
        self.position_n[row["position"]] += 1

    def score_cv2(self, mean: float, value: float) -> None:
        if mean > 0:
            self.cv2_sum += ((value - mean) / mean) ** 2
            self.cv2_n += 1


# ---------------------------------------------------------------- backtest


def _qualifies(spec: MarketSpec, row: dict) -> bool:
    """Games that describe a player's normal role; these feed the projection history."""
    return row["position"] in spec.positions and row[spec.usage] >= spec.usage_min


def _appeared(spec: MarketSpec, row: dict) -> bool:
    """Any appearance at all. Scoring includes games cut short, because a bettor can't know."""
    return row["position"] in spec.positions and row[spec.usage] >= 1


def _pseudo_line(recent: list[float]) -> float:
    """Half-point line at the median of recent games, close to how books centre a prop."""
    ordered = sorted(recent)
    n = len(ordered)
    median = ordered[n // 2] if n % 2 else (ordered[n // 2 - 1] + ordered[n // 2]) / 2
    return math.floor(median) + 0.5


def _mae(pairs: list[tuple[float, float]]) -> float:
    return sum(abs(a - p) for p, a in pairs) / len(pairs)


def _rmse(pairs: list[tuple[float, float]]) -> float:
    return math.sqrt(sum((a - p) ** 2 for p, a in pairs) / len(pairs))


def _weeks(rows: list[dict]):
    i = 0
    while i < len(rows):
        j = i
        key = (rows[i]["season"], rows[i]["week"])
        while j < len(rows) and (rows[j]["season"], rows[j]["week"]) == key:
            j += 1
        yield rows[i:j]
        i = j


def replay(
    rows: list[dict], market: str, eval_from: int = 2008, weather: dict[str, dict] | None = None,
    snaps: dict[tuple[str, str], float] | None = None, injuries: dict | None = None,
) -> tuple[MarketState, list[dict]]:
    """Walk every week in order. Predict first, then learn, so nothing sees its own outcome.

    `weather` maps game_id to the conditions at that game (roof, temp, wind, precip). `snaps` maps
    (game_id, player_id) to his offensive snap share in that game. Without either, those inputs are
    zero and the model reduces to what is left.

    Returns the final state (for live projections) and one record per scored player-game.
    """
    spec = market_spec(market)
    state = MarketState(spec, use_opponent=True)  # tracks every variant; only "model" drives p_over
    last5: dict[str, list[float]] = defaultdict(list)
    by_season: dict[tuple[str, int], list[float]] = defaultdict(list)
    out: list[dict] = []
    snaps_by_game: dict[str, set[str]] = defaultdict(set)
    for gid, pid2 in snaps or ():
        snaps_by_game[gid].add(pid2)

    for week in _weeks(rows):
        pending = []
        played: dict[str, set[str]] = defaultdict(set)
        shares_of: dict[str, dict[str, float]] = defaultdict(dict)
        for r in week:
            played[r["team"]].add(r["player_id"])
            if snaps:  # snap counts show who played even with no stats
                played[r["team"]] |= snaps_by_game.get(r.get("game_id"), set())
                for pid2 in snaps_by_game.get(r.get("game_id"), ()):
                    shares_of[r["team"]][pid2] = snaps[(r.get("game_id"), pid2)]
        for r in week:
            if not _appeared(spec, r):
                continue
            pid = r["player_id"]
            value = r[spec.stat]
            proj = state.project(pid, r["position"], r["opponent_team"])
            recent = last5[pid][-5:]
            eligible = (
                proj is not None
                and r["season_type"] == "REG"
                and len(state.history[pid]) >= MIN_EVAL_HISTORY
                and sum(recent) / len(recent) >= spec.floor
            )
            wx = weather.get(r.get("game_id")) if weather else None
            trend = state.snap_trend(pid) if snaps else 0.0
            # before the game only the report is known; who actually played is used afterwards, to clean his history
            absent, who = state.absence(pid, r["team"], r["position"], r["season"], r["week"], injuries)
            status = 1.0 if injuries and injuries["status"].get((r["season"], r["week"], pid)) in ("Questionable", "Doubtful") else 0.0
            qb_out, _, pass_out, _ = state.related_out(pid, r["team"], r["position"], r["season"], r["week"], injuries)
            role = state.role(pid) if snaps else 0.0
            x = state.features(r["team"], r["opponent_team"], wx, trend, absent, status, qb_out, pass_out, role) if eligible else None
            if eligible and r["season"] >= eval_from:
                mu_opp, mu_base = proj  # mu_base: player history only, mu_opp: opponent-ratio ablation
                naive = sum(recent) / len(recent)
                this_season = by_season[(pid, r["season"])]
                season_avg = sum(this_season) / len(this_season) if this_season else naive
                line = _pseudo_line(last5[pid][-8:])
                cv2 = state.cv2
                inj = {"absent": absent, "status": status, "qb": qb_out, "passout": pass_out, "role": role}
                mu_team = mu_base * state.efficiency_factor(r["team"], r["opponent_team"], wx, weather=False, trend=trend, **inj)
                mu_nosnap = mu_base * state.efficiency_factor(r["team"], r["opponent_team"], wx, snaps=False, **inj)
                mu_noinj = mu_base * state.efficiency_factor(r["team"], r["opponent_team"], wx, trend=trend, injuries=False)
                mu = mu_base * state.efficiency_factor(r["team"], r["opponent_team"], wx, trend=trend, **inj)  # headline model
                wind, temp, precip = (wx or {}).get("wind"), (wx or {}).get("temp"), (wx or {}).get("precip")
                outdoors = bool(wx) and wx.get("roof") not in ("dome", "closed")
                adverse = outdoors and (
                    (wind or 0) >= ADVERSE_WIND
                    or (temp is not None and temp <= ADVERSE_TEMP)
                    or (precip or 0) >= ADVERSE_PRECIP
                )
                out.append(
                    {
                        "season": r["season"], "week": r["week"], "player": r["player_display_name"],
                        "team": r["team"], "opponent": r["opponent_team"], "actual": value,
                        "projection": mu, "projection_team": mu_team, "projection_base": mu_base,
                        "projection_opp": mu_opp, "adverse_weather": adverse, "outdoors": outdoors, "snap_trend": trend, "projection_no_snap": mu_nosnap, "absent": absent, "own_status": status, "qb_out": qb_out, "pass_out": pass_out,
                        "projection_no_injury": mu_noinj, "wind": wind, "temp": temp, "precip": precip,
                        "last5": naive, "season_avg": season_avg,
                        "position_mean": state.position_mean(r["position"]), "line": line,
                        "p_over": prob_over(line, mu, cv2), "p_over_no_snap": prob_over(line, mu_nosnap, cv2), "p_over_no_injury": prob_over(line, mu_noinj, cv2), "p_over_team": prob_over(line, mu_team, cv2),
                        "p_over_base": prob_over(line, mu_base, cv2),
                        "went_over": value > line,
                        "p_any": 1.0 - math.exp(-mu), "p_any_base": 1.0 - math.exp(-mu_base), "went_any": value >= 1,
                    }
                )
                state.score_cv2(mu, value)
            pending.append((r, value, proj[1] if proj else None, x))
        for r, value, base, x in pending:  # learn only after the whole week is predicted
            if x is not None and base is not None:
                state.learn_efficiency(x, base, value)
            if _qualifies(spec, r):
                clean = value
                if spec.weather and weather:
                    clean = value / state.weather_only_factor(weather.get(r.get("game_id")))
                if spec.injuries:  # a backup's numbers while the starter was out are not his normal
                    units, _ = state.absence(r["player_id"], r["team"], r["position"], r["season"], r["week"], injuries, played[r["team"]], shares_of[r["team"]])
                    clean /= 1.0 + spec.absent_history * units
                state.learn(r, clean, base)
                last5[r["player_id"]].append(value)
                by_season[(r["player_id"], r["season"])].append(value)
        units_by_row = {}
        if snaps:
            for r in week:
                units_by_row[id(r)] = state.absence(r["player_id"], r["team"], r["position"], r["season"], r["week"], injuries, played[r["team"]], shares_of[r["team"]])[0] if spec.injuries else 0.0
        state.clock += 1
        for r in week:  # who is on which team, and how much each player plays, for every position
            old_team = state.team_of.get(r["player_id"])
            if old_team and old_team != r["team"]:
                state.players_by_team[old_team].discard(r["player_id"])
            state.players_by_team[r["team"]].add(r["player_id"])
            state.team_of[r["player_id"]] = r["team"]
            state.pos_of[r["player_id"]] = r["position"]
            state.name_of[r["player_id"]] = r["player_display_name"]
            state.last_seen[r["player_id"]] = (r["season"], state.clock)
            if snaps:
                share = snaps.get((r.get("game_id"), r["player_id"]))
                if share is not None:  # a share earned while the starter was out says little about his usual role
                    state.snap_pct[r["player_id"]].append(share / (1.0 + spec.absent_history * units_by_row[id(r)]))
        state.missing_last = {}
        for team, ids in played.items():
            miss = []
            for gsis in state.regulars_missing(team, None, week[0]["season"], ids):
                miss.append({"name": state.name_of.get(gsis, gsis), "position": state.pos_of.get(gsis), "usual_snap_share": state.usual_share(gsis)})
            state.missing_last[team] = miss
        state.efficiency.update_week(week)
    return state, out


def walk_forward_market(
    rows: list[dict], market: str, eval_from: int = 2008, weather: dict[str, dict] | None = None,
    snaps: dict[tuple[str, str], float] | None = None, injuries: dict | None = None,
) -> list[dict]:
    return replay(rows, market, eval_from, weather, snaps, injuries)[1]


def _brier(ps: list[float], ys: list[bool]) -> float:
    return sum((p - y) ** 2 for p, y in zip(ps, ys)) / len(ps)


def _log_loss(ps: list[float], ys: list[bool]) -> float:
    eps = 1e-6
    return -sum(math.log(min(max(p if y else 1 - p, eps), 1 - eps)) for p, y in zip(ps, ys)) / len(ps)


def calibration(records: list[dict], bins: int = 10) -> list[dict]:
    buckets: dict[int, list[dict]] = defaultdict(list)
    for r in records:
        buckets[min(int(r["p_over"] * bins), bins - 1)].append(r)
    table = []
    for b in sorted(buckets):
        rs = buckets[b]
        table.append(
            {
                "bin": f"{b / bins:.0%}-{(b + 1) / bins:.0%}",
                "n": len(rs),
                "mean_predicted": sum(r["p_over"] for r in rs) / len(rs),
                "observed_rate": sum(r["went_over"] for r in rs) / len(rs),
            }
        )
    return table


def summarize_market(records: list[dict]) -> dict:
    """Metrics for one market's walk-forward records."""
    n = len(records)
    if n == 0:
        return {"n": 0}
    predictors = {
        "model": "projection", "model_no_weather": "projection_team", "model_player_only": "projection_base",
        "model_with_opponent": "projection_opp", "model_no_snap": "projection_no_snap", "model_no_injury": "projection_no_injury", "last5": "last5",
        "season_avg": "season_avg", "position_mean": "position_mean",
    }
    errors = {
        name: {
            "mae": _mae([(r[col], r["actual"]) for r in records]),
            "rmse": _rmse([(r[col], r["actual"]) for r in records]),
        }
        for name, col in predictors.items()
    }
    ps = [r["p_over"] for r in records]
    ys = [r["went_over"] for r in records]
    rate = sum(ys) / n
    # Benchmark: always predict the sample over-rate. A coin flip would be the wrong yardstick,
    # because stats are skewed and a half-point line near the median goes over less than half the time.
    brier_const = rate * (1 - rate)
    ll_const = -(rate * math.log(rate) + (1 - rate) * math.log(1 - rate)) if 0 < rate < 1 else 0.0
    brier = _brier(ps, ys)
    base_ps = [r["p_over_base"] for r in records]
    team_ps = [r["p_over_team"] for r in records]
    adverse = [r for r in records if r["adverse_weather"]]
    def bands(key: str, spec: list) -> list[dict]:
        out_bands = []
        usable = [r for r in records if r.get("outdoors") and r.get(key) is not None]
        for label, lo, hi in spec:
            grp = [r for r in usable if lo <= r[key] < hi]
            if not grp:
                continue
            out_bands.append(
                {
                    "label": label, "n": len(grp),
                    "bias_without": sum(r["actual"] - r["projection_team"] for r in grp) / len(grp),
                    "bias_with": sum(r["actual"] - r["projection"] for r in grp) / len(grp),
                    "mae_without": _mae([(r["projection_team"], r["actual"]) for r in grp]),
                    "mae_with": _mae([(r["projection"], r["actual"]) for r in grp]),
                }
            )
        return out_bands

    SNAP_BANDS = [
        ("Role shrinking, snap share down 10+ points", -1e9, -0.2),
        ("Steady", -0.2, 0.2),
        ("Role growing, snap share up 10+ points", 0.2, 1e9),
    ]
    snap_bands = []
    snapped = [r for r in records if r.get("snap_trend")]
    for label, lo, hi in SNAP_BANDS:
        grp = [r for r in snapped if lo <= r["snap_trend"] < hi]
        if grp:
            snap_bands.append(
                {
                    "label": label, "n": len(grp),
                    "bias_without": sum(r["actual"] - r["projection_no_snap"] for r in grp) / len(grp),
                    "bias_with": sum(r["actual"] - r["projection"] for r in grp) / len(grp),
                    "mae_without": _mae([(r["projection_no_snap"], r["actual"]) for r in grp]),
                    "mae_with": _mae([(r["projection"], r["actual"]) for r in grp]),
                }
            )
    snap_impact = {"n": len(snapped), "share": len(snapped) / n, "bands": snap_bands}

    INJURY_BANDS = [
        ("No relevant injuries", lambda r: not (r["absent"] or r["own_status"] or r["qb_out"] or r["pass_out"])),
        ("A part-timer is out at his position", lambda r: 0 < r["absent"] < 1),
        ("A starter is out at his position", lambda r: r["absent"] >= 1),
        ("His quarterback is out", lambda r: r["qb_out"] > 0),
        ("A receiver, tight end or back is out", lambda r: r["pass_out"] > 0),
        ("He is listed questionable", lambda r: r["own_status"] > 0),
    ]
    injury_bands = []
    for label, test in INJURY_BANDS:
        grp = [r for r in records if test(r)]
        if grp:
            injury_bands.append(
                {
                    "label": label, "n": len(grp),
                    "bias_without": sum(r["actual"] - r["projection_no_injury"] for r in grp) / len(grp),
                    "bias_with": sum(r["actual"] - r["projection"] for r in grp) / len(grp),
                    "mae_without": _mae([(r["projection_no_injury"], r["actual"]) for r in grp]),
                    "mae_with": _mae([(r["projection"], r["actual"]) for r in grp]),
                }
            )
    flagged = [r for r in records if r["absent"] > 0 or r["own_status"] > 0 or r["qb_out"] > 0 or r["pass_out"] > 0]
    injury_impact = {"n": len(flagged), "share": len(flagged) / n, "bands": injury_bands}

    weather_impact = {
        "wind_bands": bands("wind", WIND_BANDS),
        "rain_bands": bands("precip", RAIN_BANDS),
        "adverse_n": len(adverse),
        "adverse_share": len(adverse) / n,
        "adverse_mae_with": _mae([(r["projection"], r["actual"]) for r in adverse]) if adverse else None,
        "adverse_mae_without": _mae([(r["projection_team"], r["actual"]) for r in adverse]) if adverse else None,
        "adverse_bias_without": sum(r["actual"] - r["projection_team"] for r in adverse) / len(adverse) if adverse else None,
    }
    return {
        "n": n,
        "first_season": min(r["season"] for r in records),
        "last_season": max(r["season"] for r in records),
        "errors": errors,
        "bias": sum(r["actual"] - r["projection"] for r in records) / n,
        "over_rate": rate,
        "brier": brier,
        "weather_impact": weather_impact,
        "snap_impact": snap_impact,
        "injury_impact": injury_impact,
        "brier_no_injury": _brier([r["p_over_no_injury"] for r in records], ys),
        "brier_no_snap": _brier([r["p_over_no_snap"] for r in records], ys),
        "brier_no_weather": _brier(team_ps, ys),
        "log_loss_no_weather": _log_loss(team_ps, ys),
        "brier_player_only": _brier(base_ps, ys),
        "log_loss_player_only": _log_loss(base_ps, ys),
        "brier_constant": brier_const,
        "brier_skill": 1 - brier / brier_const if brier_const else 0.0,
        "log_loss": _log_loss(ps, ys),
        "log_loss_constant": ll_const,
        "calibration": calibration(records),
    }


def backtest_all(
    rows: list[dict], eval_from: int = 2008, weather: dict[str, dict] | None = None,
    snaps: dict[tuple[str, str], float] | None = None, injuries: dict | None = None,
) -> dict[str, dict]:
    return {name: summarize_market(replay(rows, name, eval_from, weather, snaps, injuries)[1]) for name in MARKETS}


# ---------------------------------------------------------------- live projection


def train_state(
    rows: list[dict], market: str, weather: dict[str, dict] | None = None,
    snaps: dict[tuple[str, str], float] | None = None, injuries: dict | None = None,
) -> MarketState:
    """Replay all history so the state reflects every game played so far."""
    return replay(rows, market, weather=weather, snaps=snaps, injuries=injuries)[0]


def forecast_reliability(lead_days: float | None) -> float:
    """How much of the learned weather effect to apply to a forecast, by how far away the game is.

    The backtest used the weather that actually happened. A forecast is noisier, most of all for
    rain and several days out, and a noisy input should count for less. This is a cautious
    assumption (full weight within a day, half weight from five days out), not a measured value.
    """
    if lead_days is None or lead_days <= 1:
        return 1.0
    return max(0.5, 1.0 - 0.125 * (lead_days - 1))


def blend_weight(out: dict, line: float | None = None) -> float:
    """How much of the model to keep when a sportsbook line is known. Less where a role or injury adjustment
    did a lot of the work, and least where the model and the book are far apart, because that is where the
    model is most likely to be missing news."""
    if line and out.get("median") and abs(out["median"] / line - 1.0) >= BIG_GAP:
        return BIG_GAP_WEIGHT
    moved = max(abs(out.get("injury_factor", 1.0) - 1.0), abs(out.get("snap_factor", 1.0) - 1.0))
    return LOW_CONFIDENCE_WEIGHT if moved >= 0.25 else MODEL_WEIGHT


def blend_mean(mean: float, line: float, cv2: float, weight: float) -> float:
    """A projection pulled toward the sportsbook's line. A posted line is about the middle of the distribution
    (its median), so it is turned into a mean the same way the model's own median relates to its mean."""
    median = gamma_median(mean, cv2)
    book_mean = line * (mean / median) if median > 0 else mean
    return weight * mean + (1.0 - weight) * book_mean


def project_player(
    state: MarketState, row: dict, defense: str | None, line: float | None = None, wx: dict | None = None,
    injuries: dict | None = None, game: tuple[int, int] | None = None, lead_days: float | None = None,
    named_starter: bool = False,
) -> dict | None:
    """Projection for a player's next game from a trained state; `row` is any of their rows."""
    proj = state.project(row["player_id"], row["position"], defense)
    if proj is None:
        return None
    with_opp, base = proj
    # The same model with calm weather, so the weather effect is exactly the wind, cold and rain terms.
    trend = state.snap_trend(row["player_id"])
    if named_starter:  # the schedule says he starts, so a recent drop in snaps (he was the backup) says nothing about this week
        trend = max(trend, 0.0)
    # Injury report for the upcoming game: his own status, and which teammates at his position are out.
    absent, who, own_status = 0.0, [], None
    qb_out, qb_who, pass_out, pass_who = 0.0, [], 0.0, []
    if injuries and game:
        absent, who = state.absence(row["player_id"], row["team"], row["position"], game[0], game[1], injuries)
        qb_out, qb_who, pass_out, pass_who = state.related_out(
            row["player_id"], row["team"], row["position"], game[0], game[1], injuries
        )
        own_status = injuries["status"].get((game[0], game[1], row["player_id"]))
    status = 1.0 if own_status in ("Questionable", "Doubtful") else 0.0
    inj = {"absent": absent, "status": status, "qb": qb_out, "passout": pass_out, "role": state.role(row["player_id"])}
    factor_snap = state.efficiency_factor(row["team"], defense, None, trend=trend)
    factor_team = state.efficiency_factor(row["team"], defense, None, trend=trend, **inj)
    factor = state.efficiency_factor(row["team"], defense, wx, trend=trend, **inj)
    factor_matchup = state.efficiency_factor(row["team"], defense, None)  # same model, no role or injury input
    own, against, *_ = state.features(row["team"], defense, wx)
    snaps_seen = state.snap_pct.get(row["player_id"]) or []
    reliability = forecast_reliability(lead_days) if wx else 1.0
    weather_full = factor / factor_team if factor_team else 1.0
    weather_applied = 1.0 + reliability * (weather_full - 1.0)
    factor = factor_team * weather_applied
    mean = base * factor
    median = gamma_median(mean, state.cv2)
    out = {
        "player": row["player_display_name"], "team": row["team"], "position": row["position"],
        "market": state.spec.name, "opponent": defense, "projection": mean,
        "projection_player_only": base, "projection_with_opponent": with_opp,
        "efficiency_factor": factor_matchup,
        "projection_with_matchup": base * factor_matchup,
        "projection_with_role": base * factor_snap,
        "weather_factor": weather_applied,
        "weather_factor_full": weather_full,
        "weather_reliability": reliability,
        "lead_days": lead_days,
        "weather_used": state.spec.weather,
        "snap_used": state.spec.snaps and len(snaps_seen) >= SNAP_MIN,
        "snap_factor": factor_snap / factor_matchup if factor_matchup else 1.0,
        "injury_used": state.spec.injuries,
        "injury_factor": factor_team / factor_snap if factor_snap else 1.0,
        "own_status": own_status,
        "teammates_out": who,
        "qb_out": qb_who,
        "pass_catchers_out": pass_who,
        "report_posted": bool(injuries and game and (game[0], game[1]) in injuries["posted"]),
        "snap_recent": sum(snaps_seen[-SNAP_RECENT:]) / len(snaps_seen[-SNAP_RECENT:]) if snaps_seen else None,
        "snap_usual": (lambda w: w[0] / w[1])(_weighted_mean(snaps_seen, HALF_LIFE_GAMES)) if snaps_seen else None,
        "projection_without_weather": base * factor_team,
        "own_offense_epa_per_play": own * EFF_SCALE,  # vs league average, trailing
        "opponent_defense_epa_per_play": against * EFF_SCALE,  # EPA per play allowed vs league average
        "efficiency_kind": state.spec.kind,
        "median": median,
        "fair_line": math.floor(median) + 0.5,
        "games_in_history": len(state.history[row["player_id"]]), "cv2": state.cv2,
    }
    if line is not None:
        out["line"] = line
        model_p_over = prob_over(line, mean, state.cv2)
        w = blend_weight(out, line)
        blended = blend_mean(mean, line, state.cv2, w)
        out["p_over_model"] = model_p_over
        out["blend"] = {"model_weight": w, "projection": blended, "applied": True, "check_news": w == BIG_GAP_WEIGHT}
        out["p_over"] = prob_over(line, blended, state.cv2)
        out["p_under"] = 1 - out["p_over"]
        out["over_fair_odds"] = fair_american(out["p_over"])
        out["under_fair_odds"] = fair_american(out["p_under"])
    return out


def find_player(rows: list[dict], name: str, market: str) -> dict | None:
    """Most recent row for a player whose name matches (case-insensitive substring) in a market."""
    spec = MARKETS[market]
    needle = name.strip().lower()
    for r in reversed(rows):
        if r["position"] in spec.positions and needle in r["player_display_name"].lower():
            return r
    return None
