import { describe, expect, it } from "vitest";
import type { BoardEntry, ModelLines, SlateGame } from "../api";
import {
  awaySpread,
  injuriesByTeam,
  pickText,
  injuryUsage,
  chipsFor,
  fmtKickoff,
  fmtSpread,
  groupByDay,
  leanSentence,
  moneylineLean,
  splitByTeam,
  statusLabel,
  weekLabel,
} from "./board";

const model = (homeEdge: number | null): ModelLines => ({
  home_win_prob: 0.6, away_win_prob: 0.4, home_fair_odds: -150, away_fair_odds: 150, home_spread: -3,
  home_edge: homeEdge, away_edge: homeEdge === null ? null : -homeEdge, market_home_prob: 0.55,
});

describe("spreads", () => {
  it("formats the way a book posts them", () => {
    expect(fmtSpread(-3.5)).toBe("−3.5");
    expect(fmtSpread(3)).toBe("+3");
    expect(fmtSpread(0)).toBe("PK");
    expect(fmtSpread(null)).toBe("—");
  });
  it("flips the sign for the other side", () => {
    expect(awaySpread(-3.5)).toBe(3.5);
    expect(awaySpread(0)).toBe(0);
    expect(awaySpread(null)).toBeNull();
  });
});

describe("labels", () => {
  it("names weeks and playoff rounds", () => {
    expect(weekLabel(13, "REG")).toBe("Week 13");
    expect(weekLabel(19, "WC")).toBe("Wild Card");
    expect(weekLabel(22, "SB")).toBe("Super Bowl");
  });
  it("turns 24-hour kickoffs into clock times", () => {
    expect(fmtKickoff("13:00")).toBe("1:00 PM");
    expect(fmtKickoff("20:15")).toBe("8:15 PM");
    expect(fmtKickoff("00:30")).toBe("12:30 AM");
    expect(fmtKickoff("12:00")).toBe("12:00 PM");
    expect(fmtKickoff(null)).toBe("TBD");
  });
});

describe("slate", () => {
  it("groups games by day in order", () => {
    const g = (id: string, day: string) => ({ game_id: id, gameday: day }) as SlateGame;
    const groups = groupByDay([g("a", "2026-12-03"), g("b", "2026-12-06"), g("c", "2026-12-06")]);
    expect(groups.map((x) => [x.day, x.games.length])).toEqual([["2026-12-03", 1], ["2026-12-06", 2]]);
  });
});

describe("model lean", () => {
  const game = { home: "CHI", away: "JAX" };
  it("picks the side with the bigger edge once it clears the threshold", () => {
    expect(moneylineLean(game, model(0.05))).toEqual({ team: "CHI", edge: 0.05 });
    expect(moneylineLean(game, model(-0.04))?.team).toBe("JAX");
  });
  it("calls small gaps agreement and tolerates missing market odds", () => {
    expect(moneylineLean(game, model(0.01))).toBeNull();
    expect(moneylineLean(game, model(null))).toBeNull();
    expect(moneylineLean(game, null)).toBeNull();
    expect(leanSentence(game, model(0.01))).toMatch(/agree/);
    expect(leanSentence(game, model(0.034))).toBe("Model likes Chicago Bears by 3.4 points of win probability.");
  });
});

describe("prop rows", () => {
  const entry = (team: string, factors: Partial<BoardEntry["factors"]> = {}) =>
    ({ team, factors: { matchup: 0, role: 0, injuries: 0, weather: 0, ...factors } }) as BoardEntry;
  it("shows only adjustments big enough to matter", () => {
    expect(chipsFor(entry("A", { matchup: 0.012, weather: -0.085, role: 0.001 }))).toEqual(["matchup +1.2%", "weather −8.5%"]);
    expect(chipsFor(entry("A"))).toEqual([]);
  });
  it("splits by team with the away team first and drops empty teams", () => {
    const groups = splitByTeam([entry("CHI"), entry("JAX"), entry("CHI")], "JAX", "CHI");
    expect(groups.map((g) => [g.team, g.entries.length])).toEqual([["JAX", 1], ["CHI", 2]]);
    expect(splitByTeam([entry("CHI")], "JAX", "CHI").map((g) => g.team)).toEqual(["CHI"]);
  });
  it("labels questionable and doubtful players", () => {
    expect(statusLabel("Questionable")?.short).toBe("Q");
    expect(statusLabel("Doubtful")?.short).toBe("D");
    expect(statusLabel(null)).toBeNull();
  });
});

describe("injuries", () => {
  const mk = (player: string, team: string, status: "Out" | "Doubtful" | "Questionable") =>
    ({ player, team, position: "WR", status, market: "receiving_yards" as const, average: 61.2 });
  it("groups by team in away, home order and keeps empty teams", () => {
    const g = injuriesByTeam([mk("A", "KC", "Out"), mk("B", "KC", "Questionable")], "KC", "LA");
    expect(g.map((x) => [x.team, x.items.length])).toEqual([["KC", 2], ["LA", 0]]);
  });
  it("describes what a player usually does", () => {
    expect(injuryUsage(mk("A", "KC", "Out"), "Receiving yards")).toBe("Averages 61.2 receiving yards over his last five games");
  });
});

describe("pickText", () => {
  it("reads like a bet slip", () => {
    expect(pickText({ market: "Spread", pick: "LA", line: "+2.5" })).toBe("LA +2.5");
    expect(pickText({ market: "Spread", pick: "KC", line: "-2.5" })).toBe("KC \u22122.5");
    expect(pickText({ market: "Moneyline", pick: "PIT", line: "+118" })).toBe("PIT moneyline");
    expect(pickText({ market: "Total", pick: "Over", line: "42.5" })).toBe("Over 42.5");
  });
});
