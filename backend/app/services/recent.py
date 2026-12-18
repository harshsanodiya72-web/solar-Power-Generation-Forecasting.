"""Dataset ko 'aaj' tak update karta hai.
PVGIS sirf 2023 tak hai. Uske baad ka weather Open-Meteo se (observed), aur power LSTM se
estimate hota hai -> DB me source='estimated' ke saath save. Startup par + har ghante chalta hai."""
import logging, threading
import pandas as pd
from sqlalchemy import func
from sqlalchemy.orm import Session
from .. import config
from ..database import Generation
from . import weather, predictor

log = logging.getLogger("solar.recent")
_lock = threading.Lock()


def refresh_recent(db: Session) -> int:
    with _lock:
        last = db.query(func.max(Generation.ts)).scalar()
        if last is None or not predictor.model_ready():
            return 0
        now = pd.Timestamp(weather.current()["time"]).floor("h")      # IST abhi
        last = pd.Timestamp(last)
        if last >= now:
            return 0
        start_day = (last + pd.Timedelta(hours=1)).normalize()
        need_from = start_day - pd.Timedelta(hours=config.PAST_HOURS)
        arch_end = now.normalize() - pd.Timedelta(days=8)
        parts = []
        if need_from <= arch_end:
            parts.append(weather.fetch_archive(need_from.date(), arch_end.date()))
        parts.append(weather.fetch_recent(past_days=14, forecast_days=3))
        wx = pd.concat(parts).drop_duplicates("ts", keep="first").sort_values("ts")
        days = list(pd.date_range(start_day, now.normalize(), freq="D"))
        res = predictor.predict_blocks(wx, days)
        w = wx.set_index("ts")
        rows = []
        for d, arr in res.items():
            for h in range(24):
                t = d + pd.Timedelta(hours=h)
                if last < t <= now and t in w.index:
                    r = w.loc[t]
                    rows.append(Generation(
                        ts=t.to_pydatetime(), power_kw=float(arr[h]), temperature=float(r.temperature_2m),
                        humidity=float(r.relative_humidity_2m), cloud_cover=float(r.cloud_cover),
                        radiation=float(r.shortwave_radiation), wind_speed=float(r.wind_speed_10m),
                        source="estimated"))
        db.add_all(rows); db.commit()
        log.info("Added %d estimated rows up to %s", len(rows), now)
        return len(rows)


def safe_refresh() -> int:
    from ..database import SessionLocal
    db = SessionLocal()
    try:
        return refresh_recent(db)
    except Exception:  # noqa: BLE001  - network/API fail hone par app band nahi hona chahiye
        log.exception("Recent data refresh failed")
        return 0
    finally:
        db.close()


def start_background_loop(interval_s: int = 3600):
    def loop():
        import time
        while True:
            safe_refresh()
            time.sleep(interval_s)
    threading.Thread(target=loop, daemon=True, name="recent-refresh").start()
