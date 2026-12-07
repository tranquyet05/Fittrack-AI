"""Extract the ZIP and launch the extracted code with the verified project environment."""

import argparse
import io
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import tempfile
import zipfile
from pathlib import Path

import requests
from PIL import Image

from common import ROOT


def close_desktop_window(process_id):
    from ctypes import WINFUNCTYPE, byref, windll, wintypes

    user32 = windll.user32
    callback_type = WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, wintypes.LPDWORD]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]

    @callback_type
    def close_if_owned(window, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, byref(owner))
        if owner.value == process_id:
            user32.PostMessageW(window, 0x0010, 0, 0)  # WM_CLOSE
        return True

    user32.EnumWindows(close_if_owned, 0)


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("archive", type=Path, help="FitTrack ZIP or single-executable build")
parser.add_argument(
    "--offline", action="store_true", help="Require a bundle that never installs packages."
)
args = parser.parse_args()
archive = args.archive
test_root = ROOT / "tmp"
test_root.mkdir(exist_ok=True)
workspace = tempfile.TemporaryDirectory(prefix="fittrack_verify_", dir=test_root)
target = Path(workspace.name)
one_file = archive.suffix.lower() == ".exe"
folder_launcher = False
if one_file:
    shutil.copy2(archive, target / "FitTrack.exe")
    names = ["FitTrack.exe"]
    standalone, desktop, online_bootstrap = True, False, not args.offline
else:
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
        one_file = len(names) == 1 and names[0].lower().endswith(".exe")
        folder_launcher = "Start_FitTrack.cmd" in names
        standalone = one_file or "FitTrack.exe" in names or folder_launcher
        desktop = "Microsoft.Web.WebView2.WinForms.dll" in names
        online_bootstrap = (one_file and not args.offline) or any(
            n.startswith("runtime/bootstrap/pip-") for n in names
        )
        assert z.testzip() is None
        assert all((target / name).resolve().is_relative_to(target.resolve()) for name in names)
        assert not any(
            n.startswith(("instance/", ".venv/", "tmp/"))
            or n == ".env"
            or (not n.startswith("runtime/") and n.lower().endswith((".jpg", ".jpeg")))
            for n in names
        )
        assert not any(
            n.startswith("evidence/") and n.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
            for n in names
        )
        for n in names:
            if not n.startswith("runtime/") and n.endswith(
                (".py", ".js", ".json", ".txt", ".md", ".html", ".example", ".cs")
            ):
                pattern = rb"\b(?:sk-[\w-]{25,}|AQ\.[\w-]{24,}|AIza[\w-]{25,})"
                assert not re.search(pattern, z.read(n)), "Possible API credential"
        if one_file:
            with z.open(names[0]) as exe, (target / "FitTrack.exe").open("wb") as copy:
                shutil.copyfileobj(exe, copy)
        else:
            z.extractall(target)
            assert all((target / n).is_file() for n in names)
env = os.environ.copy()
env.update(AI_API_KEY="", COOKIE_SECURE="0", DEMO_MODE="1")
if args.offline:
    env["FITTRACK_NO_DOWNLOAD"] = "1"
if one_file:
    env["FITTRACK_CACHE_DIR"] = str(target / "app-cache")
if not standalone:
    with socket.socket() as socket_probe:
        socket_probe.bind(("127.0.0.1", 0))
        port = socket_probe.getsockname()[1]
else:
    env["PATH"] = os.pathsep.join(
        [str(Path(os.environ["WINDIR"]) / "System32"), os.environ["WINDIR"]]
    )
