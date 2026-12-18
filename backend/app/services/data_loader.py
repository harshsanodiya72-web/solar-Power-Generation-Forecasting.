"""CSV -> database. Startup par khali table ho to khud bhar deta hai."""
import logging
import pandas as pd
from sqlalchemy import text
from sqlalchemy.orm import Session
from .. import config
from ..database import Generation, Prediction, engine

log = logging.getLogger("solar.loader")
CSV = config.PROCESSED_DIR / "solar_hourly.csv"
BACKTEST = config.MODEL_DIR / "test_predictions.csv"


def _bulk(df: pd.DataFrame, table: str):
    df.to_sql(table, engine, if_exists="append", index=False, chunksize=5000)


def load_history(db: Session, force=False) -> int:
    if not CSV.exists():
        log.warning("Dataset missing: run python -m ml.fetch_data")
        return 0
    if db.query(Generation).count() > 0 and not force:
        return 0
    if force:
        db.execute(text("DELETE FROM generation_history")); db.commit()
    df = pd.read_csv(CSV, parse_dates=["ts"]).rename(columns={
        "temperature_2m": "temperature", "relative_humidity_2m": "humidity",
        "shortwave_radiation": "radiation", "wind_speed_10m": "wind_speed"})
    _bulk(df[["ts", "power_kw", "temperature", "humidity", "cloud_cover", "radiation", "wind_speed"]],
          "generation_history")
    log.info("Loaded %d history rows", len(df))
    return len(df)


def load_backtest(db: Session, force=False) -> int:
    """2023 ki model predictions (test set) -> predictions table (run_id='backtest-2023')."""
    if not BACKTEST.exists():
        return 0
    exists = db.query(Prediction).filter(Prediction.run_id == "backtest-2023").count()
    if exists and not force:
        return 0
    db.query(Prediction).filter(Prediction.run_id == "backtest-2023").delete(); db.commit()
    df = pd.read_csv(BACKTEST, parse_dates=["ts"]).rename(columns={"ts": "target_ts"})
    df["run_id"] = "backtest-2023"
    df["created_at"] = pd.Timestamp.utcnow().tz_localize(None)
    _bulk(df[["run_id", "created_at", "target_ts", "predicted_kw"]], "predictions")
    return len(df)
