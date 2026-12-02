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


MARKETS: dict[str, MarketSpec] = {
    m.name: m
    for m in [
        MarketSpec("passing_yards", "Passing yards", "passing_yards", frozenset({"QB"}), "attempts", 1, 150.0),
        MarketSpec("rushing_yards", "Rushing yards", "rushing_yards", frozenset({"RB"}), "carries", 1, 30.0, "run"),
        MarketSpec("receiving_yards", "Receiving yards", "receiving_yards", frozenset({"WR", "TE"}), "targets", 1, 25.0),
        MarketSpec("receptions", "Receptions", "receptions", frozenset({"WR", "TE", "RB"}), "targets", 1, 2.5),
    ]
}


# ---------------------------------------------------------------- data


def load_player_games(directory: Path | str = PLAYER_DIR) -> list[dict]:
    """Weekly player rows (regular season and playoffs), in chronological order."""
    needed = {
        "player_id", "player_display_name", "position", "season", "week", "season_type", "team",
        "opponent_team", "attempts", "carries", "targets", "passing_yards", "rushing_yards",
        "receiving_yards", "receptions", "rushing_epa", "passing_epa", "sacks_suffered",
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
                    "receptions", "rushing_epa", "passing_epa", "sacks_suffered",
                ):
                    rec[c] = float(rec[c]) if rec[c] not in ("", "NA") else 0.0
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
    # ridge regression of (actual / projection - 1) on [own offense, opposing defense] efficiency
    xtx: list[list[float]] = field(default_factory=lambda: [[0.0, 0.0], [0.0, 0.0]])
    xty: list[float] = field(default_factory=lambda: [0.0, 0.0])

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

    # --- team efficiency
    def features(self, team: str, defense: str | None) -> tuple[float, float]:
        kind = self.spec.kind
        own = self.efficiency.rating(team, "off", kind) / EFF_SCALE
        # a defense that allows more EPA per play is a better matchup, so the sign is already "good for us"
        against = self.efficiency.rating(defense, "def", kind) / EFF_SCALE if defense else 0.0
        return own, against

    def efficiency_betas(self) -> tuple[float, float]:
        a = self.xtx[0][0] + EFF_RIDGE
        b = self.xtx[0][1]
        c = self.xtx[1][0]
        d = self.xtx[1][1] + EFF_RIDGE
        det = a * d - b * c
        return (
            (d * self.xty[0] - b * self.xty[1]) / det,
            (-c * self.xty[0] + a * self.xty[1]) / det,
        )

    def efficiency_factor(self, team: str, defense: str | None) -> float:
        x = self.features(team, defense)
        b = self.efficiency_betas()
        factor = 1.0 + b[0] * x[0] + b[1] * x[1]
        return min(max(factor, EFF_CLIP[0]), EFF_CLIP[1])

    def learn_efficiency(self, x: tuple[float, float], base: float, value: float) -> None:
        if base <= 0:
            return
        y = min(max(value / base - 1.0, -1.0), 2.0)
        for i in range(2):
            self.xty[i] += x[i] * y
            for j in range(2):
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


