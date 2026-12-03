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
  | "model_no_weather"
  | "model_no_snap"
  | "model_no_injury"
  | "model_player_only"
  | "model_with_opponent"
  | "last5"
  | "season_avg"
  | "position_mean";

export interface WeatherBand {
  label: string;
  n: number;
  bias_without: number;
  bias_with: number;
  mae_without: number;
  mae_with: number;
}

export interface SnapImpact {
  n: number;
  share: number;
  bands: WeatherBand[];
}

export type InjuryImpact = SnapImpact;

export interface TeammateOut {
  name: string;
  position?: string;
  usual_snap_share: number;
  status: string | null;
}

export interface WeatherImpact {
  wind_bands: WeatherBand[];
  rain_bands: WeatherBand[];
  adverse_n: number;
  adverse_share: number;
  adverse_mae_with: number | null;
  adverse_mae_without: number | null;
  adverse_bias_without: number | null;
}

export interface WeatherBlock {
  used: boolean;
  factor: number;
  reliability?: number;
  lead_days?: number | null;
  enabled?: boolean;
  status: "forecast" | "indoors" | "unavailable" | "hypothetical";
  roof?: string | null;
  temp?: number | null;
  wind?: number | null;
  precip_mm?: number | null;
  gust?: number | null;
  precip_chance?: number | null;
  source?: string;
  reason?: string;
}

export interface PropsMarketSummary {
  label: string;
  n: number;
  first_season: number;
  last_season: number;
  errors: Record<PropsPredictor, { mae: number; rmse: number }>;
  bias: number;
  over_rate: number;
  brier: number;
  brier_no_weather: number;
  weather_impact: WeatherImpact;
  snap_impact: SnapImpact;
  injury_impact: InjuryImpact;
  brier_no_injury: number;
  brier_no_snap: number;
  brier_player_only: number;
  brier_constant: number;
  brier_skill: number;
  log_loss: number;
  log_loss_player_only: number;
  log_loss_constant: number;
  calibration: CalibrationRow[];
}

