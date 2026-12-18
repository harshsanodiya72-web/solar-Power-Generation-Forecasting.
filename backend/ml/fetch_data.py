"""Dataset download.
Sources (dono free, bina API key):
 1. PVGIS (EU JRC) - hourly PV power output (P) of a 1 kWp c-Si system, ERA5 satellite/reanalysis based.
    https://re.jrc.ec.europa.eu/pvg_tools/en/
 2. Open-Meteo Historical Weather API (ERA5) - temperature, humidity, cloud cover, radiation, wind.
    https://open-meteo.com/en/docs/historical-weather-api
Dono ko timestamp par merge karke data/processed/solar_hourly.csv banta hai."""
import sys
import pandas as pd
import requests
from app import config

START_YEAR, END_YEAR = 2019, 2023


def fetch_pvgis() -> pd.DataFrame:
    url = "https://re.jrc.ec.europa.eu/api/v5_3/seriescalc"
    params = dict(lat=config.PLANT_LAT, lon=config.PLANT_LON, startyear=START_YEAR,
                  endyear=END_YEAR, pvcalculation=1, peakpower=1, loss=14,
                  outputformat="json", angle=25, aspect=0)  # 25 deg tilt, south facing
    r = requests.get(url, params=params, timeout=180)
    r.raise_for_status()
    df = pd.DataFrame(r.json()["outputs"]["hourly"])
    # PVGIS time = UTC, hour ke beech (HH:30). +5:30 karke IST hour label milta hai.
    df["ts"] = pd.to_datetime(df["time"], format="%Y%m%d:%H%M") + pd.Timedelta(hours=5, minutes=30)
    df["ts"] = df["ts"].dt.round("h")
    df["power_kw"] = df["P"] / 1000.0 * config.PLANT_CAPACITY_KWP   # W per kWp -> kW of plant
    return df[["ts", "power_kw"]]


def fetch_weather() -> pd.DataFrame:
    url = "https://archive-api.open-meteo.com/v1/archive"
    params = dict(latitude=config.PLANT_LAT, longitude=config.PLANT_LON,
                  start_date=f"{START_YEAR}-01-01", end_date=f"{END_YEAR}-12-31",
                  hourly=",".join(config.WEATHER_FEATURES), timezone=config.TIMEZONE)
    r = requests.get(url, params=params, timeout=180)
    r.raise_for_status()
    h = r.json()["hourly"]
    df = pd.DataFrame(h).rename(columns={"time": "ts"})
    df["ts"] = pd.to_datetime(df["ts"])
    return df


def main():
    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    config.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    print("Downloading PVGIS ...")
    pv = fetch_pvgis()
    pv.to_csv(config.RAW_DIR / "pvgis_power.csv", index=False)
    print("Downloading Open-Meteo weather ...")
    wx = fetch_weather()
    wx.to_csv(config.RAW_DIR / "openmeteo_weather.csv", index=False)
    df = wx.merge(pv, on="ts", how="inner").sort_values("ts").drop_duplicates("ts")
    df = df.dropna()
    df["power_kw"] = df["power_kw"].clip(lower=0)
    out = config.PROCESSED_DIR / "solar_hourly.csv"
    df.to_csv(out, index=False)
    print(f"Saved {len(df)} rows -> {out}  ({df.ts.min()} .. {df.ts.max()})")


if __name__ == "__main__":
    sys.path.insert(0, str(config.ROOT / "backend"))
    main()
