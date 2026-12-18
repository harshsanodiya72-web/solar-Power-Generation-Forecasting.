"""Open-Meteo live weather + forecast (free, no API key).
Docs: https://open-meteo.com/en/docs"""
import time
from datetime import date
import pandas as pd
import requests
from fastapi import HTTPException
from .. import config

URL = "https://api.open-meteo.com/v1/forecast"
_cache: dict = {"t": 0, "data": None}
TTL = 600  # 10 min cache - API ko baar-baar hit nahi karna

WMO = {0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog",
       48: "Rime fog", 51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle",
       61: "Light rain", 63: "Rain", 65: "Heavy rain", 80: "Rain showers",
       81: "Rain showers", 82: "Violent showers", 95: "Thunderstorm", 96: "Thunderstorm + hail",
       99: "Thunderstorm + hail"}


def fetch_raw(force=False) -> dict:
    """Past 3 din + next 3 din ka hourly weather, current weather, 7-day daily forecast."""
    if not force and _cache["data"] and time.time() - _cache["t"] < TTL:
        return _cache["data"]
    params = dict(
        latitude=config.PLANT_LAT, longitude=config.PLANT_LON, timezone=config.TIMEZONE,
        past_days=3, forecast_days=7,
        hourly=",".join(config.WEATHER_FEATURES + ["weather_code", "direct_radiation"]),
        current="temperature_2m,relative_humidity_2m,cloud_cover,shortwave_radiation,"
                "wind_speed_10m,weather_code,is_day",
        daily="temperature_2m_max,temperature_2m_min,sunshine_duration,"
              "shortwave_radiation_sum,weather_code,sunrise,sunset,precipitation_sum",
    )
    try:
        r = requests.get(URL, params=params, timeout=15)
        r.raise_for_status()
        data = r.json()
    except requests.RequestException as exc:
        if _cache["data"]:           # stale cache better than error
            return _cache["data"]
        raise HTTPException(502, f"Weather API unavailable: {exc}") from exc
    _cache.update(t=time.time(), data=data)
    return data


def current() -> dict:
    d = fetch_raw()
    c = d["current"]
    return {
        "time": c["time"], "temperature": c["temperature_2m"], "humidity": c["relative_humidity_2m"],
        "cloud_cover": c["cloud_cover"], "radiation": c["shortwave_radiation"],
        "wind_speed": c["wind_speed_10m"], "is_day": bool(c["is_day"]),
        "condition": WMO.get(c["weather_code"], "Unknown"),
        "sunrise": d["daily"]["sunrise"][3], "sunset": d["daily"]["sunset"][3],
        "location": config.PLANT_NAME,
    }


def daily_forecast() -> list[dict]:
    d = fetch_raw()["daily"]
    out = []
    for i, day in enumerate(d["time"]):
        if i < 3:       # pehle 3 din past hain
            continue
        out.append({
            "date": day, "t_max": d["temperature_2m_max"][i], "t_min": d["temperature_2m_min"][i],
            "sunshine_hours": round((d["sunshine_duration"][i] or 0) / 3600, 1),
            "radiation_mj": d["shortwave_radiation_sum"][i],
            "rain_mm": d["precipitation_sum"][i],
            "condition": WMO.get(d["weather_code"][i], "Unknown"),
        })
    return out


ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"


def _frame(h: dict) -> pd.DataFrame:
    df = pd.DataFrame(h)
    df["ts"] = pd.to_datetime(df.pop("time"))
    return df


def fetch_archive(start: date, end: date) -> pd.DataFrame:
    """Observed (ERA5) weather, lag ~5 din."""
    params = dict(latitude=config.PLANT_LAT, longitude=config.PLANT_LON, timezone=config.TIMEZONE,
                  start_date=start.isoformat(), end_date=end.isoformat(),
                  hourly=",".join(config.WEATHER_FEATURES))
    r = requests.get(ARCHIVE_URL, params=params, timeout=90)
    r.raise_for_status()
    return _frame(r.json()["hourly"])


def fetch_recent(past_days: int = 14, forecast_days: int = 7) -> pd.DataFrame:
    """Pichhle kuch din + aane wale din ka weather (forecast API)."""
    params = dict(latitude=config.PLANT_LAT, longitude=config.PLANT_LON, timezone=config.TIMEZONE,
                  past_days=past_days, forecast_days=forecast_days,
                  hourly=",".join(config.WEATHER_FEATURES))
    r = requests.get(URL, params=params, timeout=30)
    r.raise_for_status()
    return _frame(r.json()["hourly"])
