"""Generate engineering fixtures only. No real participants or accuracy claims."""

import csv
from common import ROOT
import numpy as np

rng = np.random.default_rng(42)
(ROOT / "data").mkdir(exist_ok=True)
with (ROOT / "data" / "synthetic.csv").open("w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(
        f,
        fieldnames=[
            "participant_id",
            "image_path",
            "height_cm",
            "waist_cm",
            "weight_kg",
            "shoulder_ratio",
            "data_kind",
        ],
    )
    writer.writeheader()
    for i in range(80):
        h = rng.uniform(150, 195)
        w = rng.uniform(60, 110)
        r = rng.uniform(0.18, 0.33)
        weight = 0.35 * h + 0.65 * w + 30 * r - 55 + rng.normal(0, 2)
        writer.writerow(
            dict(
                participant_id=f"SYN{i//2:03}",
                image_path="",
                height_cm=h,
                waist_cm=w,
                weight_kg=weight,
                shoulder_ratio=r,
                data_kind="synthetic",
            )
        )
print("Generated 80 synthetic rows, 40 synthetic IDs. Not empirical evidence.")
