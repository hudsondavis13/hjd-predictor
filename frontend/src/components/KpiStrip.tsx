import type { Kpis } from "../lib/stats";
import { fmtMoney, fmtPct, fmtPts, fmtSignedMoney, fmtSignedPct } from "../lib/format";

function tone(n: number | null): string {
  if (n === null || n === 0) return "";
  return n > 0 ? " is-pos" : " is-neg";
}

interface TileProps {
  label: string;
  value: string;
  detail: string;
  signed?: number | null;
  title?: string;
}

function Tile({ label, value, detail, signed = null, title }: TileProps) {
  return (
    <div title={title}>
      <p className="kpi-label">{label}</p>
      <p className={`kpi-value${tone(signed)}`}>{value}</p>
      <p className="kpi-detail">{detail}</p>
    </div>
  );
}

export function KpiStrip({ kpis }: { kpis: Kpis }) {
  return (
    <div className="kpis">
      <Tile
        label="Profit"
        value={fmtSignedMoney(kpis.profit)}
        detail={`on ${fmtMoney(kpis.staked)} staked`}
        signed={kpis.profit}
      />
      <Tile
        label="Return on stake"
        value={fmtSignedPct(kpis.roi)}
        detail={`${kpis.settled.toLocaleString("en-US")} settled bets`}
        signed={kpis.roi}
      />
      <Tile
        label="Win rate"
        value={fmtPct(kpis.winRate)}
        detail={`${kpis.wins}–${kpis.losses}–${kpis.pushes} (W–L–P)`}
      />
      <Tile
        label="Average CLV"
        value={kpis.avgClv === null ? "—" : fmtPts(kpis.avgClv * 100)}
        detail="price vs. the closing line"
        signed={kpis.avgClv}
        title="Closing line value: how much better the price you took was than the final market price, in percentage points of win probability."
      />
      <Tile
        label="Bets beating the close"
        value={kpis.beatCloseRate === null ? "—" : fmtPct(kpis.beatCloseRate, 0)}
        detail={`of ${kpis.clvSample.toLocaleString("en-US")} bets with a closing line`}
      />
    </div>
  );
}
