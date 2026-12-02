import type { BookNumbers } from "../api";
import { parseLine } from "./props";

/** Sportsbook math for numbers a person types in. Probabilities are 0 to 1; odds are American. */

/** "+110", "-110", "−110" or "110" as American odds. Anything between -100 and +100 isn't valid. */
export function parseOdds(input: string): number | null {
  const t = input.trim().replace("−", "-");
  if (!/^[+-]?\d+$/.test(t)) return null;
  const n = Number(t);
  return Math.abs(n) >= 100 ? n : null;
}

/** A spread as typed: "-2.5", "+2.5", "2.5" or "PK". */
export function parseSpread(input: string): number | null {
  const t = input.trim().replace("−", "-");
  if (/^(pk|pick|pick'?em)$/i.test(t)) return 0;
  if (!/^[+-]?\d+(\.\d+)?$/.test(t)) return null;
  return Number(t);
}

export function impliedProb(american: number): number {
  return american < 0 ? -american / (-american + 100) : 100 / (american + 100);
}

/** The two sides' chances with the book's margin taken out in proportion. */
export function noVig(a: number, b: number): [number, number] {
  const pa = impliedProb(a);
  const pb = impliedProb(b);
  return [pa / (pa + pb), pb / (pa + pb)];
}

/** Expected profit per $1 staked, if the true chance of winning is `p`. */
export function evPerUnit(p: number, american: number): number {
  const win = american > 0 ? american / 100 : 100 / -american;
  return p * win - (1 - p);
}

export interface PropPick {
  side: "Over" | "Under";
  modelProb: number;
  bookProb: number;
  price: number;
  edge: number;
  ev: number;
  vigRemoved: boolean;
}

/**
 * The side of a prop the model likes more than the book does. With both prices the book's chance has its
 * vig removed; with one price it is the raw implied chance, which overstates it a little.
 */
export function propPick(pOver: number, over: number | null, under: number | null): PropPick | null {
  if (over === null && under === null) return null;
  let bookOver: number | null = null;
  let bookUnder: number | null = null;
  const vigRemoved = over !== null && under !== null;
  if (over !== null && under !== null) [bookOver, bookUnder] = noVig(over, under);
  else if (over !== null) bookOver = impliedProb(over);
  else if (under !== null) bookUnder = impliedProb(under!);
  const sides: PropPick[] = [];
  if (bookOver !== null && over !== null) sides.push({ side: "Over", modelProb: pOver, bookProb: bookOver, price: over, edge: pOver - bookOver, ev: evPerUnit(pOver, over), vigRemoved });
  if (bookUnder !== null && under !== null) sides.push({ side: "Under", modelProb: 1 - pOver, bookProb: bookUnder, price: under, edge: 1 - pOver - bookUnder, ev: evPerUnit(1 - pOver, under), vigRemoved });
  return sides.sort((a, b) => b.edge - a.edge)[0] ?? null;
}

export const EMPTY_BOOK = { spread: "", spreadHome: "", spreadAway: "", mlHome: "", mlAway: "", total: "", over: "", under: "" };
export type BookFields = typeof EMPTY_BOOK;

/** Typed-in sportsbook numbers as the API's parameters; anything blank or unreadable is left out. */
export function bookNumbers(t: BookFields): BookNumbers {
  const out: BookNumbers = {};
  const spread = t.spread.trim() === "" ? null : parseSpread(t.spread);
  if (spread !== null) out.home_spread = spread;
  const set = (key: keyof BookNumbers, text: string, parse: (s: string) => number | null) => {
    const v = text.trim() === "" ? null : parse(text);
    if (v !== null) out[key] = v;
  };
  set("home_spread_odds", t.spreadHome, parseOdds);
  set("away_spread_odds", t.spreadAway, parseOdds);
  set("home_moneyline", t.mlHome, parseOdds);
  set("away_moneyline", t.mlAway, parseOdds);
  set("total", t.total, parseLine);
  set("over_odds", t.over, parseOdds);
  set("under_odds", t.under, parseOdds);
  return out;
}

