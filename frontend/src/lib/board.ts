import type { BoardEntry, Edge, KeyInjury, ModelLines, SlateGame } from "../api";
import { MINUS, parseDay } from "./format";
import { teamName } from "./teams";

/** A spread as posted: "−3.5", "+3.5" or "PK". */
export function fmtSpread(n: number | null): string {
  if (n === null) return "—";
  if (n === 0) return "PK";
  return n > 0 ? `+${n}` : `${MINUS}${Math.abs(n)}`;
}

/** The away team's spread is the home spread with the sign flipped. */
export function awaySpread(homeSpread: number | null): number | null {
  return homeSpread === null ? null : homeSpread === 0 ? 0 : -homeSpread;
}

const ROUNDS: Record<string, string> = { WC: "Wild Card", DIV: "Divisional", CON: "Conference", SB: "Super Bowl" };

export function weekLabel(week: number, gameType: string): string {
  return gameType === "REG" ? `Week ${week}` : (ROUNDS[gameType] ?? `Week ${week}`);
}

/** "1:00 PM" from the schedule's 24-hour Eastern kickoff, or "TBD" when none is listed. */
export function fmtKickoff(time: string | null): string {
  if (!time) return "TBD";
  const [h, m] = time.split(":").map(Number);
  if (Number.isNaN(h) || Number.isNaN(m)) return "TBD";
  const hour = h % 12 === 0 ? 12 : h % 12;
  return `${hour}:${String(m).padStart(2, "0")} ${h >= 12 ? "PM" : "AM"}`;
}

/** "Sunday, Dec 6". */
export function fmtDay(iso: string): string {
  return parseDay(iso).toLocaleDateString("en-US", { weekday: "long", month: "short", day: "numeric" });
}

/** Games grouped by calendar day, in order. */
export function groupByDay(games: SlateGame[]): { day: string; games: SlateGame[] }[] {
  const groups: { day: string; games: SlateGame[] }[] = [];
  for (const g of games) {
    const last = groups[groups.length - 1];
    if (last && last.day === g.gameday) last.games.push(g);
    else groups.push({ day: g.gameday, games: [g] });
  }
  return groups;
}

/** The model's edge on a side has to be at least this big before the page calls it a lean. */
export const LEAN_THRESHOLD = 0.02;

/** Which team the model likes more than the market does, and by how much, or null when it agrees. */
export function moneylineLean(game: { home: string; away: string }, model: ModelLines | null) {
  if (!model || model.home_edge === null || model.away_edge === null) return null;
  const home = model.home_edge >= model.away_edge;
  const edge = home ? model.home_edge : model.away_edge;
  return edge >= LEAN_THRESHOLD ? { team: home ? game.home : game.away, edge } : null;
}

/** "Model likes Chicago Bears by 3.4 points of win probability." */
export function leanSentence(game: { home: string; away: string }, model: ModelLines | null): string {
  const lean = moneylineLean(game, model);
  if (!lean) return "Model and market agree on the moneyline.";
  return `Model likes ${teamName(lean.team)} by ${(lean.edge * 100).toFixed(1)} points of win probability.`;
}

/** A factor as a signed percent for a chip, or null when it is too small to mention. */
export function factorChip(label: string, factor: number): string | null {
  if (Math.abs(factor) < 0.005) return null;
  const pct = (Math.abs(factor) * 100).toFixed(1);
  return `${label} ${factor > 0 ? "+" : MINUS}${pct}%`;
}

export function chipsFor(entry: BoardEntry): string[] {
  return [
    factorChip("matchup", entry.factors.matchup),
    factorChip("role", entry.factors.role),
    factorChip("injuries", entry.factors.injuries),
    factorChip("weather", entry.factors.weather),
  ].filter((c): c is string => c !== null);
}

/** One team's props for a stat, away team first. */
export function splitByTeam(entries: BoardEntry[], away: string, home: string) {
  return [away, home]
    .map((team) => ({ team, entries: entries.filter((e) => e.team === team) }))
    .filter((g) => g.entries.length > 0);
}

export function statusLabel(status: string | null): { short: string; long: string } | null {
  if (status === "Questionable") return { short: "Q", long: "Questionable" };
  if (status === "Doubtful") return { short: "D", long: "Doubtful" };
  return null;
}

/** "Out", "Doubtful" and "Questionable" first, then everyone else the report lists, grouped by team. */
export function injuriesByTeam(injuries: KeyInjury[], away: string, home: string) {
  return [away, home].map((team) => ({ team, items: injuries.filter((i) => i.team === team) }));
}

/** One line on what the player usually does: "Averages 72.4 receiving yards over his last five." */
export function injuryUsage(i: KeyInjury, label: string): string {
  return `Averages ${i.average} ${label.toLowerCase()} over his last five games`;
}

/** What to bet, as a sportsbook slip would say it: "LA +2.5", "PIT moneyline", "Over 42.5". */
export function pickText(e: Pick<Edge, "market" | "pick" | "line">): string {
  if (e.market === "Moneyline") return `${e.pick} moneyline`;
  return `${e.pick} ${e.market === "Spread" ? e.line.replace("-", MINUS) : e.line}`;
}
