"""Train reproducible direct-horizon models using past observations only."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import RandomForestRegressor

FEATURES = ["lag_0", "lag_1", "lag_2", "lag_3", "lag_4", "lag_5",
            "mean_6", "max_6", "std_6", "trend_6"]


def features(history):
    values = np.asarray(history, dtype=float)
    if len(values) < 6 or not np.isfinite(values).all() or (values < 0).any():
        raise ValueError("Need at least six finite, nonnegative observations")
    recent = values[-6:]
    return np.array([*recent[::-1], recent.mean(), recent.max(), recent.std(),
                     (recent[-1] - recent[0]) / 5], dtype=float)


def synthetic_series(count=1440, seed=42):
    """Synthetic recurring traffic sampled every ten seconds; not enterprise data."""
    rng = np.random.default_rng(seed)
    t = np.arange(count)
    return np.maximum(0, 8 + 5 * np.sin(2 * np.pi * t / 60)
                      + 12 * ((t % 60 >= 36) & (t % 60 < 45))
                      + rng.normal(0, .5, count))


def metrics(actual, predicted):
    error = np.asarray(predicted) - np.asarray(actual)
    return {"mae": float(np.abs(error).mean()),
            "rmse": float(np.sqrt((error ** 2).mean())),
            "bias": float(error.mean()),
            "underprediction_fraction": float((error < 0).mean()),
            "overprediction_fraction": float((error > 0).mean())}


def train(values, *, horizon_steps=3, sample_seconds=10, seed=42, source="synthetic"):
    values = np.asarray(values, dtype=float)
    if (type(horizon_steps) is not int or horizon_steps < 1
            or not math.isfinite(sample_seconds) or sample_seconds <= 0
            or not np.isfinite(values).all() or (values < 0).any()):
        raise ValueError("Invalid series, sampling interval or horizon")
    split = int(len(values) * .60)
    validation_end = int(len(values) * .80)
    # Purge origins whose label would land in the validation period.
    train_origins = list(range(5, split - horizon_steps))
    validation_origins = list(range(split, validation_end - horizon_steps))
    test_origins = list(range(validation_end, len(values) - horizon_steps))
    if len(train_origins) < 30 or len(validation_origins) < 10 or len(test_origins) < 10:
        raise ValueError("Not enough chronological training and validation samples")
    x_train = np.stack([features(values[:i + 1]) for i in train_origins])
    y_train = values[np.array(train_origins) + horizon_steps]
    model = RandomForestRegressor(n_estimators=80, max_depth=10,
                                  min_samples_leaf=2, random_state=seed, n_jobs=1)
    model.fit(x_train, y_train)
    def evaluate(origins):
        x = np.stack([features(values[:i + 1]) for i in origins])
        actual = values[np.array(origins) + horizon_steps]
        predictions = {"random_forest": model.predict(x),
                       "persistence": values[origins],
                       "moving_average": np.array([values[i - 5:i + 1].mean() for i in origins])}
        if min(origins) + horizon_steps >= 60 and horizon_steps < 60:
            predictions["seasonal_naive_60"] = values[np.array(origins) + horizon_steps - 60]
        return {name: metrics(actual, pred) for name, pred in predictions.items()}
    selection_evaluation = evaluate(validation_origins)
    selected = min(selection_evaluation, key=lambda name: selection_evaluation[name]["mae"])
    evaluation = evaluate(test_origins)
    metadata = {"version": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"),
                "trained_at": datetime.now(timezone.utc).isoformat(), "source": source,
                "horizon_seconds": horizon_steps * sample_seconds,
                "horizon_steps": horizon_steps, "sample_seconds": sample_seconds,
                "seed": seed, "features": FEATURES, "selected_model": selected,
                "training_demand_range": [float(values[:split].min()), float(values[:split].max())],
                "training_count": len(train_origins), "test_count": len(test_origins),
                "validation_count": len(validation_origins),
                "last_training_label_index": train_origins[-1] + horizon_steps,
                "first_validation_origin_index": validation_origins[0],
                "last_validation_label_index": validation_origins[-1] + horizon_steps,
                "first_test_origin_index": test_origins[0],
                "selection_evaluation": selection_evaluation, "evaluation": evaluation,
                "feature_importance": dict(zip(FEATURES, model.feature_importances_.tolist())),
                "limitations": "Chronological train/validation/test on one series; no enterprise generalization claim"}
    return {"model": model, "metadata": metadata}


def predict(bundle, history):
    meta = bundle["metadata"]
    values = np.asarray(history, dtype=float)
    row = features(values)
    selected = meta["selected_model"]
    if selected == "random_forest":
        result = float(bundle["model"].predict(row.reshape(1, -1))[0])
    elif selected == "persistence":
        result = float(values[-1])
    elif selected == "moving_average":
        result = float(values[-6:].mean())
    elif selected == "seasonal_naive_60":
        offset = meta["horizon_steps"] - 60
        if len(values) <= -offset:
            raise ValueError("Insufficient history for seasonal model")
        result = float(values[-1 + offset])
    else:
        raise ValueError("Unsupported model")
    if not math.isfinite(result) or result < 0:
        raise ValueError("Model returned invalid demand")
    return result


def read_csv(path, sample_seconds):
    import csv
    with open(path, newline='', encoding='utf-8') as handle:
        rows = list(csv.DictReader(handle))
    values = [float(row['demand_rps']) for row in rows]
    if rows and 'timestamp' in rows[0]:
        timestamps = [float(row['timestamp']) for row in rows]
        if (not all(math.isfinite(t) and t >= 0 for t in timestamps)
                or any(abs(b - a - sample_seconds) > .001 for a, b in zip(timestamps, timestamps[1:]))):
            raise ValueError('CSV timestamps do not match configured sampling interval')
    return values


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="results/model.joblib")
    parser.add_argument("--input-csv", help="CSV with demand_rps column, oldest first")
    parser.add_argument("--horizon-steps", type=int, default=3)
    parser.add_argument("--sample-seconds", type=int, default=10)
    args = parser.parse_args()
    if args.input_csv:
        values = read_csv(args.input_csv, args.sample_seconds)
        source = "user CSV: " + Path(args.input_csv).name
    else:
        values, source = synthetic_series(), "synthetic recurring traffic; seed=42"
    bundle = train(values, horizon_steps=args.horizon_steps,
                   sample_seconds=args.sample_seconds, source=source)
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, path)
    path.with_suffix(".json").write_text(json.dumps(bundle["metadata"], indent=2), encoding="utf-8")
    import csv
    with path.with_suffix(".csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["elapsed_seconds", "demand_rps", "source"])
        writer.writerows((i * args.sample_seconds, float(value), source)
                         for i, value in enumerate(values))
    print(json.dumps(bundle["metadata"], indent=2))


if __name__ == "__main__":
    main()
