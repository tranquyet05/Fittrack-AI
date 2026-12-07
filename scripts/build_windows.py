"""Bundle the source, embeddable CPython and installed Windows runtime dependencies."""

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import zipfile
from importlib.metadata import distributions
from pathlib import Path
from urllib.parse import urlparse

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]
RUNTIME_MD5 = "fe8ef205f2e9c3ba44d0cf9954e1abd3"
WEBVIEW_SHA256 = "1c0dacac84b70109b3fd42f90c53a0ba942abc3a87590d7a4e0ccd86e4a06cf4"
WEBVIEW_FILES = {
    "Microsoft.Web.WebView2.Core.dll": "lib/net462/Microsoft.Web.WebView2.Core.dll",
    "Microsoft.Web.WebView2.WinForms.dll": "lib/net462/Microsoft.Web.WebView2.WinForms.dll",
    "WebView2Loader.dll": "runtimes/win-x64/native/WebView2Loader.dll",
    "docs/WebView2-License.txt": "LICENSE.txt",
}
COMPACT_UNUSED_REQUIREMENTS = {"opencv-contrib-python", "jax", "jaxlib"}
COMPACT_APP_PREFIXES = ("fittrack/", "models/", "static/", "templates/")
COMPACT_APP_FILES = {".env.example", "README.md", "app.py", "scripts/launch_fittrack.py"}
MEDIAPIPE_ASSETS = {
    "hand_landmark/hand_landmark_lite.tflite",
    "hand_landmark/hand_landmark_tracking_cpu.binarypb",
    "hand_landmark/handedness.txt",
    "palm_detection/palm_detection_lite.tflite",
    "pose_detection/pose_detection.tflite",
    "pose_landmark/pose_landmark_cpu.binarypb",
    "pose_landmark/pose_landmark_full.tflite",
}
MEDIAPIPE_INITIALIZERS = {
    "mediapipe/__init__.py": "import mediapipe.python.solutions as solutions",
    "mediapipe/python/solutions/__init__.py": (
        "from mediapipe.python.solutions import hands, pose"
    ),
}


def runtime_dependencies(compact):
    dependencies = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    pending = [Requirement(line) for line in dependencies if line and not line.startswith("#")]
    if compact:
        pending = [
            r for r in pending if canonicalize_name(r.name) not in COMPACT_UNUSED_REQUIREMENTS
        ]
        pending.append(Requirement("protobuf>=4.25.3,<5"))
    visited = set()
    site_packages = Path(sysconfig.get_path("purelib")).resolve()
    installed = {
        canonicalize_name(package.metadata["Name"]): package
        for package in distributions(path=[str(site_packages)])
    }
    while pending:
        requirement = pending.pop()
        if requirement.marker and not requirement.marker.evaluate({"extra": ""}):
            continue
        name = canonicalize_name(requirement.name)
        package = installed.get(name)
        if package is None:
            raise ValueError(f"Install {requirement} in the project virtual environment.")
        if requirement.specifier and package.version not in requirement.specifier:
            raise ValueError(f"Installed version does not satisfy {requirement}.")
        if name in visited:
            continue
        visited.add(name)
        if not compact or name not in {"mediapipe", "scikit-learn"}:
            pending.extend(Requirement(value) for value in package.requires or ())
        for record in package.files or ():
            path = Path(package.locate_file(record)).resolve()
            if path.is_relative_to(site_packages) and path.is_file() and path.suffix != ".pyc":
                relative = path.relative_to(site_packages).as_posix()
                if compact and name == "scikit-learn" and ".dist-info/" not in relative:
                    continue
                # The upload validator accepts JPEG and PNG. The core _imaging
                # extension handles both formats.
                if compact and name == "pillow" and path.suffix == ".pyd":
                    if not path.name.startswith("_imaging."):
                        continue
                if compact and name == "mediapipe":
                    if relative.startswith("mediapipe/tasks/"):
                        continue
                    if path.suffix in {".tflite", ".binarypb"} and (
                        relative.removeprefix("mediapipe/modules/") not in MEDIAPIPE_ASSETS
                    ):
                        continue
                yield path, relative


