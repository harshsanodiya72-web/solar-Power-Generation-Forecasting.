"""Saari settings ek jagah. .env file se values padhte hain (python-dotenv)."""
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
MODEL_DIR = ROOT / "models"
FRONTEND_DIR = ROOT / "frontend"

DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME", "solar_forecast")
ALLOW_SQLITE_FALLBACK = os.getenv("ALLOW_SQLITE_FALLBACK", "true").lower() == "true"

PLANT_NAME = os.getenv("PLANT_NAME", "Jaipur Solar Plant")
PLANT_LAT = float(os.getenv("PLANT_LAT", "26.91"))
PLANT_LON = float(os.getenv("PLANT_LON", "75.79"))
PLANT_CAPACITY_KWP = float(os.getenv("PLANT_CAPACITY_KWP", "1000"))
TIMEZONE = os.getenv("TIMEZONE", "Asia/Kolkata")

# Model hyper-parameters (training aur inference dono me same hone chahiye)
PAST_HOURS = 48      # model pichhle 48 ghante ka weather dekhta hai
FUTURE_HOURS = 24    # aur agle 24 ghante ka weather forecast
WEATHER_FEATURES = ["temperature_2m", "relative_humidity_2m", "cloud_cover",
                    "shortwave_radiation", "wind_speed_10m"]
