import type { PropsBacktest, PropsGame, PropsMarketKey, PropsMarketSummary, PropsPredictor } from "../api";

export const MARKET_ORDER: PropsMarketKey[] = ["passing_yards", "rushing_yards", "receiving_yards", "receptions"];

export const MARKET_META: Record<PropsMarketKey, { label: string; unit: string; short: string }> = {
  passing_yards: { label: "Passing yards", unit: "yards", short: "Passing" },
  rushing_yards: { label: "Rushing yards", unit: "yards", short: "Rushing" },
  receiving_yards: { label: "Receiving yards", unit: "yards", short: "Receiving" },
  receptions: { label: "Receptions", unit: "catches", short: "Receptions" },
};

/** How far a predictor's average miss sits from the last-five-games average: -0.05 is 5% closer. */
export function relativeError(summary: PropsMarketSummary, predictor: PropsPredictor): number {
  return summary.errors[predictor].mae / summary.errors.last5.mae - 1;
}

/** Mean improvement of the model over the last-five average, across markets, as a positive share. */
export function averageImprovement(backtest: PropsBacktest): number {
  const gains = MARKET_ORDER.map((m) => -relativeError(backtest.markets[m], "model"));
  return gains.reduce((a, b) => a + b, 0) / gains.length;
}

export function totalGames(backtest: PropsBacktest): number {
  return MARKET_ORDER.reduce((sum, m) => sum + backtest.markets[m].n, 0);
}

/** A betting line typed by a person: a non-negative number, or null. */
export function parseLine(input: string): number | null {
  const t = input.trim();
  if (!/^\d+(\.\d+)?$/.test(t)) return null;
  return Number(t);
}

/** Stat value for display: one decimal, as yards and catches are averages here. */
export function fmtStat(value: number, digits = 1): string {
  return value.toFixed(digits);
}

/** In how many of the listed games did the player finish above the line? */
export function gamesOver(games: PropsGame[], line: number): { over: number; of: number } {
  return { over: games.filter((g) => g.value > line).length, of: games.length };
}
