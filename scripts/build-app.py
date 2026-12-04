"""Run on each target OS: python scripts/build-app.py. No device access."""

from PyInstaller.archive.readers import CArchiveReader
import os
import subprocess
import sys
import hashlib
import json
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from station_root import __version__  # noqa: E402

# PyInstaller treats missing optional imports as warnings and can otherwise
# produce an EXE that silently depends on a DLL installed on the build machine.
# Verify the exact packaged backend before starting either platform's build.
try:
    import libusb_package
    from station_root.usb_transport import make_backend

    library = libusb_package.get_library_path()
    if not library or not library.is_file():
        raise RuntimeError("libusb-package contains no library for this platform")
    make_backend()
except Exception as exc:
    raise RuntimeError(
        "Cannot package the USB runtime. Install requirements.txt in this "
        "build interpreter before retrying: " + str(exc)
    ) from exc

separator = os.pathsep
platform = "windows" if sys.platform == "win32" else "linux"
dist = root / "dist" if platform == "windows" else root / "dist/linux"
if os.environ.get("STATION_ROOT_DIST_DIR"):
    dist = Path(os.environ["STATION_ROOT_DIST_DIR"])
homebrew = root / "alice-homebrew"
if not (homebrew / "dist/alice-homebrew-linux-arm64").is_file():
    raise RuntimeError("Run scripts/prepare-homebrew.py before packaging the root app")


def data_arguments(paths):
    """Bundle explicit runtime files, never local bytecode caches or workspaces."""
    arguments = []
    for path in sorted(paths):
        if not path.is_file():
            raise RuntimeError("Missing runtime resource: " + str(path))
        destination = path.parent.relative_to(root).as_posix()
        arguments.extend(["--add-data", f"{path}{separator}{destination}"])
    return arguments


runtime_files = [
    *root.glob("scripts/*.sh"),
    *root.glob("scripts/*.py"),
    *root.glob("station_root/*.py"),
    root / "station_root/data/known-firmware.json",
    root / "requirements.txt",
    root / "requirements-linux.txt",
    homebrew / "scripts/install-speaker.py",
    homebrew / "scripts/start-speaker.sh",
    homebrew / "scripts/S98alice-homebrew",
    homebrew / "dist/alice-homebrew-linux-arm64",
    homebrew / "THIRD_PARTY.md",
    *(path for path in (homebrew / "licenses").rglob("*") if path.is_file()),
]
clean = [] if os.environ.get("STATION_ROOT_INCREMENTAL") == "1" else ["--clean"]
if platform == "windows":
    if not (root / "resources/station-driver-helper.exe").is_file():
        raise RuntimeError("Build native/station_driver.c first; see native/README.md")
    runtime_files.extend([root / "resources/station-driver-helper.exe", root / "resources/station-driver-helper.json"])

common = [
    "--collect-all",
    "libusb_package",
    "--hidden-import",
    "usb.backend.libusb1",
    "--exclude-module",
    "ubireader",
    "--specpath",
    str(root / "build" / "spec" / platform),
    "--distpath",
    str(dist),
    *data_arguments(runtime_files),
]

targets = [
    ("StationMiniRoot", "--windowed", root / "station_mini_root.py"),
    ("StationMiniRootCLI", "--console", root / "station_mini_root_cli.py"),
]
for name, mode, entrypoint in targets:
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            *clean,
            "--onefile",
            mode,
            "--name",
            name,
            "--workpath",
            str(root / "build" / platform / name),
            *common,
            str(entrypoint),
        ],
        cwd=root,
        check=True,
    )

# Check both built executables, not just the developer Python environment.
# Loading bundled libusb initializes a host context without opening any USB device.
for name, _, _ in targets:
    binary = dist / (name + ".exe" if platform == "windows" else name)
    archive = CArchiveReader(str(binary))
    if any("__pycache__" in item.replace("\\", "/").split("/") for item in archive.toc):
        raise RuntimeError(name + ": unexpected Python bytecode cache in the data bundle")
    member = next(
        (item for item in archive.toc if item.replace("\\", "/") == "libusb_package/" + library.name),
        None,
    )
    if (
        member is None
        or hashlib.sha256(archive.extract(member)).digest() != hashlib.sha256(library.read_bytes()).digest()
    ):
        raise RuntimeError(name + ": bundled libusb library is missing or has an invalid SHA-256")

    check_env = os.environ.copy()
    check_env.pop("PYTHONPATH", None)
    check_env.pop("PYTHONHOME", None)
    with tempfile.TemporaryDirectory(prefix="station-root-check-") as temporary:
        if name == "StationMiniRoot":
            report = Path(temporary) / "usb.json"
            subprocess.run([str(binary), "--check-usb", str(report)], check=True, timeout=60, env=check_env)
            result = json.loads(report.read_text(encoding="utf-8"))
            if (
                result.get("ready") is not True
                or result.get("frozen") is not True
                or not result.get("bundle_root")
                or not Path(result["library"]).resolve().is_relative_to(Path(result["bundle_root"]).resolve())
            ):
                raise RuntimeError("The built GUI application's USB self-check failed: " + str(result))
        else:
            # The console binary must actually return text to stdout.
            result = subprocess.run(
                [str(binary), "--version"],
                capture_output=True,
                text=True,
                check=True,
                timeout=60,
                env=check_env,
            )
            if __version__ not in result.stdout:
                raise RuntimeError("The built CLI executable did not return its version to stdout")
print("Built GUI and CLI: bundled libusb SHA-256 and frozen smoke checks PASS", flush=True)
