"""Game-day weather: historical conditions for the backtest and a forecast for upcoming games.

History comes from the nflverse games file (`roof`, `temp`, `wind` columns) plus a rain history
downloaded from Open-Meteo's archive (`scripts/fetch_weather_history.py`). Forecasts come from
Open-Meteo (https://open-meteo.com), which is free and needs no key. The model sees weather
through three numbers that work the same way for both sources:

    wind:  how far sustained wind is above 10 mph, in 10 mph units (0 to 2.5)
    cold:  how far the temperature is below 40 F, in 10 degree units (0 to 3)
    wet:   precipitation over the game's hours, in 5 mm (0.2 inch) units (0 to 3)

All are zero for domes and closed roofs, and zero when the conditions are unknown. Rain and snow
both count as precipitation, in water equivalent.
"""

from __future__ import annotations

import csv
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from .data import DEFAULT_PATH as GAMES_PATH

INDOOR_ROOFS = {"dome", "closed"}
WIND_FREE_MPH = 10.0
COLD_FREE_F = 40.0
RAIN_UNIT_MM = 5.0  # a moderate rain over the game is about one unit
RAIN_CLIP = 3.0
PRECIP_PATH = Path(GAMES_PATH).parent / "precip_history.csv"  # where the fetch script writes
FORECAST_DAYS = 16  # Open-Meteo's horizon
GAME_HOURS = 3  # a game spans about this many forecast hours
CACHE_SECONDS = 3 * 3600
FAILURE_CACHE_SECONDS = 300

# Home stadium location (latitude, longitude) and usual roof, by team.
# Retractable roofs are treated as closed, which is how they are used most of the time.
STADIUMS: dict[str, tuple[float, float, str]] = {
    "ARI": (33.5276, -112.2626, "dome"),
    "ATL": (33.7554, -84.4008, "dome"),
    "BAL": (39.2780, -76.6227, "outdoors"),
    "BUF": (42.7738, -78.7870, "outdoors"),
    "CAR": (35.2258, -80.8528, "outdoors"),
    "CHI": (41.8623, -87.6167, "outdoors"),
    "CIN": (39.0955, -84.5161, "outdoors"),
    "CLE": (41.5061, -81.6995, "outdoors"),
    "DAL": (32.7473, -97.0945, "dome"),
    "DEN": (39.7439, -105.0201, "outdoors"),
    "DET": (42.3400, -83.0456, "dome"),
    "GB": (44.5013, -88.0622, "outdoors"),
    "HOU": (29.6847, -95.4107, "dome"),
    "IND": (39.7601, -86.1639, "dome"),
    "JAX": (30.3239, -81.6373, "outdoors"),
    "KC": (39.0489, -94.4839, "outdoors"),
    "LA": (33.9535, -118.3392, "dome"),
    "LAC": (33.9535, -118.3392, "dome"),
    "LV": (36.0909, -115.1833, "dome"),
    "MIA": (25.9580, -80.2389, "outdoors"),
    "MIN": (44.9735, -93.2575, "dome"),
    "NE": (42.0909, -71.2643, "outdoors"),
    "NO": (29.9511, -90.0812, "dome"),
    "NYG": (40.8135, -74.0745, "outdoors"),
    "NYJ": (40.8135, -74.0745, "outdoors"),
    "PHI": (39.9008, -75.1675, "outdoors"),
    "PIT": (40.4468, -80.0158, "outdoors"),
    "SEA": (47.5952, -122.3316, "outdoors"),
    "SF": (37.4030, -121.9700, "outdoors"),
    "TB": (27.9759, -82.5033, "outdoors"),
    "TEN": (36.1665, -86.7713, "outdoors"),
    "WAS": (38.9076, -76.8645, "outdoors"),
}


def wx_features(wx: dict | None) -> tuple[float, float, float]:
    """(wind, cold, wet) inputs for the model, from a weather dict with roof, temp, wind and precip."""
    if not wx or wx.get("roof") in INDOOR_ROOFS:
        return 0.0, 0.0, 0.0
    wind, temp, precip = wx.get("wind"), wx.get("temp"), wx.get("precip")
    w = min(max((wind - WIND_FREE_MPH) / 10.0, 0.0), 2.5) if wind is not None else 0.0
    c = min(max((COLD_FREE_F - temp) / 10.0, 0.0), 3.0) if temp is not None else 0.0
    r = min(max(precip / RAIN_UNIT_MM, 0.0), RAIN_CLIP) if precip is not None else 0.0
    return w, c, r


