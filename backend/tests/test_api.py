"""Run: cd backend && python -m pytest -q   (pehle dataset + model ban chuka hona chahiye)"""
import numpy as np
import pytest
from fastapi.testclient import TestClient
from app.main import app
from ml.features import add_time_features, make_windows, FEATURE_COLS
from app import config


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health(client):
    r = client.get("/api/health"); assert r.status_code == 200
    j = r.json(); assert j["history_rows"] > 40000 and j["model_loaded"]


def test_overview(client):
    j = client.get("/api/stats/overview").json()
    assert j["total_energy_mwh"] > 0 and len(j["last_30_days"]) == 30


def test_forecast_is_real_model_output(client):
    j = client.get("/api/forecast/next24?save=false").json()
    assert len(j["hours"]) == 24
    kw = [h["predicted_kw"] for h in j["hours"]]
    assert all(0 <= k <= config.PLANT_CAPACITY_KWP for k in kw)
    assert max(kw) > 0 and kw[0] == kw[0]
    # raat ko generation ~0 honi chahiye (physics sanity check)
    for h in j["hours"]:
        if h["radiation"] == 0:
            assert h["predicted_kw"] < 0.05 * config.PLANT_CAPACITY_KWP


def test_compare_ok_and_validation(client):
    r = client.get("/api/compare", params={"start": "2023-06-01", "end": "2023-06-07"})
    assert r.status_code == 200 and r.json()["metrics"]["mae_kw"] >= 0
    assert client.get("/api/compare", params={"start": "2023-06-10", "end": "2023-06-01"}).status_code == 422
    assert client.get("/api/compare", params={"start": "bad", "end": "2023-06-01"}).status_code == 422
    assert client.get("/api/compare", params={"start": "2010-01-01", "end": "2010-01-05"}).status_code == 404


def test_reports(client):
    assert len(client.get("/api/reports/monthly", params={"year": 2023}).json()["rows"]) == 12
    assert client.get("/api/reports/monthly", params={"year": 1800}).status_code == 422
    d = client.get("/api/reports/daily", params={"start": "2023-01-01", "end": "2023-01-10"}).json()
    assert len(d["rows"]) == 10


def test_history_filters(client):
    j = client.get("/api/history", params={"search": "2023-06", "min_kw": 100, "page_size": 10}).json()
    assert j["total"] > 0 and all(i["ts"].startswith("2023-06") and i["power_kw"] >= 100 for i in j["items"])
    assert client.get("/api/history", params={"search": "drop table"}).status_code == 422
    assert client.get("/api/history", params={"page": 0}).status_code == 422
    assert client.get("/api/history", params={"sort": "evil"}).status_code == 422


def test_weather(client):
    w = client.get("/api/weather/current").json()
    assert -10 < w["temperature"] < 60 and 0 <= w["humidity"] <= 100
    assert len(client.get("/api/weather/forecast").json()["daily"]) == 7


def test_model_quality(client):
    m = client.get("/api/model/metrics").json()
    assert m["model"]["r2"] > 0.85
    assert m["model"]["mae_kw"] < m["baseline_persistence"]["mae_kw"]   # baseline se behtar


def test_windows_shape():
    import pandas as pd
    ts = pd.date_range("2020-01-01", periods=200, freq="h")
    df = add_time_features(pd.DataFrame({"ts": ts, **{c: 1.0 for c in config.WEATHER_FEATURES}}))
    X, Y, _ = make_windows(df, df[FEATURE_COLS].values, np.arange(200.0))
    assert X.shape[1:] == (72, len(FEATURE_COLS)) and Y.shape[1] == 24


def test_five_day_forecast(client):
    j = client.get("/api/forecast/days", params={"days": 5}).json()
    assert len(j["daily"]) == 5 and len(j["hours"]) == 120
    assert all(0 < d["total_kwh"] < config.PLANT_CAPACITY_KWP * 24 for d in j["daily"])
    assert client.get("/api/forecast/days", params={"days": 9}).status_code == 422


def test_data_is_up_to_date(client):
    from datetime import datetime, timedelta
    end = datetime.fromisoformat(client.get("/api/plant").json()["data_end"])
    assert datetime.now() - end < timedelta(hours=26)