export interface PropsBacktest {
  rain_loaded: boolean;
  snaps_loaded: boolean;
  injuries_loaded: boolean;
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
  projection_without_weather: number;
  projection_with_matchup: number;
  snap_used: boolean;
  snap_factor: number;
  snap_recent: number | null;
  snap_usual: number | null;
  projection_with_role: number;
  injury_used: boolean;
  injury_factor: number;
  own_status: string | null;
  teammates_out: TeammateOut[];
  qb_out: TeammateOut[];
  pass_catchers_out: TeammateOut[];
  report_posted: boolean;
  data_through: { season: number; week: number };
  weather_factor: number;
  weather_factor_full: number;
  weather_reliability: number;
  lead_days: number | null;
  weather_used: boolean;
  weather: WeatherBlock;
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
  p_over_model?: number;
  blend?: { model_weight: number; projection: number; applied: boolean; check_news: boolean };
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
export const fetchPropsProjection = (
  player: string,
  market: PropsMarketKey,
  opponent: string,
  line: number | null,
  weather = true,
) => {
  const params: Record<string, string | number> = { player, market };
  if (!weather) params.weather = "false";
  if (opponent) params.opponent = opponent;
  if (line !== null) params.line = line;
  return get<PropsProjection>("/props/project", params);
};

// ---- Slate and games ---------------------------------------------------------

export interface MarketLines {
  home_spread: number | null;
  home_spread_odds: number | null;
  away_spread_odds: number | null;
  total: number | null;
  over_odds: number | null;
  under_odds: number | null;
  home_moneyline: number | null;
  away_moneyline: number | null;
  source?: string;
}

export interface ModelLines {
  home_win_prob: number;
  away_win_prob: number;
  home_fair_odds: number;
  away_fair_odds: number;
  home_spread: number;
  home_edge: number | null;
  away_edge: number | null;
  market_home_prob: number | null;
}

export interface TotalLines {
  projection: number;
  fair_line: number;
  home_points: number;
  away_points: number;
  weather: number;
  sd: number;
  p_over: number | null;
  p_under: number | null;
  market_over_prob: number | null;
}

export interface Edge {
  market: "Spread" | "Moneyline" | "Total";
  pick: string;
  line: string;
  price: number | null;
  model_prob: number;
  market_prob: number;
  edge: number;
  ev_per_unit: number | null;
  lean: boolean;
  large: boolean;
  kind: "spread" | "moneyline" | "total";
}

export interface WeekEdge extends Edge {
  game_id: string;
  away: string;
  home: string;
  gameday: string;
  gametime: string | null;
}

export interface EdgesResponse {
  season: number;
  week: number;
  weeks: { week: number; game_type: string }[];
  edges: WeekEdge[];
}

export interface LineupSide {
  qb: string | null;
  replaced: boolean;
  listed_qb: string | null;
  qb_points: number;
  skill_points: number;
  skill_out: { player: string; position: string; yards: number }[];
}

export interface Lineup {
  report_posted: boolean;
  home: LineupSide;
  away: LineupSide;
}

export interface SlateGame {
  game_id: string;
  season: number;
  week: number;
  game_type: string;
  gameday: string;
  gametime: string | null;
  away: string;
  home: string;
  roof: string | null;
  stadium: string | null;
  neutral: boolean;
  played: boolean;
  away_score: number | null;
  home_score: number | null;
  market: MarketLines;
  model: ModelLines | null;
  total: TotalLines | null;
  edges: Edge[];
  lineup: Lineup | null;
}

export interface Slate {
  season: number;
  week: number;
  weeks: { week: number; game_type: string }[];
  games: SlateGame[];
}

export interface BoardEntry {
  player: string;
  team: string;
  position: string;
  market: PropsMarketKey;
  fair_line: number;
  projection: number;
  over_odds: number;
  under_odds: number;
  status: string | null;
  recent: number[];
  factors: { matchup: number; role: number; injuries: number; weather: number };
  /** The median of the saved sportsbook lines for this prop, when scripts/fetch_lines.py has fetched them. */
  book?: {
    line: number;
    over_odds: number | null;
    under_odds: number | null;
    books: number;
    best_over?: { book: string; line: number; odds: number } | null;
    best_under?: { book: string; line: number; odds: number } | null;
    all?: { book: string; line: number; over: number; under: number | null }[];
  } | null;
  from_book?: boolean;
}

export interface KeyInjury {
  player: string;
  team: string;
  position: string;
  status: "Out" | "IR" | "Doubtful" | "Questionable";
  market: PropsMarketKey;
  average: number;
}

export interface TouchdownEntry {
  player: string;
  team: string;
  position: string;
  /** Chance of at least one rushing or receiving touchdown. */
  probability: number;
  fair_odds: number;
  /** Expected touchdowns per game from his recent history. */
  rate: number;
  recent: number[];
  status: string | null;
  from_book?: boolean;
  book: {
    odds: number | null;
    books: number;
    best: { book: string; odds: number };
    all: { book: string; odds: number }[];
    /** The chance the best price implies, sportsbook margin included. */
    implied: number;
    edge: number;
  } | null;
}

export interface TouchdownBoard {
  players: TouchdownEntry[];
  no_projection: { player: string; reason: string }[];
  has_prices: boolean;
}

export interface GameBoard {
  markets: Record<PropsMarketKey, BoardEntry[]>;
  touchdowns?: TouchdownBoard;
  returning?: { player: string; team: string; position: string; missed: number }[];
  no_projection?: { player: string; market: PropsMarketKey; line: number; reason: string }[];
  unavailable: { player: string; team: string; position: string; status: string; detail?: string | null }[];
  injuries: KeyInjury[];
  report_posted: boolean;
  weather: WeatherBlock;
}

export interface GameDetail extends SlateGame {
  board: GameBoard | null;
}

export const fetchSlate = (season?: number, week?: number) => {
  const params: Record<string, string | number> = {};
  if (season !== undefined) params.season = season;
  if (week !== undefined) params.week = week;
  return get<Slate>("/slate", params);
};
export const fetchGame = (id: string, weather = true) =>
  get<GameDetail>(`/games/${encodeURIComponent(id)}`, weather ? {} : { weather: "false" });

export const fetchEdges = (season?: number, week?: number) => {
  const params: Record<string, string | number> = {};
  if (season !== undefined) params.season = season;
  if (week !== undefined) params.week = week;
  return get<EdgesResponse>("/edges", params);
};

export interface BookNumbers {
  home_spread?: number;
  home_spread_odds?: number;
  away_spread_odds?: number;
  home_moneyline?: number;
  away_moneyline?: number;
  total?: number;
  over_odds?: number;
  under_odds?: number;
}

export const compareGame = (id: string, book: BookNumbers, weather = true) => {
  const params: Record<string, string | number> = {};
  for (const [k, v] of Object.entries(book)) if (v !== undefined) params[k] = v;
  if (!weather) params.weather = "false";
  return get<{ market: MarketLines; edges: Edge[] }>(`/games/${encodeURIComponent(id)}/compare`, params);
};
