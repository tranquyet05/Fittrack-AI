import argparse
import json
from pathlib import Path
import numpy as np
import sklearn
from sklearn.linear_model import LinearRegression
from common import dataset
from fittrack.model import (
    FEATURES,
    MODEL_PATH,
    NO_WAIST_COLUMNS,
    NO_WAIST_FEATURES,
    NO_WAIST_PATH,
    NO_WAIST_UNITS,
    UNITS,
)

p = argparse.ArgumentParser()
p.add_argument("--csv", required=True)
p.add_argument("--synthetic", action="store_true")
p.add_argument("--without-waist", action="store_true", help="Fit on height and image ratio only.")
p.add_argument("--out", type=Path)
args = p.parse_args()
_, X, y, groups, train, test = dataset(args.csv, args.synthetic)
if args.without_waist:
    X = X[:, NO_WAIST_COLUMNS]
reg = LinearRegression().fit(X[train], y[train])
model = {
    "schema_version": 1,
    "version": "linear-no-waist-v1" if args.without_waist else "linear-v1",
    "features": NO_WAIST_FEATURES if args.without_waist else FEATURES,
    "units": NO_WAIST_UNITS if args.without_waist else UNITS,
    "sklearn_version": sklearn.__version__,
    "coefficients": reg.coef_.tolist(),
    "intercept": float(reg.intercept_),
    "demo": args.synthetic,
    "train_participants": sorted(set(groups[train])),
    "test_participants": sorted(set(groups[test])),
    "height_source": "measured height_cm",
    "training_rows": len(train),
    "dataset": str(args.csv),
}
if args.without_waist and args.synthetic:
    errors = y[test] - reg.predict(X[test])
    model["synthetic_error_offsets_kg"] = np.quantile(errors, [0.05, 0.95]).tolist()
    model["synthetic_error_rows"] = len(errors)

out = args.out or (NO_WAIST_PATH if args.without_waist else MODEL_PATH)
out.parent.mkdir(exist_ok=True, parents=True)
out.write_text(json.dumps(model, indent=2), encoding="utf-8")
print("Saved", out, "DEMO" if args.synthetic else "REAL DATA; evaluation still required")
