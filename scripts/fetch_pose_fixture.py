"""Download vendor test image for local checks; deliberately excluded from submission."""

from common import ROOT
import requests

p = ROOT / "tmp" / "pose_sample.jpg"
p.parent.mkdir(exist_ok=True)
r = requests.get("https://storage.googleapis.com/mediapipe-assets/pose.jpg", timeout=30)
r.raise_for_status()
p.write_bytes(r.content)
print(
    (
        "Vendor fixture downloaded for technical pose checks. Not a measured participant"
        " or a frontal capture example."
    )
)
