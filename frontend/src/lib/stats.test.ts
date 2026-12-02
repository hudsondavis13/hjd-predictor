import { describe, expect, it } from "vitest";
import type { Bet } from "../api";
import {
  bankrollCurve,
  computeKpis,
  filterBySeason,
  histogram,
  seasonOf,
  seasonsIn,
  worstCalibrationGap,
} from "./stats";

let nextId = 1;
function bet(over: Partial<Bet> = {}): Bet {
  return {
    id: nextId++,
    placed_on: "2025-09-07",
    sport: "NFL",
    game_id: "2025_01_KC_BUF",
    market: "moneyline",
    selection: "KC ML",
    odds: 100,
    closing_odds: null,
    stake: 10,
    sportsbook: "DemoBook",
    model_prob: null,
    result: "win",
    profit: 10,
    clv: null,
    edge: null,
    ...over,
  };
}

describe("seasons", () => {
  it("reads the season from the game id, not the calendar year", () => {
    // A January playoff game belongs to the season that started the previous fall.
    expect(seasonOf(bet({ game_id: "2024_19_KC_BUF", placed_on: "2025-01-18" }))).toBe(2024);
  });

  it("falls back to the calendar year without a game id", () => {
    expect(seasonOf(bet({ game_id: null, placed_on: "2023-10-01" }))).toBe(2023);
  });

  it("lists seasons newest first and filters by them", () => {
    const bets = [
      bet({ game_id: "2024_01_A_B" }),
      bet({ game_id: "2025_01_A_B" }),
      bet({ game_id: "2025_02_A_B" }),
    ];
    expect(seasonsIn(bets)).toEqual([2025, 2024]);
    expect(filterBySeason(bets, 2025)).toHaveLength(2);
    expect(filterBySeason(bets, "all")).toHaveLength(3);
  });
});

describe("computeKpis", () => {
  it("matches the backend's definitions", () => {
    const k = computeKpis([
      bet({ result: "win", profit: 10, stake: 10 }),
      bet({ result: "loss", profit: -11, stake: 11 }),
      bet({ result: "push", profit: 0, stake: 5 }),
      bet({ result: "pending", profit: null, stake: 99 }),
    ]);
    expect(k.settled).toBe(3);
    expect(k.staked).toBe(26); // pending stake is not counted
    expect(k.profit).toBe(-1);
    expect(k.roi).toBeCloseTo(-1 / 26);
    expect(k.winRate).toBe(0.5); // pushes are excluded from win rate
  });

  it("averages CLV over bets that have a closing line, pending or not", () => {
    const k = computeKpis([
      bet({ clv: 0.02 }),
      bet({ clv: -0.01 }),
      bet({ clv: null }),
      bet({ clv: 0.03, result: "pending", profit: null }),
    ]);
    expect(k.clvSample).toBe(3);
    expect(k.avgClv).toBeCloseTo(0.04 / 3);
    expect(k.beatCloseRate).toBeCloseTo(2 / 3);
  });

  it("handles no bets", () => {
    const k = computeKpis([]);
    expect(k.roi).toBe(0);
    expect(k.avgClv).toBeNull();
    expect(k.beatCloseRate).toBeNull();
  });
});

describe("bankrollCurve", () => {
  it("collapses a day's bets into one end-of-day point", () => {
    const curve = bankrollCurve(
      [
        bet({ placed_on: "2025-09-07", profit: 10 }),
        bet({ placed_on: "2025-09-07", profit: -4 }),
        bet({ placed_on: "2025-09-08", profit: 20 }),
      ],
      1000,
    );
    expect(curve.map((p) => p.bankroll)).toEqual([1006, 1026]);
    expect(curve[0].count).toBe(2);
    expect(curve[0].dayProfit).toBe(6);
  });

  it("orders by date regardless of input order and skips pending bets", () => {
    const curve = bankrollCurve(
      [
        bet({ placed_on: "2025-09-14", profit: 5 }),
        bet({ placed_on: "2025-09-07", profit: -5 }),
        bet({ placed_on: "2025-09-21", result: "pending", profit: null }),
      ],
      100,
    );
    expect(curve.map((p) => p.key)).toEqual(["2025-09-07", "2025-09-14"]);
    expect(curve.map((p) => p.bankroll)).toEqual([95, 100]);
  });

  it("returns nothing when no bet is settled", () => {
    expect(bankrollCurve([bet({ result: "pending", profit: null })])).toEqual([]);
  });
});

describe("worstCalibrationGap", () => {
  const rows = [
    { bin: "0.0-0.1", n: 2, mean_predicted: 0.1, observed_rate: 0.0 }, // too small to count
    { bin: "0.4-0.5", n: 400, mean_predicted: 0.45, observed_rate: 0.5 },
    { bin: "0.6-0.7", n: 300, mean_predicted: 0.65, observed_rate: 0.6 },
  ];

  it("ignores groups too small to judge", () => {
    expect(worstCalibrationGap(rows)).toBeCloseTo(0.05);
  });

  it("returns null when no group is large enough", () => {
    expect(worstCalibrationGap(rows, 1000)).toBeNull();
  });
});

describe("histogram", () => {
  it("is symmetric around zero so no bin straddles it", () => {
    const bins = histogram([-1.2, 0.3, 0.7], 0.5);
    expect(bins[0].x0).toBe(-1.5);
    expect(bins[bins.length - 1].x1).toBe(1.5);
    expect(bins.every((b) => b.x1 <= 0 || b.x0 >= 0)).toBe(true);
  });

  it("counts every value exactly once", () => {
    const values = [-2.4, -0.1, 0, 0.2, 0.2, 1.9, 2.4];
    expect(histogram(values, 0.5).reduce((s, b) => s + b.count, 0)).toBe(values.length);
  });

  it("puts a value on a bin edge in the upper bin", () => {
    const bins = histogram([0], 0.5, 1);
    const hit = bins.find((b) => b.count === 1);
    expect(hit?.x0).toBe(0);
  });

  it("keeps a minimum extent when there is little data", () => {
    const bins = histogram([], 0.5, 1);
    expect(bins).toHaveLength(4);
    expect(bins.every((b) => b.count === 0)).toBe(true);
  });
});
