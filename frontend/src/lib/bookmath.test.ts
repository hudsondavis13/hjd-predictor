import { describe, expect, it } from "vitest";
import { bookNumbers, EMPTY_BOOK, evPerUnit, impliedProb, noVig, parseOdds, parseSpread, propPick } from "./bookmath";

describe("parsing", () => {
  it("reads odds with plus, minus, unicode minus, or no sign", () => {
    expect(parseOdds("+110")).toBe(110);
    expect(parseOdds("-115")).toBe(-115);
    expect(parseOdds("−115")).toBe(-115);
    expect(parseOdds("120")).toBe(120);
  });
  it("rejects impossible odds", () => {
    expect(parseOdds("50")).toBeNull();
    expect(parseOdds("-99")).toBeNull();
    expect(parseOdds("")).toBeNull();
    expect(parseOdds("abc")).toBeNull();
  });
  it("reads spreads including pick'em", () => {
    expect(parseSpread("-2.5")).toBe(-2.5);
    expect(parseSpread("+2.5")).toBe(2.5);
    expect(parseSpread("PK")).toBe(0);
    expect(parseSpread("x")).toBeNull();
  });
});

describe("odds math", () => {
  it("converts odds to implied chance", () => {
    expect(impliedProb(-110)).toBeCloseTo(0.5238, 4);
    expect(impliedProb(100)).toBeCloseTo(0.5, 6);
    expect(impliedProb(200)).toBeCloseTo(1 / 3, 6);
  });
  it("removes the vig in proportion", () => {
    const [a, b] = noVig(-110, -110);
    expect(a).toBeCloseTo(0.5, 6);
    expect(a + b).toBeCloseTo(1, 9);
  });
  it("computes expected value", () => {
    expect(evPerUnit(0.5, -110)).toBeCloseTo(-0.0455, 3);
    expect(evPerUnit(0.6, 100)).toBeCloseTo(0.2, 6);
  });
});

describe("propPick", () => {
  it("picks the side with the bigger gap and removes the vig when both prices are given", () => {
    const p = propPick(0.6, -110, -110)!;
    expect(p.side).toBe("Over");
    expect(p.bookProb).toBeCloseTo(0.5, 6);
    expect(p.edge).toBeCloseTo(0.1, 6);
    expect(p.vigRemoved).toBe(true);
    expect(propPick(0.4, -110, -110)!.side).toBe("Under");
  });
  it("works from one price, and returns null with none", () => {
    const p = propPick(0.6, -120, null)!;
    expect(p.side).toBe("Over");
    expect(p.vigRemoved).toBe(false);
    expect(p.bookProb).toBeCloseTo(impliedProb(-120), 6);
    expect(propPick(0.6, null, null)).toBeNull();
  });
});

describe("bookNumbers", () => {
  it("sends only what was typed and readable", () => {
    expect(bookNumbers(EMPTY_BOOK)).toEqual({});
    const n = bookNumbers({ ...EMPTY_BOOK, spread: "+2.5", spreadHome: "-105", mlHome: "+118", total: "44.5", over: "oops" });
    expect(n).toEqual({ home_spread: 2.5, home_spread_odds: -105, home_moneyline: 118, total: 44.5 });
  });
  it("accepts pick'em as a spread of zero", () => {
    expect(bookNumbers({ ...EMPTY_BOOK, spread: "PK" })).toEqual({ home_spread: 0 });
  });
});
