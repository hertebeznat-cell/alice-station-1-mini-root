"""Keep USB on the Mac and run only the offline UBI builder in Docker."""

import os
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from .environment import run_capture

IMAGE = "station-mini-builder:1"


def builder_ready():
    try:
        return run_capture(["docker", "image", "inspect", IMAGE], timeout=15)[0] == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def setup_builder(root, run):
    if builder_ready():
        return
    try:
        if run_capture(["docker", "info"], timeout=20)[0]:
            raise RuntimeError("Запустите Docker Desktop или Colima и повторите настройку.")
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("Для сборки образа установите и запустите Docker.") from exc
    scripts = root / "scripts"
    run(["docker", "build", "-t", IMAGE, "-f", str(scripts / "Dockerfile.macos"), str(scripts)])


@contextmanager
def build_command(root, source, public, output):
    # Never mount the workspace, which contains adbkey and unrelated backups.
    report = output.with_suffix(".json")
    if output.exists() or report.exists():
        raise FileExistsError(output)
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp)
        command = [
            "docker",
            "run",
            "--rm",
            "--network=none",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "-v",
            f"{root / 'station_root'}:/app/station_root:ro",
            "-v",
            f"{source}:/input.ubi:ro",
            "-v",
            f"{public}:/adbkey.pub:ro",
            "-v",
            f"{stage}:/out",
            IMAGE,
            "/input.ubi",
            "/adbkey.pub",
            "/out/system.ubi",
        ]
        try:
            yield command
        finally:
            diagnostic = stage / "system.diagnostics.json"
            if diagnostic.is_file():
                diagnostic.replace(output.with_suffix(".diagnostics.json"))
        # Hard links publish complete files without overwriting existing results.
        os.link(stage / "system.json", report)
        try:
            os.link(stage / "system.ubi", output)
        except OSError:
            report.unlink()
            raise
