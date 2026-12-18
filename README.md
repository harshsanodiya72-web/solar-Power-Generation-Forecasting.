# SolarCast – Solar Power Generation Forecasting (LSTM + FastAPI + MySQL)

B.Tech minor project. Frontend: HTML/CSS/JS (no framework; Chart.js for charts). Backend: Python FastAPI. ML: TensorFlow/Keras LSTM. DB: MySQL (SQLite fallback).

## Architecture

```
Browser (HTML/CSS/JS + Chart.js)
        │  fetch() REST/JSON
        ▼
FastAPI (backend/app)  ──►  Open-Meteo API  (live weather + 7-day forecast)
   │        │
   │        └─► predictor.py ─► LSTM model (models/lstm_solar.keras + scaler.joblib)
   ▼
MySQL: generation_history (43,818 hourly rows), predictions (every forecast run + 2023 backtest)
```

```
project/
├── .env.example          # DB password, plant location/capacity
├── requirements.txt
├── backend/
│   ├── app/              # main.py, config.py, database.py, schemas.py
│   │   ├── routers/api.py        # all REST endpoints
│   │   └── services/             # weather.py, predictor.py, data_loader.py
│   ├── ml/               # fetch_data.py, features.py, train.py
│   ├── scripts/load_db.py
│   └── tests/test_api.py
├── data/{raw,processed}  # downloaded datasets
├── models/               # trained model, scaler, metrics.json
└── frontend/             # index.html, css/style.css, js/{api,charts,app}.js
```

## Datasets (genuine, free, no API key)
| Data | Source |
|---|---|
| Hourly PV power output, 2019–2023 | **PVGIS v5.3**, EU Joint Research Centre (ERA5 based) – https://re.jrc.ec.europa.eu/pvg_tools/en/ |
| Temperature, humidity, cloud cover, radiation, wind (history + live forecast) | **Open-Meteo** – https://open-meteo.com |

**Honest note:** PVGIS output is *modelled* PV generation for a simulated plant (default 1 MWp, Jaipur, 25° tilt, 14% losses), not meter readings from a physical plant. If you have real SCADA data, replace `data/processed/solar_hourly.csv` (columns: `ts, temperature_2m, relative_humidity_2m, cloud_cover, shortwave_radiation, wind_speed_10m, power_kw`) and retrain. Because the label is derived from irradiance, high R² is expected – cite it as such in your report.

## Setup (Windows)
```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env        # then edit DB_PASSWORD (your MySQL root password)
cd backend
python -m ml.fetch_data       # download dataset
python -m ml.train 25         # train LSTM (~5 min CPU)
python -m scripts.load_db     # fill MySQL (database is auto-created)
uvicorn app.main:app --port 8000
```
Open http://127.0.0.1:8000 (API docs: `/docs`). Tests: `cd backend && python -m pytest -q`.

If MySQL is unreachable, the app falls back to SQLite (`data/solar.db`) and the sidebar badge shows `DB: SQLITE`. Set `ALLOW_SQLITE_FALLBACK=false` to force MySQL.

## Data up to today + 5-day forecast
- PVGIS power data ends at 2023-12-31. From 2024 to *now*, `services/recent.py` downloads observed weather (Open-Meteo) and the LSTM **estimates** the generation; rows are stored with `source='estimated'` (history table shows "LSTM estimate"). It runs at server start and every hour in the background.
- `/api/forecast/days?days=5` forecasts today + next 4 days by sliding the 24 h model window over Open-Meteo's forecast weather. Accuracy drops for later days because weather forecasts get less accurate.

## ML model
- Input: 72 h × 9 features = past 48 h weather + next 24 h *forecast* weather + sin/cos of hour & day-of-year.
- Network: LSTM(64) → Dropout(0.2) → LSTM(48) → Cropping1D (keep last 24 steps) → Dense(24) → Dense(1) per step.
- Output: 24 hourly power values. Time-based split: train 2019–2022 (val Oct–Dec 2022), **test 2023**.
- Results (2023, unseen): R² 0.978, MAE 15.4 kW, RMSE 36.4 kW (3.6 % of capacity) vs persistence baseline MAE 22.2 kW. See `models/metrics.json`.

## Main endpoints
`/api/health`, `/api/weather/current`, `/api/weather/forecast`, `/api/forecast/next24`, `/api/compare?start&end`, `/api/reports/daily`, `/api/reports/monthly?year`, `/api/history?search&min_kw&max_cloud&sort&page`, `/api/stats/overview`, `/api/model/metrics`, `/api/predictions/runs`.

## Hinglish code guide (important parts)
- **`config.py`** – saari settings `.env` file se padhta hai, taaki password code me hardcode na ho.
- **`database.py`** – SQLAlchemy me har Python `class` ek table hai. Pehle MySQL try hota hai; fail hua to SQLite chal jata hai. `get_db()` har request ko ek session deta hai aur end me band kar deta hai.
- **`ml/features.py`** – hour (0–23) ko sin/cos me badalte hain taaki model samjhe ki 23:00 aur 00:00 paas-paas hain. `make_windows` 72 ghante ki sliding window banata hai.
- **`ml/train.py`** – data ko *time ke hisab se* todte hain (shuffle nahi) taaki model future ka data train me na dekh le. `StandardScaler` sirf train data par fit hota hai (data leakage se bachne ke liye). `EarlyStopping` overfitting rokta hai.
- **`services/predictor.py`** – live weather API se pichhle 48h + agle 24h lekar scaler se normalize karta hai, model se prediction nikalta hai, aur result DB me save karta hai.
- **`routers/api.py`** – har `@router.get(...)` ek API endpoint hai. `Query(..., ge=1)` input validate karta hai; galat input par 422 error aata hai.
- **`frontend/js/api.js`** – ek `api()` function jo backend ko call karta hai; error aaye to red toast dikhta hai.

## Limitations
- Forecast quality depends on Open-Meteo forecast accuracy; actual-vs-predicted comparison is a backtest on 2023 (not live metered output).
- Chart.js loads from a CDN, so the browser needs internet for charts.
