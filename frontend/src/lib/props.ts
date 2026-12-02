import type { PropsBacktest, PropsGame, PropsMarketKey, PropsMarketSummary, PropsPredictor, WeatherBlock } from "../api";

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

const MM_PER_INCH = 25.4;

/** How hard the wind is blowing, in words. Matches the bands used in the backtest. */
export function windSeverity(mph: number): "calm" | "breezy" | "windy" | "very windy" {
  if (mph < 10) return "calm";
  if (mph < 15) return "breezy";
  if (mph < 20) return "windy";
  return "very windy";
}

/** How hard it is raining over the game, in words, from millimetres of water. Matches the backtest bands. */
export function rainSeverity(mm: number): "dry" | "light rain" | "steady rain" | "heavy rain" {
  if (mm < 0.25) return "dry";
  if (mm < 2.5) return "light rain";
  if (mm < 7.5) return "steady rain";
  return "heavy rain";
}

/** "31°F, wind 22 mph (very windy), steady rain (0.2 in)" for a forecast, or null when there is none to show. */
export function fmtForecast(w: WeatherBlock): string | null {
  if (w.status !== "forecast" || w.temp == null || w.wind == null) return null;
  const wind = windSeverity(w.wind);
  const windText = wind === "calm" ? "" : ` (${wind})`;
  let text = `${Math.round(w.temp)}°F, wind ${Math.round(w.wind)} mph${windText}`;
  if (w.precip_mm != null) {
    const rain = rainSeverity(w.precip_mm);
    if (rain !== "dry") text += `, ${rain} (${(w.precip_mm / MM_PER_INCH).toFixed(2)} in)`;
  }
  return text;
}

/** Which way the weather moves a projection, in words: factor 0.906 lowers it, 1.0 leaves it. */
export function weatherDirection(factor: number): "lowers" | "raises" | "barely changes" {
  if (factor < 0.995) return "lowers";
  if (factor > 1.005) return "raises";
  return "barely changes";
}
