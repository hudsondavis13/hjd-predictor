import { useEffect, useMemo, useState } from "react";
import type { Bet, Result } from "../api";
import { fmtDate, fmtMoney, fmtOdds, fmtPts, fmtSignedMoney, fmtSignedPct } from "../lib/format";

type SortKey = "placed_on" | "selection" | "odds" | "closing_odds" | "clv" | "edge" | "stake" | "result" | "profit";

const COLUMNS: { key: SortKey; label: string; numeric: boolean }[] = [
  { key: "placed_on", label: "Date", numeric: false },
  { key: "selection", label: "Pick", numeric: false },
  { key: "odds", label: "Odds", numeric: true },
  { key: "closing_odds", label: "Closing odds", numeric: true },
  { key: "clv", label: "CLV", numeric: true },
  { key: "edge", label: "Model edge", numeric: true },
  { key: "stake", label: "Stake", numeric: true },
  { key: "result", label: "Result", numeric: false },
  { key: "profit", label: "Profit", numeric: true },
];

const PAGE_SIZE = 12;

const RESULT_LABEL: Record<Result, string> = { win: "Win", loss: "Loss", push: "Push", pending: "Pending" };

/** Every result pairs an icon with a word, so color is never the only signal. */
function ResultBadge({ result }: { result: Result }) {
  return (
    <span className={`badge badge--${result}`}>
      <svg viewBox="0 0 16 16" aria-hidden="true">
        {result === "win" && <path d="M3 8.5l3.2 3.2L13 5" />}
        {result === "loss" && <path d="M4 4l8 8M12 4l-8 8" />}
        {result === "push" && <path d="M3.5 8h9" />}
        {result === "pending" && <circle cx="8" cy="8" r="4.5" />}
      </svg>
      {RESULT_LABEL[result]}
    </span>
  );
}

function compare(a: Bet, b: Bet, key: SortKey): number {
  const av = a[key];
  const bv = b[key];
  if (av === null && bv === null) return 0;
  if (av === null) return 1; // missing values sort last in either direction
  if (bv === null) return -1;
  if (typeof av === "number" && typeof bv === "number") return av - bv;
  return String(av).localeCompare(String(bv));
}

function tone(n: number | null): string {
  if (n === null || n === 0) return "";
  return n > 0 ? "is-pos" : "is-neg";
}

export function BetsTable({ bets }: { bets: Bet[] }) {
  const [sortKey, setSortKey] = useState<SortKey>("placed_on");
  const [dir, setDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(0);

  useEffect(() => setPage(0), [bets]);

  const sorted = useMemo(() => {
    const rows = [...bets].sort((a, b) => {
      const av = a[sortKey];
      const bv = b[sortKey];
      if (av === null || bv === null) return compare(a, b, sortKey); // nulls stay last
      return dir === "asc" ? compare(a, b, sortKey) : compare(b, a, sortKey);
    });
    return rows;
  }, [bets, sortKey, dir]);

  const pages = Math.max(1, Math.ceil(sorted.length / PAGE_SIZE));
  const current = Math.min(page, pages - 1);
  const visible = sorted.slice(current * PAGE_SIZE, (current + 1) * PAGE_SIZE);

  function sortBy(key: SortKey) {
    if (key === sortKey) setDir((d) => (d === "asc" ? "desc" : "asc"));
    else {
      setSortKey(key);
      setDir(key === "selection" || key === "result" ? "asc" : "desc");
    }
  }

  return (
    <div>
      <div className="table-wrap">
        <table className="data-table">
          <caption className="sr-only">Bets, sortable by column</caption>
          <thead>
            <tr>
              {COLUMNS.map((c) => (
                <th
                  key={c.key}
                  scope="col"
                  className={c.numeric ? "num" : undefined}
                  aria-sort={c.key === sortKey ? (dir === "asc" ? "ascending" : "descending") : "none"}
                >
                  <button type="button" className="sort" onClick={() => sortBy(c.key)}>
                    {c.label}
                    <span className="sort-arrow" aria-hidden="true">
                      {c.key === sortKey ? (dir === "asc" ? "↑" : "↓") : ""}
                    </span>
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visible.map((b) => (
              <tr key={b.id}>
                <td>{fmtDate(b.placed_on)}</td>
                <td>{b.selection}</td>
                <td className="num">{fmtOdds(b.odds)}</td>
                <td className="num">{b.closing_odds === null ? "—" : fmtOdds(b.closing_odds)}</td>
                <td className={`num ${tone(b.clv)}`}>{b.clv === null ? "—" : fmtPts(b.clv * 100)}</td>
                <td className={`num ${tone(b.edge)}`}>{b.edge === null ? "—" : fmtSignedPct(b.edge)}</td>
                <td className="num">{fmtMoney(b.stake, 2)}</td>
                <td>
                  <ResultBadge result={b.result} />
                </td>
                <td className={`num ${tone(b.profit)}`}>{b.profit === null ? "—" : fmtSignedMoney(b.profit, 2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="pager">
        <span>
          {sorted.length === 0
            ? "No bets"
            : `Showing ${current * PAGE_SIZE + 1}–${Math.min(sorted.length, (current + 1) * PAGE_SIZE)} of ${sorted.length.toLocaleString("en-US")}`}
        </span>
        <div className="pager-buttons">
          <button type="button" disabled={current === 0} onClick={() => setPage(current - 1)}>
            Previous
          </button>
          <button type="button" disabled={current >= pages - 1} onClick={() => setPage(current + 1)}>
            Next
          </button>
        </div>
      </div>
    </div>
  );
}