def _num(value: str) -> float | None:
    return None if value in ("", "NA", None) else float(value)


def load_history(path: Path | str = GAMES_PATH, precip_path: Path | str | None = None) -> dict[str, dict]:
    """Conditions for every game in the nflverse file, keyed by game_id.

    Rain comes from the downloaded precipitation file when it exists; without it `precip` is None
    and the model simply has no rain input.
    """
    out: dict[str, dict] = {}
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            out[row["game_id"]] = {
                "roof": row["roof"] or None, "temp": _num(row["temp"]), "wind": _num(row["wind"]), "precip": None,
            }
    precip_file = Path(precip_path) if precip_path is not None else Path(path).parent / "precip_history.csv"
    if precip_file.exists():
        with open(precip_file, newline="") as f:
            for row in csv.DictReader(f):
                if row["game_id"] in out:
                    out[row["game_id"]]["precip"] = _num(row["precip_mm"])
    return out


def precip_loaded(history: dict[str, dict]) -> bool:
    """True when at least some games have a rain reading."""
    return any(wx.get("precip") is not None for wx in history.values())


# ---------------------------------------------------------------- stadium locations over time

ALIASES = {"OAK": "LV", "SD": "LAC", "STL": "LA", "LAR": "LA"}

# (team, first season, last season, latitude, longitude) for teams that played elsewhere before moving.
MOVED_STADIUMS = [
    ("LV", 0, 2019, 37.7516, -122.2005),  # Oakland Coliseum
    ("LAC", 0, 2016, 32.7831, -117.1196),  # San Diego
    ("LAC", 2017, 2019, 33.8644, -118.2611),  # Carson
    ("LA", 0, 2015, 38.6329, -90.1928),  # St. Louis
    ("LA", 2016, 2019, 34.0141, -118.2879),  # LA Coliseum
    ("MIN", 2014, 2015, 44.9765, -93.2248),  # TCF Bank Stadium
    ("DAL", 0, 2008, 32.8457, -96.9086),  # Texas Stadium
]


def stadium_location(home_team: str, season: int) -> tuple[float, float] | None:
    """Where the home team played that season, or None for an unknown team."""
    team = ALIASES.get(home_team, home_team)
    for t, first, last, lat, lon in MOVED_STADIUMS:
        if t == team and first <= season <= last:
            return lat, lon
    stadium = STADIUMS.get(team)
    return (stadium[0], stadium[1]) if stadium else None


# ---------------------------------------------------------------- historical archive


def archive_url(lat: float, lon: float, start: str, end: str) -> str:
    """Open-Meteo archive request for hourly precipitation between two dates (YYYY-MM-DD, UTC)."""
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start,
        "end_date": end,
        "hourly": "precipitation,snowfall",
        "timezone": "UTC",
    }
    return "https://archive-api.open-meteo.com/v1/archive?" + urlencode(params)