def bundle_dependencies(output, compact):
    written = set()
    for path, relative in runtime_dependencies(compact):
        if relative in written:
            continue
        written.add(relative)
        name = f"runtime/Lib/site-packages/{relative}"
        if compact and relative in MEDIAPIPE_INITIALIZERS:
            license_header = path.read_text(encoding="utf-8").split("\n\n", 1)[0]
            contents = MEDIAPIPE_INITIALIZERS[relative]
            output.writestr(
                name,
                f"{license_header}\n\n# Modified for the FitTrack portable build.\n{contents}\n",
            )
        else:
            output.write(path, name)
    if compact:
        missing = {f"mediapipe/modules/{asset}" for asset in MEDIAPIPE_ASSETS} - written
        if missing:
            raise ValueError(f"Missing offline MediaPipe assets: {', '.join(sorted(missing))}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--pip-wheel", type=Path, help="Build a small ZIP that installs libraries on first run."
    )
    parser.add_argument("--webview-sdk", type=Path, help="Embed the interface in a Windows window.")
    parser.add_argument(
        "--single-exe", action="store_true", help="Deliver the browser launcher as one EXE."
    )
    parser.add_argument(
        "--compact", action="store_true", help="Bundle only the libraries used at runtime."
    )
    parser.add_argument(
        "--folder-launcher", action="store_true",
        help="Create a transparent portable ZIP with a CMD launcher and no custom EXE."
    )
    parser.add_argument("--sign-tool", type=Path, help="Windows SDK signtool.exe path.")
    parser.add_argument("--sign-thumbprint", help="Code-signing certificate in CurrentUser/My.")
    parser.add_argument("--timestamp-url", help="RFC3161 timestamp service supplied by your CA.")
    args = parser.parse_args()
    signing = (args.sign_tool, args.sign_thumbprint, args.timestamp_url)
    if any(signing) and not all(signing):
        parser.error("Provide --sign-tool, --sign-thumbprint and --timestamp-url together.")
    if args.sign_tool:
        if args.folder_launcher or not args.sign_tool.is_file():
            parser.error("Signing needs an EXE build and an existing SignTool executable.")
        if len(args.sign_thumbprint) != 40 or any(
            value not in "0123456789abcdefABCDEF" for value in args.sign_thumbprint
        ):
            parser.error("Use the 40-character SHA1 certificate thumbprint (not a private key).")
        parsed = urlparse(args.timestamp_url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            parser.error("Use your CA's HTTPS timestamp URL without credentials.")
    if sys.platform != "win32" or platform.machine() != "AMD64" or sys.version_info[:2] != (3, 12):
        parser.error("Build with the project's Windows x64 Python 3.12 virtual environment.")
    if args.single_exe and (args.webview_sdk or args.out.suffix.lower() != ".exe"):
        parser.error("The one-file browser build needs an .exe output and no WebView SDK.")
    if args.folder_launcher and (
        args.single_exe or args.webview_sdk or args.pip_wheel
        or args.out.suffix.lower() != ".zip"
    ):
        parser.error("The folder launcher needs a ZIP and bundled offline dependencies.")
    if args.compact and (not (args.single_exe or args.folder_launcher) or args.pip_wheel):
        parser.error("The compact build needs --single-exe or --folder-launcher.")
    if args.out.exists():
        parser.error("Output already exists. Choose a new file.")
    if hashlib.md5(args.runtime.read_bytes()).hexdigest() != RUNTIME_MD5:
        parser.error("Expected the official CPython 3.12.10 Windows x64 embeddable ZIP.")
    if (
        args.webview_sdk
        and hashlib.sha256(args.webview_sdk.read_bytes()).hexdigest() != WEBVIEW_SHA256
    ):
        parser.error("Expected the official Microsoft.Web.WebView2 1.0.4370.26 NuGet package.")
    if args.pip_wheel and (
        not args.pip_wheel.is_file()
        or not args.pip_wheel.name.startswith("pip-")
        or not args.pip_wheel.name.endswith("-py3-none-any.whl")
    ):
        parser.error("Pass a pip wheel for Python 3 downloaded from PyPI.")
    compiler = (
        Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
    )
    (ROOT / "tmp").mkdir(exist_ok=True)
    compression = 9 if args.compact else 3
    with tempfile.TemporaryDirectory(prefix="fittrack_build_", dir=ROOT / "tmp") as work:
        stage = Path(work)
        source_zip = stage / "source.zip"
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "package.py"), "--out", str(source_zip)],
            check=True,
        )
        launcher = stage / "FitTrack.exe"
        bundle_zip = stage / "bundle.zip" if args.single_exe else args.out
        compiler_options = []
        launcher_source = "FitTrackLauncher.cs"
        if args.webview_sdk:
            launcher_source = "FitTrackDesktop.cs"
            compiler_options = [
                "/target:winexe", "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll",
            ]
            with zipfile.ZipFile(args.webview_sdk) as sdk:
                for name, archive_path in WEBVIEW_FILES.items():
                    if name.startswith("Microsoft.") and name.endswith(".dll"):
                        reference = stage / name
                        reference.write_bytes(sdk.read(archive_path))
                        compiler_options.append(f"/r:{reference}")
        if not args.folder_launcher:
            compile_launcher(compiler, launcher, compiler_options, launcher_source)
            sign_and_verify(launcher, args)
        with (
            zipfile.ZipFile(bundle_zip, "x", zipfile.ZIP_DEFLATED, compresslevel=compression) as output,
            zipfile.ZipFile(source_zip) as source,
            zipfile.ZipFile(args.runtime) as runtime,
        ):
            for name in source.namelist():
                if args.compact and (
                    name not in COMPACT_APP_FILES and not name.startswith(COMPACT_APP_PREFIXES)
                ):
                    continue
                output.writestr(name, source.read(name))
            for name in runtime.namelist():
                if name != "python312._pth":
                    output.writestr(f"runtime/{name}", runtime.read(name))
            paths = ["python312.zip", ".", "..", "Lib\\site-packages"]
            if args.pip_wheel:
                wheel = args.pip_wheel.name
                output.write(args.pip_wheel, f"runtime/bootstrap/{wheel}")
                paths.append(f"bootstrap\\{wheel}")
            output.writestr("runtime/python312._pth", "\n".join(paths + ["import site", ""]))
            if args.folder_launcher:
                output.write(ROOT / "scripts" / "Start FitTrack.cmd", "Start_FitTrack.cmd")
                output.writestr("START_HERE.txt", (
                    "FITTRACK AI - PORTABLE FOLDER EDITION\r\n\r\n"
                    "1. Extract ALL ZIP contents to a writable folder.\r\n"
                    "2. Double-click Start FitTrack.cmd. Your browser opens automatically.\r\n"
                    "3. Keep the console open; Ctrl+C stops the server.\r\n\r\n"
                    "Python and libraries are included; no installation or admin access needed.\r\n"
                    "Online AI needs internet and your own test key in Account Profile > AI Settings.\r\n"
                    "No personal database, photos or API credentials are included.\r\n"
                    "Weight estimates use an unvalidated synthetic demo model.\r\n"
                    "This format removes the custom self-extracting EXE. It does not certify\r\n"
                    "that all antivirus products will accept this application. Never disable\r\n"
                    "security software to run a blocked file; report the detection instead.\r\n"
                ))
            else:
                output.write(launcher, "FitTrack.exe")
            if args.webview_sdk:
                with zipfile.ZipFile(args.webview_sdk) as sdk:
                    for name, archive_path in WEBVIEW_FILES.items():
                        output.writestr(name, sdk.read(archive_path))
            if not args.pip_wheel:
                bundle_dependencies(output, args.compact)
        if args.single_exe:
            executable = stage / "FitTrack-OneFile.exe"
            mode = "/define:FITTRACK_LIGHT" if args.pip_wheel else "/define:FITTRACK_OFFLINE"
            subprocess.run(
                [
                    str(compiler),
                    "/nologo",
                    "/platform:x64",
                    mode,
                    f"/out:{executable}",
                    "/r:System.IO.Compression.dll",
                    "/r:System.IO.Compression.FileSystem.dll",
                    f"/resource:{bundle_zip},FitTrack.Bundle.zip",
                    str(ROOT / "scripts" / "FitTrackOneFile.cs"),
                ],
                check=True,
            )
            sign_and_verify(executable, args)
            with args.out.open("xb") as destination, executable.open("rb") as binary:
                shutil.copyfileobj(binary, destination)
    print(f"Built {args.out} ({args.out.stat().st_size / (1024 ** 2):.0f} MiB)")


def compile_launcher(compiler, launcher, compiler_options, launcher_source):
    subprocess.run(
        [
            str(compiler),
            "/nologo",
            "/platform:x64",
            f"/out:{launcher}",
            *compiler_options,
            str(ROOT / "scripts" / launcher_source),
        ],
        check=True,
    )


def sign_and_verify(executable, args):
    if not args.sign_tool:
        return
    subprocess.run(
        [
            str(args.sign_tool), "sign", "/s", "My", "/sha1", args.sign_thumbprint,
            "/fd", "SHA256", "/tr", args.timestamp_url, "/td", "SHA256", str(executable),
        ],
        check=True,
    )
    subprocess.run(
        [str(args.sign_tool), "verify", "/pa", "/all", "/v", str(executable)],
        check=True,
    )


if __name__ == "__main__":
    main()
