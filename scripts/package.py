"""Create a new submission archive from explicitly named project files."""

import argparse
import json
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = """
.env.example .gitignore app.py README.md requirements.txt requirements-lock.txt
fittrack/__init__.py fittrack/assistant.py fittrack/model.py fittrack/storage.py fittrack/vision.py
static/app.js static/auth.js static/style.css static/fittrack-mark.svg
templates/auth.html templates/base.html templates/index.html templates/screens/account.html
templates/screens/analysis.html templates/screens/chat.html templates/screens/history.html
templates/screens/meal.html templates/screens/workout.html
scripts/browser_checks.py scripts/check_flows.py scripts/common.py scripts/evaluate.py
scripts/fetch_pose_fixture.py scripts/make_demo.py scripts/package.py scripts/train.py scripts/verify_archive.py
scripts/FitTrackLauncher.cs scripts/FitTrackDesktop.cs scripts/FitTrackOneFile.cs
scripts/launch_fittrack.py scripts/build_windows.py
data/README.md data/participants_template.csv data/synthetic.csv models/model.json
models/model_no_waist.json
docs/README.md docs/ORAL_DEMO.md docs/TEST_CASES.md docs/FitTrack_Report.pdf
docs/WINDOWS_SIGNING.md
docs/FitTrack_Report.docx docs/FitTrack_Slides.pdf docs/slides.html
evidence/README.md evidence/test_run.txt evidence/test_summary.json
evidence/browser_summary.json evidence/synthetic/metrics.json evidence/synthetic/predictions.csv
""".split()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "FitTrack_Submission.zip")
    output = parser.parse_args().out
    contents = {}
    for name in FILES:
        path = ROOT / name
        if path.resolve() != path or not path.is_file():
            parser.error(f"Thiếu tệp hoặc đường dẫn không hợp lệ: {name}")
        contents[name] = path.read_bytes()
        if path.suffix in {
            ".txt",
            ".py",
            ".csv",
            ".js",
            ".md",
            ".html",
            ".json",
            ".example",
            ".cs",
        }:
            key_pattern = rb"\b(?:sk-[\w-]{25,}|AQ\.[\w-]{24,}|AIza[\w-]{25,})"
            if re.search(key_pattern, contents[name]):
                parser.error(f"Phát hiện chuỗi giống khóa API trong {name}.")

    contents["scripts/Start FitTrack.cmd"] = (
        ROOT / "scripts" / "Start FitTrack.cmd"
    ).read_bytes()

    for name in ("models/model.json", "models/model_no_waist.json"):
        metadata = json.loads(contents[name])
        if metadata.get("demo") is not True or metadata.get("dataset") != "data/synthetic.csv":
            parser.error(f"Chỉ đóng gói mô hình minh họa tạo từ data/synthetic.csv: {name}")
    example = (
        b"AI_API_KEY=\n"
        b"AI_BASE_URL=https://api.openai.com/v1\n"
        b"AI_MODEL=gpt-4o-mini\n"
        b"DEMO_MODE=1\n"
        b"COOKIE_SECURE=0"
    )
    if contents[".env.example"].replace(b"\r\n", b"\n").strip() != example:
        parser.error("Chỉ đóng gói .env.example với khóa trống và cấu hình mặc định.")
    try:
        with zipfile.ZipFile(output, "x", zipfile.ZIP_DEFLATED) as archive:
            for name, data in contents.items():
                archive.writestr(name, data)
    except FileExistsError:
        parser.error("ZIP đã tồn tại. Chọn đường dẫn mới bằng --out.")
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("ZIP bị lỗi.")
    print(f"{output}: {len(contents)} files")


if __name__ == "__main__":
    main()
