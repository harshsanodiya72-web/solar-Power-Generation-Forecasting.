"""Saare REST endpoints."""
from datetime import date, datetime, timedelta
from typing import Optional
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session
from .. import config
from ..database import get_db, Generation, Prediction, DB_KIND
from ..services import weather, predictor

router = APIRouter(prefix="/api")
CO2_KG_PER_KWH = 0.82   # India grid emission factor (CEA CO2 Baseline Database, approx.)


def _data_range(db: Session):
    lo, hi = db.query(func.min(Generation.ts), func.max(Generation.ts)).one()
    if lo is None:
        raise HTTPException(503, "No historical data loaded. Run: python -m ml.fetch_data && python -m scripts.load_db")
    return lo, hi


def _check_range(start: date, end: date):
    if end < start:
        raise HTTPException(422, "end must be >= start")
    if (end - start).days > 3660:
        raise HTTPException(422, "Date range too large (max 10 years)")


def _df(rows, cols):
    return pd.DataFrame(rows, columns=cols)


@router.get("/health")
def health(db: Session = Depends(get_db)):
    n = db.query(func.count(Generation.id)).scalar()
    return {"status": "ok", "database": DB_KIND, "history_rows": n,
            "model_loaded": predictor.model_ready(), "plant": config.PLANT_NAME,
            "capacity_kwp": config.PLANT_CAPACITY_KWP}


@router.get("/plant")
def plant(db: Session = Depends(get_db)):
    lo, hi = _data_range(db)
    return {"name": config.PLANT_NAME, "lat": config.PLANT_LAT, "lon": config.PLANT_LON,
            "capacity_kwp": config.PLANT_CAPACITY_KWP, "data_start": lo.isoformat(),
            "data_end": hi.isoformat()}


# ---------- Weather ----------
@router.get("/weather/current")
def weather_current():
    return weather.current()


@router.get("/weather/forecast")
def weather_forecast():
    return {"daily": weather.daily_forecast()}


# ---------- Forecast ----------
@router.get("/forecast/next24")
def forecast_next24(save: bool = True, db: Session = Depends(get_db)):
    return predictor.forecast_next_24h(db, save=save)


@router.get("/forecast/days")
def forecast_days(days: int = Query(5, ge=1, le=5), save: bool = False, db: Session = Depends(get_db)):
    """Aaj se `days` din ka forecast (default 5)."""
    return predictor.forecast_days(days, db, save=save)


@router.get("/data/refresh")
def data_refresh():
    """Dataset ko abhi 'aaj' tak update karo (normally ye khud hota hai)."""
    from ..services import recent
    return {"added_rows": recent.safe_refresh()}


@router.get("/model/metrics")
def model_metrics():
    return predictor.model_metrics()


@router.get("/predictions/runs")
def prediction_runs(limit: int = Query(10, ge=1, le=100), db: Session = Depends(get_db)):
    rows = (db.query(Prediction.run_id, func.min(Prediction.created_at), func.count(Prediction.id),
                     func.sum(Prediction.predicted_kw))
            .filter(Prediction.run_id != "backtest-2023").group_by(Prediction.run_id)
            .order_by(func.min(Prediction.created_at).desc()).limit(limit).all())
    return [{"run_id": r[0], "created_at": r[1].isoformat(), "hours": r[2], "total_kwh": round(r[3], 1)}
            for r in rows]


# ---------- Overview stats ----------
@router.get("/stats/overview")
def overview(db: Session = Depends(get_db)):
    lo, hi = _data_range(db)
    rows = db.query(Generation.ts, Generation.power_kw).all()
    est = db.query(func.min(Generation.ts)).filter(Generation.source == "estimated").scalar()
    df = _df(rows, ["ts", "kw"])
    df["day"] = df.ts.dt.date
    daily = df.groupby("day").kw.sum()
    total = float(df.kw.sum())
    last30 = daily.tail(30)
    yr = df[df.ts.dt.year == hi.year]
    cf = float(yr.kw.mean() / config.PLANT_CAPACITY_KWP * 100)
    return {
        "total_energy_mwh": round(total / 1000, 1),
        "avg_daily_kwh": round(float(daily.mean()), 1),
        "best_day": {"date": str(daily.idxmax()), "kwh": round(float(daily.max()), 1)},
        "worst_day": {"date": str(daily.idxmin()), "kwh": round(float(daily.min()), 1)},
        "peak_kw": round(float(df.kw.max()), 1),
        "capacity_factor_pct": round(cf, 2),
        "co2_avoided_tonnes": round(total * CO2_KG_PER_KWH / 1000, 1),
        "last_30_days": [{"date": str(d), "kwh": round(float(v), 1)} for d, v in last30.items()],
        "data_end": hi.isoformat(), "rows": len(df),
        "estimated_since": est.isoformat() if est else None,
    }


