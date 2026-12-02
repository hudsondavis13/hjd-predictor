import { useId, useState, type ReactNode } from "react";

export interface TableData {
  columns: string[];
  rows: (string | number)[][];
}

/** Plain table used as the accessible twin of every chart. */
export function DataTable({ columns, rows }: TableData) {
  return (
    <div className="table-scroll">
      <table className="data-table">
        <thead>
          <tr>
            {columns.map((c, i) => (
              <th key={c} scope="col" className={i > 0 ? "num" : undefined}>
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, r) => (
            <tr key={r}>
              {row.map((cell, i) => (
                <td key={i} className={i > 0 ? "num" : undefined}>
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

interface Props {
  title: string;
  subtitle?: ReactNode;
  legend?: ReactNode;
  table: TableData;
  busy?: boolean;
  children: ReactNode;
}

/** Title, optional legend, and a chart/table switch shared by every chart. */
export function ChartFrame({ title, subtitle, legend, table, busy, children }: Props) {
  const [view, setView] = useState<"chart" | "table">("chart");
  const bodyId = useId();

  return (
    <figure aria-busy={busy ? true : undefined}>
      <div className="chart-head">
        <div>
          <h3>{title}</h3>
          {subtitle && <p className="chart-sub">{subtitle}</p>}
        </div>
        <button
          type="button"
          className="text-button"
          aria-controls={bodyId}
          onClick={() => setView((v) => (v === "chart" ? "table" : "chart"))}
        >
          {view === "chart" ? "View as table" : "View as chart"}
        </button>
      </div>
      <div id={bodyId} className={`chart-body${busy ? " is-busy" : ""}`}>
        {view === "chart" ? children : <DataTable {...table} />}
      </div>
      {view === "chart" && legend && <div className="legend">{legend}</div>}
    </figure>
  );
}