def replay(rows: list[dict], market: str, eval_from: int = 2008) -> tuple[MarketState, list[dict]]:
    """Walk every week in order. Predict first, then learn, so nothing sees its own outcome.

    Returns the final state (for live projections) and one record per scored player-game.
    """
    spec = MARKETS[market]
    state = MarketState(spec, use_opponent=True)  # tracks every variant; only "model" drives p_over
    last5: dict[str, list[float]] = defaultdict(list)
    by_season: dict[tuple[str, int], list[float]] = defaultdict(list)
    out: list[dict] = []

    for week in _weeks(rows):
        pending = []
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
            x = state.features(r["team"], r["opponent_team"]) if eligible else None
            if eligible and r["season"] >= eval_from:
                mu_opp, mu_base = proj  # mu_base: player history only, mu_opp: opponent-ratio ablation
                naive = sum(recent) / len(recent)
                this_season = by_season[(pid, r["season"])]
                season_avg = sum(this_season) / len(this_season) if this_season else naive
                line = _pseudo_line(last5[pid][-8:])
                cv2 = state.cv2
                mu = mu_base * state.efficiency_factor(r["team"], r["opponent_team"])  # headline model
                out.append(
                    {
                        "season": r["season"], "week": r["week"], "player": r["player_display_name"],
                        "team": r["team"], "opponent": r["opponent_team"], "actual": value,
                        "projection": mu, "projection_base": mu_base, "projection_opp": mu_opp,
                        "last5": naive, "season_avg": season_avg,
                        "position_mean": state.position_mean(r["position"]), "line": line,
                        "p_over": prob_over(line, mu, cv2), "p_over_base": prob_over(line, mu_base, cv2),
                        "went_over": value > line,
                    }
                )
                state.score_cv2(mu, value)
            pending.append((r, value, proj[1] if proj else None, x))
        for r, value, base, x in pending:  # learn only after the whole week is predicted
            if x is not None and base is not None:
                state.learn_efficiency(x, base, value)
            if _qualifies(spec, r):
                state.learn(r, value, base)
                last5[r["player_id"]].append(value)
                by_season[(r["player_id"], r["season"])].append(value)
        state.efficiency.update_week(week)
    return state, out


def walk_forward_market(rows: list[dict], market: str, eval_from: int = 2008) -> list[dict]:
    return replay(rows, market, eval_from)[1]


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
        "model": "projection", "model_player_only": "projection_base", "model_with_opponent": "projection_opp", "last5": "last5",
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
    return {
        "n": n,
        "first_season": min(r["season"] for r in records),
        "last_season": max(r["season"] for r in records),
        "errors": errors,
        "bias": sum(r["actual"] - r["projection"] for r in records) / n,
        "over_rate": rate,
        "brier": brier,
        "brier_player_only": _brier(base_ps, ys),
        "log_loss_player_only": _log_loss(base_ps, ys),
        "brier_constant": brier_const,
        "brier_skill": 1 - brier / brier_const if brier_const else 0.0,
        "log_loss": _log_loss(ps, ys),
        "log_loss_constant": ll_const,
        "calibration": calibration(records),
    }


def backtest_all(rows: list[dict], eval_from: int = 2008) -> dict[str, dict]:
    return {name: summarize_market(walk_forward_market(rows, name, eval_from)) for name in MARKETS}


# ---------------------------------------------------------------- live projection


def train_state(rows: list[dict], market: str) -> MarketState:
    """Replay all history so the state reflects every game played so far."""
    return replay(rows, market)[0]


def project_player(state: MarketState, row: dict, defense: str | None, line: float | None = None) -> dict | None:
    """Projection for a player's next game from a trained state; `row` is any of their rows."""
    proj = state.project(row["player_id"], row["position"], defense)
    if proj is None:
        return None
    with_opp, base = proj
    factor = state.efficiency_factor(row["team"], defense)
    own, against = state.features(row["team"], defense)
    mean = base * factor
    median = gamma_median(mean, state.cv2)
    out = {
        "player": row["player_display_name"], "team": row["team"], "position": row["position"],
        "market": state.spec.name, "opponent": defense, "projection": mean,
        "projection_player_only": base, "projection_with_opponent": with_opp,
        "efficiency_factor": factor,
        "own_offense_epa_per_play": own * EFF_SCALE,  # vs league average, trailing
        "opponent_defense_epa_per_play": against * EFF_SCALE,  # EPA per play allowed vs league average
        "efficiency_kind": state.spec.kind,
        "median": median,
        "fair_line": math.floor(median) + 0.5,
        "games_in_history": len(state.history[row["player_id"]]), "cv2": state.cv2,
    }
    if line is not None:
        out["line"] = line
        out["p_over"] = prob_over(line, mean, state.cv2)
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
