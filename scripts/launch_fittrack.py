"""Start the bundled FitTrack server and open its local URL."""

import argparse
import hashlib
import importlib
import os
import shutil
import site
import subprocess
import sys
import tempfile
import webbrowser
from pathlib import Path
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]


def install_if_needed():
    runtime = ROOT / "runtime"
    if not any((runtime / "bootstrap").glob("pip-*.whl")):
        return
    if os.environ.get("FITTRACK_NO_DOWNLOAD") == "1":
        raise RuntimeError("This build needs to download libraries. Use the offline FitTrack build instead.")
    import msvcrt

    requirements = ROOT / "requirements.txt"
    constraints = ROOT / "requirements-lock.txt"
    signature = hashlib.sha256(requirements.read_bytes() + constraints.read_bytes()).hexdigest()
    ready = runtime / ".fittrack-ready"
    if ready.is_file() and ready.read_text(encoding="ascii") == signature:
        return

    with (runtime / ".fittrack-install.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise RuntimeError(
                "Another FitTrack window is installing libraries. Wait for it to finish."
            ) from error
        if ready.is_file() and ready.read_text(encoding="ascii") == signature:
            return
        if shutil.disk_usage(runtime).free < 2 * 1024**3:
            raise RuntimeError("Extract FitTrack to a drive with at least 2 GB of free space.")
        print("First run: downloading libraries. This requires internet access and may take a few minutes.")
        command = [
            sys.executable,
            "-B",
            "-s",
            "-u",
            "-X",
            "utf8",
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "install",
            "--no-input",
            "--no-compile",
            "--no-cache-dir",
            "--only-binary=:all:",
            "--index-url",
            "https://pypi.org/simple",
            "--target",
            str(runtime / "Lib" / "site-packages"),
            "--upgrade",
            "--timeout",
            "20",
            "--retries",
            "2",
            "-r",
            str(requirements),
            "-c",
            str(constraints),
        ]
        with tempfile.TemporaryDirectory(prefix="fittrack_pip_", dir=runtime) as temp:
            install_env = os.environ.copy()
            install_env.pop("AI_API_KEY", None)
            install_env.update(
                {"PIP_CONFIG_FILE": os.devnull, "TMP": temp, "TEMP": temp, "TMPDIR": temp}
            )
            result = subprocess.run(command, cwd=ROOT, env=install_env)
        if result.returncode:
            raise RuntimeError("Could not install libraries. Check your internet connection and reopen FitTrack.exe.")
        ready.write_text(signature, encoding="ascii")
    site.addsitedir(str(runtime / "Lib" / "site-packages"))
    importlib.invalidate_caches()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    try:
        install_if_needed()
    except (OSError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")
    from werkzeug.serving import make_server
    from app import LocalRequestHandler, create_app

    server = make_server(
        "127.0.0.1", 0, create_app(), threaded=True, request_handler=LocalRequestHandler
    )
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"FitTrack: {url}", flush=True)
    print("Keep this window open. Press Ctrl+C to stop FitTrack.")
    if not args.no_browser:
        Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
