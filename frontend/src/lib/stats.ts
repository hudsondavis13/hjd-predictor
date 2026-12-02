/** Pure helpers that turn a list of bets into dashboard numbers. */

import type { Bet, CalibrationRow } from "../api";
import { parseDay } from "./format";

/**
 * Largest gap between predicted and observed win rate, as a probability, among
 * groups with at least `minGames` games. Small groups are too noisy to judge.
 */
export function worstCalibrationGap(rows: CalibrationRow[], minGames = 100): number | null {
  const big = rows.filter((r) => r.n >= minGames);
  if (big.length === 0) return null;
  return Math.max(...big.map((r) => Math.abs(r.observed_rate - r.mean_predicted)));
}

export type SeasonFilter = number | "all";

/** NFL season a bet belongs to. Game ids start with the season ("2024_01_KC_BAL"). */
export function seasonOf(bet: Bet): number {
  if (bet.game_id) {
    const s = Number(bet.game_id.slice(0, 4));
    if (Number.isInteger(s) && s >= 1900) return s;
  }
  return Number(bet.placed_on.slice(0, 4));
}

/** Distinct seasons present in the bets, newest first. */
export function seasonsIn(bets: Bet[]): number[] {
  return [...new Set(bets.map(seasonOf))].sort((a, b) => b - a);
}

export function filterBySeason(bets: Bet[], season: SeasonFilter): Bet[] {
  return season === "all" ? bets : bets.filter((b) => seasonOf(b) === season);
}

export interface Kpis {
  bets: number;
  settled: number;
  wins: number;
  losses: number;
  pushes: number;
  staked: number;
  profit: number;
  roi: number;
  winRate: number;
  avgClv: number | null; // probability difference (0.01 = 1 point)
  beatCloseRate: number | null;
  clvSample: number;
}

export function computeKpis(bets: Bet[]): Kpis {
  const settled = bets.filter((b) => b.result !== "pending");
  const wins = settled.filter((b) => b.result === "win").length;
  const losses = settled.filter((b) => b.result === "loss").length;
  const pushes = settled.filter((b) => b.result === "push").length;
  const staked = settled.reduce((s, b) => s + b.stake, 0);
  const profit = settled.reduce((s, b) => s + (b.profit ?? 0), 0);
  const clvs = bets.map((b) => b.clv).filter((c): c is number => c !== null);
  return {
    bets: bets.length,
    settled: settled.length,
    wins,
    losses,
    pushes,
    staked,
    profit,
    roi: staked === 0 ? 0 : profit / staked,
    winRate: wins + losses === 0 ? 0 : wins / (wins + losses),
    avgClv: clvs.length ? clvs.reduce((s, c) => s + c, 0) / clvs.length : null,
    beatCloseRate: clvs.length ? clvs.filter((c) => c > 0).length / clvs.length : null,
    clvSample: clvs.length,
  };
}

export interface CurvePoint {
  key: string; // YYYY-MM-DD
  date: Date;
  bankroll: number; // at the end of that day
  dayProfit: number;
  count: number; // settled bets that day
}

/** Bankroll at the end of each betting day, assuming `start` at the beginning. */
export function bankrollCurve(bets: Bet[], start = 1000): CurvePoint[] {
  const settled = bets
    .filter((b) => b.result !== "pending" && b.profit !== null)
    .sort((a, b) => (a.placed_on === b.placed_on ? a.id - b.id : a.placed_on < b.placed_on ? -1 : 1));

  const points: CurvePoint[] = [];
  let bankroll = start;
  for (const bet of settled) {
    const profit = bet.profit ?? 0;
    bankroll = Math.round((bankroll + profit) * 100) / 100;
    const last = points[points.length - 1];
    if (last && last.key === bet.placed_on) {
      last.bankroll = bankroll;
      last.dayProfit = Math.round((last.dayProfit + profit) * 100) / 100;
      last.count += 1;
    } else {
      points.push({
        key: bet.placed_on,
        date: parseDay(bet.placed_on),
        bankroll,
        dayProfit: Math.round(profit * 100) / 100,
        count: 1,
      });
    }
  }
  return points;
}

export interface Bin {
  x0: number;
  x1: number;
  count: number;
}

const round6 = (n: number) => Math.round(n * 1e6) / 1e6;

/**
 * Equal-width bins symmetric around zero, so no bin straddles the zero line.
 * A value exactly on an edge counts in the upper bin.
 */
export function histogram(values: number[], width: number, minExtent = 1): Bin[] {
  const maxAbs = values.reduce((m, v) => Math.max(m, Math.abs(v)), 0);
  const extent = Math.max(minExtent, Math.ceil(maxAbs / width - 1e-9) * width);
  const n = Math.round((2 * extent) / width);
  const bins: Bin[] = Array.from({ length: n }, (_, i) => ({
    x0: round6(-extent + i * width),
    x1: round6(-extent + (i + 1) * width),
    count: 0,
  }));
  for (const v of values) {
    const i = Math.min(n - 1, Math.max(0, Math.floor((v + extent) / width + 1e-9)));
    bins[i].count += 1;
  }
  return bins;
}