with (target / "archive_server.log").open("w") as log:
    if standalone:
        launch = [str(target / "FitTrack.exe"), "--desktop-smoke" if desktop else "--no-browser"]
        if folder_launcher:
            launch = [os.environ["COMSPEC"], "/d", "/c", "Start_FitTrack.cmd --no-browser"]
            assert not (target / "FitTrack.exe").exists()
            assert not (target / "runtime" / "bootstrap").exists()
    else:
        command = (
            'from app import create_app, LocalRequestHandler; create_app().run(host="127.0.0.1", port='
            + str(port)
            + ", request_handler=LocalRequestHandler)"
        )
        launch = [sys.executable, "-c", command]
    proc = subprocess.Popen(launch, cwd=target, env=env, stdout=log, stderr=log)
    try:
        client = requests.Session()
        attempts = 2400 if online_bootstrap else 720 if one_file else 240 if standalone else 40
        for _ in range(attempts):
            if standalone:
                output = (target / "archive_server.log").read_text(
                    encoding="utf-8", errors="replace"
                )
                match = re.search(r"FitTrack: http://127\.0\.0\.1:(\d+)/", output)
                if proc.poll() is not None:
                    raise RuntimeError(f"FitTrack.exe exited before startup:\n{output}")
                if not match or (desktop and "FITTRACK_DESKTOP_READY" not in output):
                    time.sleep(0.25)
                    continue
                port = int(match[1])
            try:
                r = client.get(f"http://127.0.0.1:{port}/", timeout=2)
                if r.status_code == 200:
                    break
            except requests.ConnectionError:
                time.sleep(0.25)
        else:
            output = (target / "archive_server.log").read_text(encoding="utf-8", errors="replace")
            raise RuntimeError(f"Extracted app did not start:\n{output[-2500:]}")
        base = f"http://127.0.0.1:{port}"
        token = re.search(r'name="csrf-token" content="([^"]+)"', r.text).group(1)
        password = "Fit@123"
        r = client.post(
            base + "/register",
            data={
                "username": "archive_check",
                "password": password,
                "confirm_password": password,
                "csrf": token,
            },
            timeout=5,
        )
        r.raise_for_status()
        token = re.search(r'name="csrf-token" content="([^"]+)"', r.text).group(1)
        headers = {"X-CSRF-Token": token}
        assert client.get(base + "/api/status").json()["demo"] is True
        with (ROOT / "tmp/pose_sample.jpg").open("rb") as f:
            result = client.post(
                base + "/api/analyze",
                headers=headers,
                files={"image": ("test.jpg", f)},
                data={"height_mode": "manual", "height_cm": "170", "waist_cm": "80"},
                timeout=30,
            )
        assert result.status_code == 200, result.text
        frame = io.BytesIO()
        Image.new("RGB", (320, 320)).save(frame, format="PNG")
        gesture = client.post(
            base + "/api/camera/gesture",
            headers=headers,
            files={"frame": ("blank.png", frame.getvalue(), "image/png")},
            timeout=30,
        )
        assert gesture.status_code == 200, gesture.text
        assert gesture.json() == {"detected": False}
        assert client.post(base + "/api/save", headers=headers, json={}).status_code == 200
        assert client.get(base + "/api/history").json()["records"]
        plan = client.post(base + "/api/sample", headers=headers, json={"kind": "workout"}).json()
        assert client.post(base + "/api/plans", headers=headers, json=plan).status_code == 200
        report = client.post(
            base + "/api/assistant",
            headers=headers,
            json={"message": "Tiến độ của tôi", "include_progress": True},
            timeout=5,
        )
        assert report.json()["source"] == "progress"
        if one_file and args.offline:
            caches = list((target / "app-cache").iterdir())
            assert len(caches) == 1
            assert (caches[0] / "runtime" / "python.exe").is_file()
            assert not (caches[0] / "runtime" / "bootstrap").exists()
            assert not (caches[0] / "runtime" / ".fittrack-ready").exists()
            assert not (caches[0] / ".env").exists()
    finally:
        if desktop and proc.poll() is None:
            close_desktop_window(proc.pid)
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                pass
        if proc.poll() is None:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                proc.terminate()
        proc.wait(timeout=10)
for attempt in range(10):
    try:
        workspace.cleanup()
        break
    except PermissionError:
        if attempt == 9:
            raise
        time.sleep(0.5)
entry_point = "FitTrack.exe and bundled Python" if standalone else "extracted Flask source"
if folder_launcher:
    entry_point = "transparent CMD launcher and bundled Python (no custom EXE)"
if desktop:
    entry_point = "FitTrack desktop window (WebView2) and bundled Python"
delivery = "single EXE" if one_file else f"{len(names)} archive files"
print(f"PASS: {delivery}, {entry_point}, login, pose, gesture, history, plan and progress.")
