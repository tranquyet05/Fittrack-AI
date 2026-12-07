import argparse
import csv
import json
from pathlib import Path
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error
from common import ROOT, dataset
from fittrack.vision import calibrated_height

p = argparse.ArgumentParser()
p.add_argument("--csv", required=True)
p.add_argument("--synthetic", action="store_true")
p.add_argument("--out", default="evidence/evaluation")
args = p.parse_args()
rows, X, y, g, train, test = dataset(args.csv, args.synthetic)
out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)
results = {
    "data_kind": "synthetic engineering only" if args.synthetic else "real",
    "height_source": "measured height_cm",
    "rows": len(rows),
    "train_rows": len(train),
    "test_rows": len(test),
    "train_participants": len(set(g[train])),
    "test_participants": len(set(g[test])),
    "participant_overlap": len(set(g[train]) & set(g[test])),
    "models": {},
}
predictions = {}
for name, cols in [("measurements", [0, 1]), ("measurements_and_image", [0, 1, 2])]:
    reg = LinearRegression().fit(X[train][:, cols], y[train])
    pred = reg.predict(X[test][:, cols])
    predictions[name] = pred
    results["models"][name] = {"mae_kg": float(mean_absolute_error(y[test], pred))}
height_errors = []
pipeline = []
for i in test:
    row = rows[i]
    if row.get("reference_points_json") and row.get("reference_cm"):
        estimated = calibrated_height(
            json.loads(row["reference_points_json"]),
            row["reference_cm"],
            float(row["image_width"]),
            float(row["image_height"]),
        )
        height_errors.append(abs(estimated - X[i, 0]))
        pipeline.append((i, estimated))
results["calibrated_height"] = {
    "samples": len(height_errors),
    "mae_cm": sum(height_errors) / len(height_errors) if height_errors else None,
    "status": "evaluated" if height_errors else "NOT RUN: no reference annotations",
}
if pipeline:
    reg = LinearRegression().fit(X[train], y[train])
    pipeline_X = [[h, X[i, 1], X[i, 2]] for i, h in pipeline]
    pipeline_pred = reg.predict(pipeline_X)
    results["estimated_height_pipeline"] = {
        "samples": len(pipeline),
        "mae_kg": float(mean_absolute_error([y[i] for i, h in pipeline], pipeline_pred)),
    }
else:
    results["estimated_height_pipeline"] = {"status": "NOT RUN: no reference annotations"}
with (out / "predictions.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["participant_id", "row_index", "true_kg", "measurements_kg", "combined_kg"])
    for j, i in enumerate(test):
        w.writerow(
            [
                g[i],
                i,
                y[i],
                predictions["measurements"][j],
                predictions["measurements_and_image"][j],
            ]
        )
(out / "metrics.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
print(json.dumps(results, indent=2))
