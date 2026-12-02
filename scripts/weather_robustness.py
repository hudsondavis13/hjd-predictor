"""How much of the weather gain survives when the weather is a forecast instead of what happened?

The backtest uses recorded conditions. A real forecast is off by a few degrees and miles per hour,
so this reruns it with random error added to every game's temperature and wind (seeded, so the
output is repeatable). Run `python scripts/fetch_data.py` first.
"""

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import props, weather  # noqa: E402

CASES = [("recorded conditions", 0.0, 0.0), ("forecast error 3 mph, 3 F", 3.0, 3.0), ("forecast error 6 mph, 6 F", 6.0, 6.0)]


def with_error(history: dict[str, dict], wind_sd: float, temp_sd: float, seed: int = 7) -> dict[str, dict]:
    rng = random.Random(seed)
    out = {}
    for game_id, wx in history.items():
        wx = dict(wx)
        if wx["wind"] is not None and wind_sd:
            wx["wind"] = max(0.0, wx["wind"] + rng.gauss(0, wind_sd))
        if wx["temp"] is not None and temp_sd:
            wx["temp"] = wx["temp"] + rng.gauss(0, temp_sd)
        out[game_id] = wx
    return out


def main() -> None:
    rows = props.load_player_games()
    history = weather.load_history()
    for market, spec in props.MARKETS.items():
        if not spec.weather:
            print(f"{spec.label}: weather not used")
            continue
        print(spec.label)
        for name, wind_sd, temp_sd in CASES:
            records = props.replay(rows, market, weather=with_error(history, wind_sd, temp_sd))[1]
            mae = lambda col: sum(abs(r[col] - r["actual"]) for r in records) / len(records)  # noqa: E731
            adverse = [r for r in records if r["adverse_weather"]]
            bias = lambda col: sum(r["actual"] - r[col] for r in adverse) / len(adverse)  # noqa: E731
            print(
                f"  {name:28} miss {mae('projection_team'):.3f} -> {mae('projection'):.3f} "
                f"({100 * (1 - mae('projection') / mae('projection_team')):+.2f}%), "
                f"windy/freezing bias {bias('projection_team'):+.1f} -> {bias('projection'):+.1f}"
            )


if __name__ == "__main__":
    main()
