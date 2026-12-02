/** Typed client for the HJD Predictor FastAPI backend. */

export type Result = "pending" | "win" | "loss" | "push";

export interface Bet {
  id: number;
  placed_on: string; // YYYY-MM-DD
  sport: string;
  game_id: string | null;
  market: "moneyline" | "spread" | "total";
  selection: string;
  odds: number; // American
  closing_odds: number | null;
  stake: number;
  sportsbook: string | null;
  model_prob: number | null;
  result: Result;
  profit: number | null;
  clv: number | null; // probability difference, e.g. 0.012 = +1.2 points
  edge: number | null; // expected profit per $1 staked
}

export interface CalibrationRow {
  bin: string;
  n: number;
  mean_predicted: number;
  observed_rate: number;
}

export interface Backtest {
  games_scored: number;
  first_season: number;
  last_season: number;
  elo_log_loss: number;
  market_log_loss: number;
  baseline_log_loss: number;
  elo_brier: number;
  market_brier: number;
  calibration: CalibrationRow[];
  market_calibration: CalibrationRow[];
}

export interface Ratings {
  season: number;
  teams: { team: string; rating: number }[];
}

export interface Prediction {
  home: string;
  away: string;
  home_rating: number;
  away_rating: number;
  home_win_prob: number;
  away_win_prob: number;
  home_fair_odds: number;
  away_fair_odds: number;
}

export interface Devig {
  home_fair_prob: number;
  away_fair_prob: number;
  overround: number;
}

export interface Kelly {
  edge: number;
  full_kelly_fraction: number;
  suggested_stake: number;
}

export type PropsMarketKey = "passing_yards" | "rushing_yards" | "receiving_yards" | "receptions";

export type PropsPredictor =
  | "model"
  | "model_player_only"
  | "model_with_opponent"
  | "last5"
  | "season_avg"
  | "position_mean";

export interface PropsMarketSummary {
  label: string;
  n: number;
  first_season: number;
  last_season: number;
  errors: Record<PropsPredictor, { mae: number; rmse: number }>;
  bias: number;
  over_rate: number;
  brier: number;
  brier_player_only: number;
  brier_constant: number;
  brier_skill: number;
  log_loss: number;
  log_loss_player_only: number;
  log_loss_constant: number;
  calibration: CalibrationRow[];
}

export interface PropsBacktest {
  markets: Record<PropsMarketKey, PropsMarketSummary>;
}

export interface PropsGame {
  season: number;
  week: number;
  opponent: string;
  value: number;
}

export interface PropsProjection {
  player: string;
  team: string;
  position: string;
  market: PropsMarketKey;
  opponent: string | null;
  opponent_source: "chosen" | "next game" | "none";
  next_game: { season: number; week: number; opponent: string; home: boolean } | null;
  projection: number;
  projection_player_only: number;
  projection_with_opponent: number;
  efficiency_factor: number;
  efficiency_kind: "run" | "pass";
  own_offense_epa_per_play: number;
  opponent_defense_epa_per_play: number;
  median: number;
  fair_line: number;
  games_in_history: number;
  recent_games: PropsGame[];
  line?: number;
  p_over?: number;
  p_under?: number;
  over_fair_odds?: number;
  under_fair_odds?: number;
}

export interface PlayerHit {
  name: string;
  team: string;
  position: string;
  markets: PropsMarketKey[];
}

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

const BASE: string = import.meta.env.VITE_API_URL ?? "/api";

export const API_DOCS_URL: string =
  import.meta.env.VITE_API_DOCS_URL ?? "http://localhost:8000/docs";

async function get<T>(path: string, params?: Record<string, string | number | boolean>): Promise<T> {
  const query = params
    ? "?" + new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)])).toString()
    : "";
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}${query}`);
  } catch {
    throw new ApiError(0, "Can't reach the API.");
  }
  if (!res.ok) {
    let detail = res.statusText || `Request failed (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // keep the status text
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

/** Pages through /bets so every bet is loaded, however many there are. */
export async function fetchAllBets(): Promise<Bet[]> {
  const pageSize = 1000;
  const all: Bet[] = [];
  for (let offset = 0; ; offset += pageSize) {
    const page = await get<Bet[]>("/bets", { limit: pageSize, offset });
    all.push(...page);
    if (page.length < pageSize) return all;
  }
}

export const fetchBacktest = () => get<Backtest>("/model/backtest");
export const fetchRatings = () => get<Ratings>("/model/ratings");
export const fetchPrediction = (home: string, away: string, neutral: boolean) =>
  get<Prediction>("/model/predict", { home, away, neutral });
export const fetchDevig = (home: number, away: number) => get<Devig>("/tools/devig", { home, away });
export const fetchKelly = (bankroll: number, prob: number, odds: number) =>
  get<Kelly>("/tools/kelly", { bankroll, prob, odds });

export const fetchPropsBacktest = () => get<PropsBacktest>("/props/backtest");
export const fetchPropsPlayers = (q: string) => get<PlayerHit[]>("/props/players", { q });
export const fetchPropsProjection = (player: string, market: PropsMarketKey, opponent: string, line: number | null) => {
  const params: Record<string, string | number> = { player, market };
  if (opponent) params.opponent = opponent;
  if (line !== null) params.line = line;
  return get<PropsProjection>("/props/project", params);
};