def game_precip(data: dict, kickoff: datetime) -> dict | None:
    """Precipitation (mm, water equivalent) and snowfall (cm) over a game's hours, from an archive response."""
    hourly = data["hourly"]
    index = {t: i for i, t in enumerate(hourly["time"])}
    start = kickoff.replace(minute=0, second=0, microsecond=0)
    stamps = [(start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(GAME_HOURS)]
    idx = [index[t] for t in stamps if t in index]
    if len(idx) < GAME_HOURS:
        return None
    precip = [hourly["precipitation"][i] for i in idx]
    snow = [hourly["snowfall"][i] for i in idx]
    if any(v is None for v in precip):
        return None
    return {"precip": sum(precip), "snow": sum(v or 0.0 for v in snow)}


# ---------------------------------------------------------------- forecast


def kickoff_utc(gameday: str, gametime: str) -> datetime:
    """Kickoff as a UTC time. The schedule lists kickoff in US Eastern time."""
    local = datetime.fromisoformat(f"{gameday}T{gametime or '13:00'}").replace(tzinfo=ZoneInfo("America/New_York"))
    return local.astimezone(timezone.utc)


def _get_json(url: str) -> dict:
    req = Request(url, headers={"User-Agent": "hjd-predictor/0.1 (portfolio project)"})
    with urlopen(req, timeout=8) as resp:
        return json.loads(resp.read())


def _get_json_slow(url: str, retries: int = 4) -> dict:
    """For the one-off history download: longer timeout, and waits out rate limits."""
    for attempt in range(retries):
        try:
            req = Request(url, headers={"User-Agent": "hjd-predictor/0.1 (portfolio project)"})
            with urlopen(req, timeout=60) as resp:
                return json.loads(resp.read())
        except Exception:
            if attempt == retries - 1:
                raise
            time.sleep(15 * (attempt + 1))
    raise RuntimeError("unreachable")


_cache: dict[tuple, tuple[float, dict | None]] = {}


def fetch_forecast(lat: float, lon: float, kickoff: datetime, *, get=None, now=time.time) -> dict | None:
    """Forecast for the hours of a game, or None when it is out of range or the request fails."""
    get = get or _get_json
    today = datetime.now(timezone.utc)
    if not (today - timedelta(hours=1) <= kickoff <= today + timedelta(days=FORECAST_DAYS - 1)):
        return None
    key = (round(lat, 2), round(lon, 2), kickoff.strftime("%Y-%m-%dT%H"))
    hit = _cache.get(key)
    if hit and now() - hit[0] < (CACHE_SECONDS if hit[1] else FAILURE_CACHE_SECONDS):
        return hit[1]

    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": "temperature_2m,wind_speed_10m,wind_gusts_10m,precipitation_probability,precipitation",
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "timezone": "UTC",
        "forecast_days": FORECAST_DAYS,
    }
    try:
        data = get("https://api.open-meteo.com/v1/forecast?" + urlencode(params))
        result = parse_forecast(data, kickoff)
    except Exception:  # network down, bad response, rate limit: the page just shows no forecast
        result = None
    _cache[key] = (now(), result)
    return result


def parse_forecast(data: dict, kickoff: datetime) -> dict | None:
    """Average the hourly forecast over the game's hours."""
    hourly = data["hourly"]
    times = [datetime.fromisoformat(t).replace(tzinfo=timezone.utc) for t in hourly["time"]]
    start = kickoff.replace(minute=0, second=0, microsecond=0)
    wanted = [start + timedelta(hours=h) for h in range(GAME_HOURS)]
    idx = [times.index(t) for t in wanted if t in times]
    if not idx:
        return None

    def avg(name: str) -> float | None:
        vals = [hourly[name][i] for i in idx if hourly.get(name) and hourly[name][i] is not None]
        return sum(vals) / len(vals) if vals else None

    def peak(name: str) -> float | None:
        vals = [hourly[name][i] for i in idx if hourly.get(name) and hourly[name][i] is not None]
        return max(vals) if vals else None

    def total(name: str) -> float | None:
        vals = [hourly[name][i] for i in idx if hourly.get(name) and hourly[name][i] is not None]
        return sum(vals) if vals else None

    return {
        "precip": total("precipitation"),
        "temp": avg("temperature_2m"),
        "wind": avg("wind_speed_10m"),
        "gust": peak("wind_gusts_10m"),
        "precip_chance": peak("precipitation_probability"),
        "source": "Open-Meteo",
    }


def forecast_for_game(game: dict, *, get=None, now=time.time) -> dict | None:
    """Weather for an upcoming schedule row (with team, gameday, gametime, roof, location)."""
    home = game["home_team"]
    stadium = STADIUMS.get(home)
    roof = game.get("roof") or (stadium[2] if stadium else None)
    if stadium is None or game.get("location") == "Neutral":
        return {"roof": roof, "temp": None, "wind": None, "available": False, "reason": "No stadium location for this game."}
    base = {"roof": roof, "stadium_roof_assumed": not game.get("roof")}
    if roof in INDOOR_ROOFS:
        return {**base, "temp": None, "wind": None, "available": True, "indoors": True}
    forecast = fetch_forecast(stadium[0], stadium[1], kickoff_utc(game["gameday"], game["gametime"]), get=get, now=now)
    if forecast is None:
        return {**base, "temp": None, "wind": None, "available": False, "reason": "Forecast not available yet."}
    return {**base, **forecast, "available": True, "indoors": False}
