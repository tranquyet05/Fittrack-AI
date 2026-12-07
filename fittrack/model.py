import json
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import numpy as np

FEATURES = ["height_cm", "waist_cm", "shoulder_ratio"]
UNITS = ["cm", "cm", "ratio"]
MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "model.json"
NO_WAIST_COLUMNS = (0, 2)
NO_WAIST_FEATURES = [FEATURES[index] for index in NO_WAIST_COLUMNS]
NO_WAIST_UNITS = [UNITS[index] for index in NO_WAIST_COLUMNS]
NO_WAIST_PATH = MODEL_PATH.with_name("model_no_waist.json")


def load(path=None, demo_allowed=True, *, without_waist=False):
    path = Path(path or (NO_WAIST_PATH if without_waist else MODEL_PATH))
    features = NO_WAIST_FEATURES if without_waist else FEATURES
    units = NO_WAIST_UNITS if without_waist else UNITS
    try:
        m = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(
            "The model is unavailable. Run scripts/train.py or load a compatible JSON model."
        )
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ValueError("Could not read the JSON model file.")
    try:
        sklearn_version = version("scikit-learn")
    except PackageNotFoundError:
        raise ValueError("Model version information is missing.") from None
    if (
        not isinstance(m, dict)
        or m.get("schema_version") != 1
        or m.get("features") != features
        or m.get("units") != units
        or m.get("sklearn_version") != sklearn_version
    ):
        raise ValueError("The model version, input features, or units are incompatible.")
    if (
        type(m.get("demo")) is not bool
        or not isinstance(m.get("version"), str)
        or not m["version"].strip()
    ):
        raise ValueError("The model is missing a version number or a valid demo flag.")
    if m["demo"] and not demo_allowed:
        raise ValueError("Demo models are disabled. Use a model trained on real measurements.")
    try:
        coefficients = np.asarray(m["coefficients"], dtype=float)
        intercept = float(m["intercept"])
    except (ValueError, TypeError, KeyError, OverflowError):
        raise ValueError("Invalid model parameters.")
    if (
        coefficients.shape != (len(features),)
        or not np.isfinite(coefficients).all()
        or not np.isfinite(intercept)
    ):
        raise ValueError("Invalid model parameters.")
    return coefficients, intercept, m


def predict(height, waist, ratio, path=None, demo_allowed=True):
    loaded = load(path, demo_allowed, without_waist=waist is None)
    return predict_loaded(height, waist, ratio, loaded)


def predict_loaded(height, waist, ratio, loaded):
    coefficients, intercept, m = loaded
    values = [height, ratio] if waist is None else [height, waist, ratio]
    weight = float(np.dot(coefficients, values) + intercept)
    if not np.isfinite(weight) or not 25 <= weight <= 250:
        raise ValueError("The estimate is outside the supported range of 25–250 kg.")
    return weight, m


def synthetic_range(weight, metadata):
    if metadata.get("demo") is not True or metadata.get("features") != NO_WAIST_FEATURES:
        return None
    offsets = metadata.get("synthetic_error_offsets_kg")
    if not isinstance(offsets, list) or len(offsets) != 2:
        return None
    if any(type(offset) not in (float, int) or not np.isfinite(offset) for offset in offsets):
        return None
    low, high = offsets
    if not low <= 0 <= high:
        return None
    return max(25, weight + low), min(250, weight + high)


def bmi(weight, height_cm):
    if height_cm <= 0 or weight <= 0:
        raise ValueError("Height and weight must be positive.")
    return weight / (height_cm / 100) ** 2
