"""Trained LSTM load karke forecast banata hai (next 24h aur next 5 din)."""
import json, sys, uuid
from datetime import datetime
from functools import lru_cache
import numpy as np
import pandas as pd
import joblib
from fastapi import HTTPException
from sqlalchemy.orm import Session
from .. import config
from ..database import Prediction
from . import weather

sys.path.insert(0, str(config.ROOT / "backend"))
from ml.features import add_time_features, FEATURE_COLS   # noqa: E402

MODEL_FILE = config.MODEL_DIR / "lstm_solar.keras"
SCALER_FILE = config.MODEL_DIR / "scaler.joblib"
P, F, CAP = config.PAST_HOURS, config.FUTURE_HOURS, config.PLANT_CAPACITY_KWP


def model_ready() -> bool:
    return MODEL_FILE.exists() and SCALER_FILE.exists()


@lru_cache(maxsize=1)
def _load():
    if not model_ready():
        raise HTTPException(503, "Model not trained yet. Run: python -m ml.train")
    from tensorflow import keras           # lazy import: server jaldi start ho
    return keras.models.load_model(MODEL_FILE, compile=False, safe_mode=False), joblib.load(SCALER_FILE)


def model_metrics() -> dict:
    f = config.MODEL_DIR / "metrics.json"
    if not f.exists():
        raise HTTPException(404, "metrics.json not found - train the model first")
    return json.loads(f.read_text())


def predict_blocks(wx: pd.DataFrame, starts) -> dict:
    """Har start time ke liye 72h window (48 past + 24 future) bana ke model se 24 values.
    Return: {start: np.array(24) kW}. Incomplete window wale start skip hote hain."""
    model, scaler = _load()
    wx = add_time_features(wx.sort_values("ts").drop_duplicates("ts")).set_index("ts")
    X, ok = [], []
    for s in starts:
        w = wx.loc[s - pd.Timedelta(hours=P): s + pd.Timedelta(hours=F - 1)]
        if len(w) != P + F or w[config.WEATHER_FEATURES].isna().any().any():
            continue
        X.append(scaler.transform(w[FEATURE_COLS])); ok.append(s)
    if not X:
        return {}
    pred = np.clip(model.predict(np.stack(X), verbose=0) * CAP, 0, CAP)
    return dict(zip(ok, pred))


def _save(db, run_id, rows):
    db.add_all([Prediction(run_id=run_id, target_ts=r["ts"], predicted_kw=r["predicted_kw"],
                           temperature=r["temperature"], cloud_cover=r["cloud_cover"],
                           radiation=r["radiation"]) for r in rows])
    db.commit()


def forecast_next_24h(db: Session | None = None, save=True) -> dict:
    raw = weather.fetch_raw()["hourly"]
    wx = pd.DataFrame(raw); wx["ts"] = pd.to_datetime(wx["time"])
    now = pd.Timestamp(weather.current()["time"]).ceil("h")     # agla poora ghanta
    res = predict_blocks(wx, [now])
    if now not in res:
        raise HTTPException(502, "Incomplete weather data received for the forecast window")
    pred = res[now]
    fut = wx[(wx.ts >= now) & (wx.ts < now + pd.Timedelta(hours=F))].reset_index(drop=True)
    hours = [{
        "ts": fut.ts[i].isoformat(), "predicted_kw": round(float(pred[i]), 2),
        "temperature": float(fut.temperature_2m[i]), "cloud_cover": float(fut.cloud_cover[i]),
        "radiation": float(fut.shortwave_radiation[i]), "humidity": float(fut.relative_humidity_2m[i]),
    } for i in range(F)]
    run_id = uuid.uuid4().hex[:12]
    if save and db is not None:
        _save(db, run_id, [{"ts": fut.ts[i].to_pydatetime(), **h} for i, h in enumerate(hours)])
    peak = max(hours, key=lambda h: h["predicted_kw"])
    return {"run_id": run_id, "generated_at": datetime.now().isoformat(timespec="seconds"),
            "total_kwh": round(sum(h["predicted_kw"] for h in hours), 1),
            "peak_kw": peak["predicted_kw"], "peak_time": peak["ts"], "hours": hours}


def forecast_days(days: int = 5, db: Session | None = None, save=False) -> dict:
    """Aaj 00:00 se `days` poore calendar din (aaj + agle din). Aaj ke beet chuke ghante bhi
    model estimate dikhate hain (is_past=True)."""
    wx = weather.fetch_recent(past_days=3, forecast_days=max(days + 2, 7))
    cur = weather.current()
    now = pd.Timestamp(cur["time"]).floor("h")
    today = now.normalize()
    starts = [today + pd.Timedelta(days=k) for k in range(days)]
    res = predict_blocks(wx, starts)
    if len(res) != days:
        raise HTTPException(502, "Weather forecast does not cover the full requested period")
    w = wx.set_index("ts")
    hours, daily = [], []
    for s in starts:
        arr = res[s]
        for i in range(F):
            t = s + pd.Timedelta(hours=i); r = w.loc[t]
            hours.append({"ts": t.isoformat(), "predicted_kw": round(float(arr[i]), 2),
                          "temperature": float(r.temperature_2m), "cloud_cover": float(r.cloud_cover),
                          "radiation": float(r.shortwave_radiation), "humidity": float(r.relative_humidity_2m),
                          "is_past": bool(t < now)})
        d = w.loc[s: s + pd.Timedelta(hours=F - 1)]
        daily.append({"date": s.date().isoformat(), "total_kwh": round(float(arr.sum()), 1),
                      "peak_kw": round(float(arr.max()), 1),
                      "avg_cloud": round(float(d.cloud_cover.mean()), 1),
                      "t_max": round(float(d.temperature_2m.max()), 1),
                      "t_min": round(float(d.temperature_2m.min()), 1),
                      "radiation_kwh_m2": round(float(d.shortwave_radiation.sum() / 1000), 2)})
    run_id = uuid.uuid4().hex[:12]
    if save and db is not None:
        _save(db, run_id, [{"ts": datetime.fromisoformat(h["ts"]), **h} for h in hours])
    return {"run_id": run_id, "generated_at": datetime.now().isoformat(timespec="seconds"),
            "now": now.isoformat(), "total_kwh": round(sum(d["total_kwh"] for d in daily), 1),
            "daily": daily, "hours": hours}
