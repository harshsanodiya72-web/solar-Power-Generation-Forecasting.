"""Feature engineering - training aur prediction dono yahi use karte hain,
taaki dono jagah same input bane (training/serving skew na ho)."""
import numpy as np
import pandas as pd
from app import config

FEATURE_COLS = config.WEATHER_FEATURES + ["hour_sin", "hour_cos", "doy_sin", "doy_cos"]


def add_time_features(df: pd.DataFrame) -> pd.DataFrame:
    """Hour/day ko sin-cos me badalte hain: 23:00 aur 00:00 paas-paas rehte hain."""
    df = df.copy()
    h = df["ts"].dt.hour
    d = df["ts"].dt.day_of_year
    df["hour_sin"] = np.sin(2 * np.pi * h / 24)
    df["hour_cos"] = np.cos(2 * np.pi * h / 24)
    df["doy_sin"] = np.sin(2 * np.pi * d / 365.25)
    df["doy_cos"] = np.cos(2 * np.pi * d / 365.25)
    return df


def make_windows(df: pd.DataFrame, X_scaled: np.ndarray, y: np.ndarray | None, stride=1):
    """Sliding window: [PAST+FUTURE] ghante ka weather -> aakhri FUTURE ghanton ki power."""
    P, F = config.PAST_HOURS, config.FUTURE_HOURS
    L = P + F
    idx = np.arange(0, len(df) - L + 1, stride)
    X = np.stack([X_scaled[i:i + L] for i in idx])
    Y = np.stack([y[i + P:i + L] for i in idx]) if y is not None else None
    ends = df["ts"].values[idx + P]   # forecast ki starting time
    return X, Y, ends
