"""Walk-forward backtest of player-prop projections. Run `python scripts/fetch_data.py` first."""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import injuries, props, snaps, weather  # noqa: E402


def main() -> None:
    t = time.time()
    rows = props.load_player_games()
    print(f"Loaded {len(rows):,} player-games in {time.time() - t:.1f}s")
    history = weather.load_history()
    if not weather.precip_loaded(history):
        print("Rain history not found. Run: python scripts/fetch_weather_history.py\n")
    snap_data, injury_data = snaps.load_snaps(), injuries.load_injuries()
    if not snap_data:
        print("Snap counts not found. Run: python scripts/fetch_snap_counts.py\n")
    if not injury_data["posted"]:
        print("Injury reports not found. Run: python scripts/fetch_injuries.py\n")
    print("Running the walk-forward backtest, about a minute...")
    results = props.backtest_all(rows, weather=history, snaps=snap_data, injuries=injury_data)
    for name, s in results.items():
        spec = props.MARKETS[name]
        print(f"\n{spec.label}  ({s['n']:,} games, {s['first_season']}-{s['last_season']})")
        print(f"  {'predictor':<14}{'MAE':>8}{'RMSE':>8}")
        for k, e in s["errors"].items():
            print(f"  {k:<14}{e['mae']:>8.2f}{e['rmse']:>8.2f}")
        w = s["weather_impact"]
        used = "used" if props.MARKETS[name].weather else "not used"
        print(f"  weather ({used}): {w['adverse_n']:,} windy, freezing or rainy games ({w['adverse_share']:.1%}), "
              f"average miss {w['adverse_mae_without']:.2f} -> {w['adverse_mae_with']:.2f}, "
              f"bias {w['adverse_bias_without']:+.2f}")
        for band in w["wind_bands"] + w["rain_bands"]:
            print(f"    {band['label']:<28} {band['n']:>5,} games, off {band['bias_without']:+6.2f} -> {band['bias_with']:+6.2f}")
        for label, key, no_key in (("role", "snap_impact", "model_no_snap"), ("injuries", "injury_impact", "model_no_injury")):
            gain = 1 - s["errors"]["model"]["mae"] / s["errors"][no_key]["mae"]
            print(f"  {label}: MAE {s['errors'][no_key]['mae']:.3f} -> {s['errors']['model']['mae']:.3f} ({gain:+.2%})")
            for band in s[key]["bands"]:
                if band["label"].startswith(("Steady", "No relevant")):
                    continue
                print(f"    {band['label']:<42} {band['n']:>6,} games, off {band['bias_without']:+6.2f} -> {band['bias_with']:+6.2f}")
        print(f"  bias {s['bias']:+.2f} | over rate {s['over_rate']:.3f}")
        print(f"  Brier {s['brier']:.4f} (player history only {s['brier_player_only']:.4f}) vs constant {s['brier_constant']:.4f} (skill {s['brier_skill']:+.1%})"
              f" | log loss {s['log_loss']:.4f} vs {s['log_loss_constant']:.4f}")
    out = Path(__file__).resolve().parent.parent / "docs" / "props_backtest.json"
    out.write_text(json.dumps(results, indent=1))
    print(f"\nSaved {out}")


if __name__ == "__main__":
    main()
