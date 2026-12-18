"""LSTM training.
Input : (72 ghante, 9 features)  = pichhle 48h weather + agle 24h forecast weather + time features
Output: agle 24 ghante ki power (kW)
Split : time-based (shuffle nahi) -> train 2019-2022 (last 10% val), test 2023  [data leakage se bachne ke liye]"""
import json, sys
import joblib
import numpy as np
import pandas as pd
import tensorflow as tf
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from tensorflow import keras
from tensorflow.keras import layers
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
from app import config
from ml.features import add_time_features, make_windows, FEATURE_COLS

tf.keras.utils.set_random_seed(42)
FUT = config.FUTURE_HOURS


def build_model(n_feat: int) -> keras.Model:
    inp = keras.Input(shape=(config.PAST_HOURS + FUT, n_feat))
    x = layers.LSTM(64, return_sequences=True)(inp)
    x = layers.Dropout(0.2)(x)
    x = layers.LSTM(48, return_sequences=True)(x)
    x = layers.Cropping1D((config.PAST_HOURS, 0))(x)   # pehle 48 steps hata do, aakhri 24 rakho
    x = layers.TimeDistributed(layers.Dense(24, activation="relu"))(x)
    out = layers.TimeDistributed(layers.Dense(1, activation="relu"))(x)  # power >= 0
    out = layers.Reshape((FUT,))(out)
    m = keras.Model(inp, out)
    m.compile(optimizer=keras.optimizers.Adam(1e-3), loss="mse", metrics=["mae"])
    return m


def metrics(y_true, y_pred, cap):
    mae = mean_absolute_error(y_true.ravel(), y_pred.ravel())
    rmse = float(np.sqrt(mean_squared_error(y_true.ravel(), y_pred.ravel())))
    r2 = r2_score(y_true.ravel(), y_pred.ravel())
    return dict(mae_kw=round(float(mae), 2), rmse_kw=round(rmse, 2), r2=round(float(r2), 4),
                nrmse_pct=round(rmse / cap * 100, 2))


def main(epochs=25):
    df = pd.read_csv(config.PROCESSED_DIR / "solar_hourly.csv", parse_dates=["ts"])
    df = add_time_features(df).sort_values("ts").reset_index(drop=True)
    cap = config.PLANT_CAPACITY_KWP
    train_df = df[df.ts < "2023-01-01"]
    scaler = StandardScaler().fit(train_df[FEATURE_COLS])           # sirf train par fit
    X_all = scaler.transform(df[FEATURE_COLS])
    y_all = (df["power_kw"].values / cap)                           # 0..1 (capacity factor)
    Xw, Yw, ends = make_windows(df, X_all, y_all)
    ends = pd.to_datetime(ends)
    tr = ends < pd.Timestamp("2022-10-01")
    va = (ends >= pd.Timestamp("2022-10-01")) & (ends < pd.Timestamp("2023-01-01"))
    te = ends >= pd.Timestamp("2023-01-01")
    print("windows train/val/test:", tr.sum(), va.sum(), te.sum())

    model = build_model(len(FEATURE_COLS))
    cb = [keras.callbacks.EarlyStopping(patience=5, restore_best_weights=True, monitor="val_loss"),
          keras.callbacks.ReduceLROnPlateau(patience=2, factor=0.5)]
    hist = model.fit(Xw[tr], Yw[tr], validation_data=(Xw[va], Yw[va]),
                     epochs=epochs, batch_size=64, callbacks=cb, verbose=2)

    pred = model.predict(Xw[te], verbose=0)
    m_model = metrics(Yw[te] * cap, pred * cap, cap)

    # Baseline: persistence (kal ki same ghante ki power) - model isse behtar hona chahiye
    idx_te = np.where(te)[0]
    base = np.stack([df["power_kw"].values[(pd.Index(df.ts).get_loc(ends[i]) - 24):
                                           (pd.Index(df.ts).get_loc(ends[i]) - 24) + FUT]
                     for i in idx_te])
    m_base = metrics(Yw[te] * cap, base, cap)
    report = dict(model=m_model, baseline_persistence=m_base, epochs_run=len(hist.history["loss"]),
                  train_windows=int(tr.sum()), test_windows=int(te.sum()),
                  trained_on="2019-2022 (val: Oct-Dec 2022)", tested_on="2023",
                  final_val_loss=float(min(hist.history["val_loss"])))
    print(json.dumps(report, indent=2))

    config.MODEL_DIR.mkdir(exist_ok=True)
    model.save(config.MODEL_DIR / "lstm_solar.keras")
    joblib.dump(scaler, config.MODEL_DIR / "scaler.joblib")
    (config.MODEL_DIR / "metrics.json").write_text(json.dumps(report, indent=2))
    pd.DataFrame(hist.history).to_csv(config.MODEL_DIR / "history.csv", index=False)

    # Test-period predictions (1 saal ka actual vs predicted) -> dashboard ke liye
    # day-ahead: har din 00:00 se start hone wali windows
    sel = np.array([pd.Timestamp(e).hour == 0 for e in ends[te]])
    rows = []
    for e, p in zip(ends[te][sel], pred[sel]):
        for h in range(FUT):
            rows.append((pd.Timestamp(e) + pd.Timedelta(hours=h), float(p[h] * cap)))
    pd.DataFrame(rows, columns=["ts", "predicted_kw"]).to_csv(
        config.MODEL_DIR / "test_predictions.csv", index=False)
    print("Saved model + scaler + metrics")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 25)