# ---------- Actual vs Predicted ----------
@router.get("/compare")
def compare(start: date, end: date, db: Session = Depends(get_db)):
    _check_range(start, end)
    if (end - start).days > 92:
        raise HTTPException(422, "Compare range max 92 days (chart readability)")
    s, e = datetime.combine(start, datetime.min.time()), datetime.combine(end + timedelta(days=1), datetime.min.time())
    act = db.query(Generation.ts, Generation.power_kw).filter(Generation.ts >= s, Generation.ts < e).all()
    prd = (db.query(Prediction.target_ts, Prediction.predicted_kw)
           .filter(Prediction.run_id == "backtest-2023", Prediction.target_ts >= s, Prediction.target_ts < e).all())
    if not prd:
        raise HTTPException(404, "No model predictions for this range. Backtest covers 2023 only.")
    a = _df(act, ["ts", "actual_kw"]); p = _df(prd, ["ts", "predicted_kw"])
    m = a.merge(p, on="ts", how="inner")
    err = m.predicted_kw - m.actual_kw
    day = m[m.actual_kw > 1]
    return {
        "metrics": {"mae_kw": round(float(err.abs().mean()), 2),
                    "rmse_kw": round(float((err ** 2).mean() ** .5), 2),
                    "actual_kwh": round(float(m.actual_kw.sum()), 1),
                    "predicted_kwh": round(float(m.predicted_kw.sum()), 1),
                    "energy_error_pct": round(float(err.sum() / max(m.actual_kw.sum(), 1) * 100), 2),
                    "daytime_mape_pct": round(float((err[day.index].abs() / day.actual_kw).mean() * 100), 2) if len(day) else None},
        "series": [{"ts": r.ts.isoformat(), "actual_kw": round(r.actual_kw, 2), "predicted_kw": round(r.predicted_kw, 2)}
                   for r in m.itertuples()],
    }


# ---------- Reports ----------
@router.get("/reports/daily")
def report_daily(start: date, end: date, db: Session = Depends(get_db)):
    _check_range(start, end)
    s, e = datetime.combine(start, datetime.min.time()), datetime.combine(end + timedelta(days=1), datetime.min.time())
    rows = (db.query(Generation.ts, Generation.power_kw, Generation.temperature, Generation.cloud_cover,
                     Generation.radiation).filter(Generation.ts >= s, Generation.ts < e).all())
    if not rows:
        raise HTTPException(404, "No data in this range")
    df = _df(rows, ["ts", "kw", "temp", "cloud", "rad"]); df["date"] = df.ts.dt.date
    g = df.groupby("date").agg(energy_kwh=("kw", "sum"), peak_kw=("kw", "max"),
                               avg_temp=("temp", "mean"), avg_cloud=("cloud", "mean"),
                               rad_kwh_m2=("rad", lambda x: x.sum() / 1000)).round(2).reset_index()
    return {"rows": [{**r, "date": str(r["date"])} for r in g.to_dict("records")],
            "total_kwh": round(float(g.energy_kwh.sum()), 1)}


@router.get("/reports/monthly")
def report_monthly(year: Optional[int] = Query(None, ge=2000, le=2100), db: Session = Depends(get_db)):
    lo, hi = _data_range(db)
    year = year or hi.year
    rows = (db.query(Generation.ts, Generation.power_kw, Generation.temperature, Generation.cloud_cover)
            .filter(Generation.ts >= datetime(year, 1, 1), Generation.ts < datetime(year + 1, 1, 1)).all())
    if not rows:
        raise HTTPException(404, f"No data for {year}")
    df = _df(rows, ["ts", "kw", "temp", "cloud"]); df["month"] = df.ts.dt.month
    df["day"] = df.ts.dt.date
    daily_max = df.groupby("day").kw.sum().groupby(pd.to_datetime(df.groupby("day").ts.first()).dt.month).max()
    g = df.groupby("month").agg(energy_kwh=("kw", "sum"), peak_kw=("kw", "max"),
                                avg_temp=("temp", "mean"), avg_cloud=("cloud", "mean")).round(2)
    g["best_day_kwh"] = daily_max.round(1)
    return {"year": year, "rows": [{"month": int(m), **r} for m, r in g.to_dict("index").items()],
            "total_mwh": round(float(g.energy_kwh.sum() / 1000), 2)}


@router.get("/years")
def years(db: Session = Depends(get_db)):
    lo, hi = _data_range(db)
    return list(range(lo.year, hi.year + 1))


# ---------- History (search/filter/pagination) ----------
@router.get("/history")
def history(start: Optional[date] = None, end: Optional[date] = None,
            min_kw: float = Query(0, ge=0), max_kw: Optional[float] = Query(None, ge=0),
            max_cloud: Optional[float] = Query(None, ge=0, le=100),
            search: Optional[str] = Query(None, max_length=20, description="date text e.g. 2023-06 or 2022-12-25"),
            sort: str = Query("ts", pattern="^(ts|power_kw|temperature|cloud_cover)$"),
            order: str = Query("desc", pattern="^(asc|desc)$"),
            page: int = Query(1, ge=1), page_size: int = Query(25, ge=5, le=200),
            db: Session = Depends(get_db)):
    if start and end:
        _check_range(start, end)
    q = db.query(Generation).filter(Generation.power_kw >= min_kw)
    if start:
        q = q.filter(Generation.ts >= datetime.combine(start, datetime.min.time()))
    if end:
        q = q.filter(Generation.ts < datetime.combine(end + timedelta(days=1), datetime.min.time()))
    if max_kw is not None:
        q = q.filter(Generation.power_kw <= max_kw)
    if max_cloud is not None:
        q = q.filter(Generation.cloud_cover <= max_cloud)
    if search:
        s = search.strip()
        if not all(c.isdigit() or c in "-: " for c in s):
            raise HTTPException(422, "search must look like a date, e.g. 2023-06 or 2023-06-15")
        q = q.filter(func.cast(Generation.ts, __import__("sqlalchemy").String).like(f"{s}%"))
    total = q.count()
    col = getattr(Generation, sort)
    q = q.order_by(col.desc() if order == "desc" else col.asc())
    items = q.offset((page - 1) * page_size).limit(page_size).all()
    return {"total": total, "page": page, "page_size": page_size,
            "pages": max(1, -(-total // page_size)),
            "items": [{"ts": r.ts.isoformat(sep=" "), "power_kw": round(r.power_kw, 2),
                       "temperature": r.temperature, "humidity": r.humidity,
                       "cloud_cover": r.cloud_cover, "radiation": r.radiation,
                       "source": r.source} for r in items]}
