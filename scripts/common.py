import csv
import sys
from pathlib import Path
import numpy as np
from sklearn.model_selection import GroupShuffleSplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fittrack.vision import read_image, extract, number


def dataset(path, synthetic=False):
    path = Path(path).resolve()
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    X, y, groups = [], [], []
    for row in rows:
        if not row["participant_id"].strip():
            raise ValueError("Missing participant_id")
        if synthetic:
            if row.get("data_kind") != "synthetic":
                raise ValueError("Synthetic mode requires explicit synthetic labels")
            ratio = number(row["shoulder_ratio"], 0.08, 0.5, "shoulder_ratio")
        else:
            image_path = Path(row["image_path"])
            if not image_path.is_absolute():
                image_path = path.parent / image_path
            ratio = extract(read_image(image_path.read_bytes()))["shoulder_ratio"]
        X.append(
            [
                number(row["height_cm"], 120, 230, "height"),
                number(row["waist_cm"], 40, 180, "waist"),
                ratio,
            ]
        )
        y.append(number(row["weight_kg"], 25, 250, "weight"))
        groups.append(row["participant_id"])
    if len(set(groups)) < 5:
        raise ValueError("Need at least 5 participants; collect more for meaningful evaluation.")
    train, test = next(
        GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=42).split(X, y, groups)
    )
    return rows, np.array(X), np.array(y), np.array(groups), train, test
