import { describe, expect, it } from "vitest";
import {
  MINUS,
  fmtAxisMoney,
  fmtMoney,
  fmtOdds,
  fmtPct,
  fmtPts,
  fmtSignedMoney,
  fmtSignedPct,
  fmtSignedTick,
  parseDay,
  parseOdds,
} from "./format";

describe("money", () => {
  it("formats positive and negative amounts with a true minus sign", () => {
    expect(fmtMoney(1234)).toBe("$1,234");
    expect(fmtMoney(-1234)).toBe(`${MINUS}$1,234`);
    expect(fmtMoney(12.5, 2)).toBe("$12.50");
  });

  it("never shows a negative zero", () => {
    expect(fmtMoney(-0.2)).toBe("$0");
    expect(fmtSignedMoney(-0.001, 2)).toBe("$0.00");
  });

  it("signs profit", () => {
    expect(fmtSignedMoney(25)).toBe("+$25");
    expect(fmtSignedMoney(-483.21, 2)).toBe(`${MINUS}$483.21`);
  });

  it("goes compact on axes only once values are large", () => {
    expect(fmtAxisMoney(1000)).toBe("$1,000");
    expect(fmtAxisMoney(12_000)).toBe("$12K");
    expect(fmtAxisMoney(2_500_000)).toBe("$2.5M");
    expect(fmtAxisMoney(-12_000)).toBe(`${MINUS}$12K`);
  });
});

describe("percentages and points", () => {
  it("formats shares", () => {
    expect(fmtPct(0.4011)).toBe("40.1%");
    expect(fmtPct(0.4011, 0)).toBe("40%");
  });

  it("signs ROI and edge", () => {
    expect(fmtSignedPct(0.0425)).toBe("+4.3%");
    expect(fmtSignedPct(-0.0726)).toBe(`${MINUS}7.3%`);
    expect(fmtSignedPct(0)).toBe("0.0%");
  });

  it("signs closing line value in points", () => {
    expect(fmtPts(0.031)).toBe("+0.03 pts");
    expect(fmtPts(-1.2)).toBe(`${MINUS}1.20 pts`);
    expect(fmtPts(0.001)).toBe("0.00 pts");
  });

  it("labels axis ticks", () => {
    expect(fmtSignedTick(0)).toBe("0");
    expect(fmtSignedTick(2)).toBe("+2");
    expect(fmtSignedTick(-3)).toBe(`${MINUS}3`);
  });
});

describe("odds", () => {
  it("formats American odds", () => {
    expect(fmtOdds(150)).toBe("+150");
    expect(fmtOdds(-110)).toBe(`${MINUS}110`);
  });

  it("parses typed odds", () => {
    expect(parseOdds("-110")).toBe(-110);
    expect(parseOdds(`${MINUS}110`)).toBe(-110);
    expect(parseOdds("+150")).toBe(150);
    expect(parseOdds(" 200 ")).toBe(200);
  });

  it("rejects anything that is not valid American odds", () => {
    expect(parseOdds("")).toBeNull();
    expect(parseOdds("-50")).toBeNull(); // between -100 and +100 does not exist
    expect(parseOdds("abc")).toBeNull();
    expect(parseOdds("1.5")).toBeNull();
  });
});

describe("dates", () => {
  it("parses a plain date as the same calendar day in any timezone", () => {
    const d = parseDay("2025-09-07");
    expect(d.getFullYear()).toBe(2025);
    expect(d.getMonth()).toBe(8);
    expect(d.getDate()).toBe(7);
  });
});
