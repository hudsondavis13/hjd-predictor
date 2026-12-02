"""Walk-forward backtest of player-prop projections. Run `python scripts/fetch_data.py` first."""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import props  # noqa: E402


def main() -> None:
    t = time.time()
    rows = props.load_player_games()
    print(f"Loaded {len(rows):,} player-games in {time.time() - t:.1f}s")
    results = props.backtest_all(rows)
    for name, s in results.items():
        spec = props.MARKETS[name]
        print(f"\n{spec.label}  ({s['n']:,} games, {s['first_season']}-{s['last_season']})")
        print(f"  {'predictor':<14}{'MAE':>8}{'RMSE':>8}")
        for k, e in s["errors"].items():
            print(f"  {k:<14}{e['mae']:>8.2f}{e['rmse']:>8.2f}")
        print(f"  bias {s['bias']:+.2f} | over rate {s['over_rate']:.3f}")
        print(f"  Brier {s['brier']:.4f} (player history only {s['brier_player_only']:.4f}) vs constant {s['brier_constant']:.4f} (skill {s['brier_skill']:+.1%})"
              f" | log loss {s['log_loss']:.4f} vs {s['log_loss_constant']:.4f}")
    out = Path(__file__).resolve().parent.parent / "docs" / "props_backtest.json"
    out.write_text(json.dumps(results, indent=1))
    print(f"\nSaved {out}")


if __name__ == "__main__":
    main()
