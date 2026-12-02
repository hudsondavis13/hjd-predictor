import { describe, expect, it } from "vitest";
import type { PropsBacktest, PropsMarketSummary } from "../api";
import { averageImprovement, fmtStat, gamesOver, parseLine, relativeError, totalGames } from "./props";

function summary(model: number, last5: number, n = 100): PropsMarketSummary {
  const e = (mae: number) => ({ mae, rmse: mae * 1.2 });
  return {
    label: "x", n, first_season: 2008, last_season: 2026,
    errors: {
      model: e(model), model_player_only: e(model), model_with_opponent: e(model),
      last5: e(last5), season_avg: e(last5), position_mean: e(last5),
    },
    bias: 0, over_rate: 0.45, brier: 0.24, brier_player_only: 0.24, brier_constant: 0.25, brier_skill: 0.04,
    log_loss: 0.67, log_loss_player_only: 0.67, log_loss_constant: 0.69, calibration: [],
  };
}

const backtest = {
  markets: {
    passing_yards: summary(95, 100, 10),
    rushing_yards: summary(90, 100, 20),
    receiving_yards: summary(95, 100, 30),
    receptions: summary(100, 100, 40),
  },
} as PropsBacktest;

describe("relativeError", () => {
  it("is negative when the predictor beats the last-five average", () => {
    expect(relativeError(backtest.markets.passing_yards, "model")).toBeCloseTo(-0.05);
    expect(relativeError(backtest.markets.passing_yards, "last5")).toBe(0);
  });
});

describe("averageImprovement and totalGames", () => {
  it("averages the gain across the four markets", () => {
    expect(averageImprovement(backtest)).toBeCloseTo(0.05);
  });
  it("adds up every scored game", () => {
    expect(totalGames(backtest)).toBe(100);
  });
});

describe("parseLine", () => {
  it("accepts plain and half-point numbers", () => {
    expect(parseLine("60.5")).toBe(60.5);
    expect(parseLine(" 70 ")).toBe(70);
  });
  it("rejects anything else", () => {
    for (const bad of ["", "abc", "-5", "6.", ".5", "1e3"]) expect(parseLine(bad)).toBeNull();
  });
});

describe("gamesOver", () => {
  it("counts strictly greater games", () => {
    const games = [50, 60.5, 61, 80].map((value, i) => ({ season: 2026, week: i + 1, opponent: "KC", value }));
    expect(gamesOver(games, 60.5)).toEqual({ over: 2, of: 4 });
  });
});

describe("fmtStat", () => {
  it("shows one decimal", () => {
    expect(fmtStat(81.344)).toBe("81.3");
    expect(fmtStat(2)).toBe("2.0");
  });
});
