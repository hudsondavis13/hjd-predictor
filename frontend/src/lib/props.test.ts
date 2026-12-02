import { describe, expect, it } from "vitest";
import type { PropsBacktest, PropsMarketSummary } from "../api";
import type { WeatherBlock } from "../api";
import { averageImprovement, fmtForecast, fmtStat, gamesOver, parseLine, rainSeverity, relativeError, totalGames, weatherDirection, windSeverity } from "./props";

function summary(model: number, last5: number, n = 100): PropsMarketSummary {
  const e = (mae: number) => ({ mae, rmse: mae * 1.2 });
  return {
    label: "x", n, first_season: 2008, last_season: 2026,
    errors: {
      model: e(model), model_no_weather: e(model), model_no_snap: e(model), model_no_injury: e(model), model_player_only: e(model), model_with_opponent: e(model),
      last5: e(last5), season_avg: e(last5), position_mean: e(last5),
    },
    brier_no_weather: 0.24, brier_no_snap: 0.24, snap_impact: { n: 0, share: 0, bands: [] }, injury_impact: { n: 0, share: 0, bands: [] }, brier_no_injury: 0.24,
    weather_impact: { wind_bands: [], rain_bands: [], adverse_n: 0, adverse_share: 0, adverse_mae_with: null, adverse_mae_without: null, adverse_bias_without: null },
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

describe("fmtForecast", () => {
  const base: WeatherBlock = { used: true, factor: 1, status: "forecast", temp: 30.6, wind: 21.5 };
  it("rounds temperature and wind", () => {
    expect(fmtForecast(base)).toBe("31°F, wind 22 mph (very windy)");
  });
  it("is null without a forecast", () => {
    expect(fmtForecast({ ...base, status: "indoors" })).toBeNull();
    expect(fmtForecast({ ...base, temp: null })).toBeNull();
  });
});

describe("weatherDirection", () => {
  it("names the direction and ignores tiny moves", () => {
    expect(weatherDirection(0.906)).toBe("lowers");
    expect(weatherDirection(1.03)).toBe("raises");
    expect(weatherDirection(0.998)).toBe("barely changes");
    expect(weatherDirection(1)).toBe("barely changes");
  });
});

describe("weather severity", () => {
  it("grades wind and rain by how hard they are", () => {
    expect(windSeverity(5)).toBe("calm");
    expect(windSeverity(12)).toBe("breezy");
    expect(windSeverity(18)).toBe("windy");
    expect(windSeverity(27)).toBe("very windy");
    expect(rainSeverity(0)).toBe("dry");
    expect(rainSeverity(1)).toBe("light rain");
    expect(rainSeverity(4)).toBe("steady rain");
    expect(rainSeverity(10)).toBe("heavy rain");
  });

  it("puts severity and inches of rain in the forecast text", () => {
    const w = { used: true, factor: 0.95, status: "forecast" as const, temp: 31.4, wind: 22, precip_mm: 5.08 };
    expect(fmtForecast(w)).toBe("31°F, wind 22 mph (very windy), steady rain (0.20 in)");
    expect(fmtForecast({ ...w, wind: 4, precip_mm: 0 })).toBe("31°F, wind 4 mph");
  });
});
