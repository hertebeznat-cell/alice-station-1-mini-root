"""Headless Station Mini Root commands using the same guarded workflow as the GUI."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import __version__
from .dependencies import Dependencies, default_workspace, find_adb
from .workflow import Workflow, resource_root


def make_parser():
    parser = argparse.ArgumentParser(
        prog="station-mini-root",
        description="Station Mini Root for YNDX-0004 (headless CLI)",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    def add_options(command, *, confirmation=False):
        command.add_argument("--workspace", default=str(default_workspace()), help="Backup/key/session directory")
        command.add_argument("--adb", default="", help="ADB executable path (auto-detected by default)")
        command.add_argument("--distro", default="", help="Windows WSL distribution for the image builder")
        command.add_argument("--builder-python", default="", help="Linux image-builder Python path")
        command.add_argument("--serial", default="", help="ADB serial, if more than one device is connected")
        command.add_argument(
            "--usb-backend",
            choices=("auto", "native", "libusb"),
            default="auto",
            help="USB backend: native WinUSB on Windows, libusb on Linux by default",
        )
        output = command.add_mutually_exclusive_group()
        output.add_argument("--json", action="store_true", help="One JSON result on stdout")
        output.add_argument("--jsonl", action="store_true", help="JSON lines for progress and result on stdout")
        if confirmation:
            command.add_argument("--yes", action="store_true", help="Explicitly authorize this modifying operation")

    add_options(commands.add_parser("doctor", help="Check host dependencies without modifying anything"))
    add_options(commands.add_parser("backup", help="Read and checksum a system backup (no firmware writing)"))
    capture = commands.add_parser(
        "capture", help="Capture and hold the TPL bootloader without reading or writing flash"
    )
    add_options(capture)
    capture.add_argument("--timeout", type=int, choices=range(1, 301), default=120, metavar="1..300")
    capture.add_argument("--hold", type=int, choices=range(1, 301), default=30, metavar="1..300")

    deps = commands.add_parser("dependencies", help="Host dependency setup").add_subparsers(
        dest="operation", required=True
    )
    add_options(deps.add_parser("install", help="Install WSL/USB driver/ADB dependencies"), confirmation=True)

    root = commands.add_parser("root", help="Root operations").add_subparsers(dest="operation", required=True)
    add_options(
        root.add_parser("install", help="Backup, patch, flash, verify root and install Homebrew"), confirmation=True
    )
    add_options(root.add_parser("verify", help="Verify ADB root"))
    restore = root.add_parser("restore", help="Restore the recorded stock system, or a specified backup")
    add_options(restore, confirmation=True)
    restore.add_argument("--backup", help="Explicit backup .bin; otherwise use verified session backup")

    hb = commands.add_parser("homebrew", help="Homebrew maintenance").add_subparsers(dest="operation", required=True)
    add_options(hb.add_parser("update", help="Update Homebrew without flashing system"), confirmation=True)
    return parser


class Reporter:
    def __init__(self, args, out, err):
        self.args = args
        self.out = out
        self.err = err
        self.last_percent = None

    def event(self, kind, **fields):
        if self.args.jsonl:
            print(json.dumps({"event": kind, **fields}, ensure_ascii=False), file=self.out, flush=True)

    def log(self, message):
        self.event("log", message=str(message))
        if not self.args.jsonl:
            print(message, file=self.err, flush=True)

    def phase(self, phase):
        self.event("phase", name=phase)
        if not self.args.jsonl:
            print(f"Phase: {phase}", file=self.err, flush=True)

    def progress(self, current, total):
        percent = int(100 * current / total) if total else 0
        if percent != self.last_percent:
            self.last_percent = percent
            self.event("progress", current=current, total=total, percent=percent)
            if not self.args.jsonl and not self.args.json:
                print(f"Progress: {percent}%", file=self.err, flush=True)

    def finish(self, ok, **fields):
        result = {"ok": ok, "command": self.args.command, **fields}
        if self.args.command in ("root", "dependencies", "homebrew"):
            result["operation"] = self.args.operation
        if self.args.jsonl:
            self.event("result", **result)
        elif self.args.json:
            print(json.dumps(result, ensure_ascii=False), file=self.out, flush=True)
        elif ok:
            print("OK: " + json.dumps(fields, ensure_ascii=False), file=self.out, flush=True)
        else:
            print("ERROR: " + str(fields.get("error", "unknown error")), file=self.err, flush=True)


def confirm(args, input_stream, err):
    if not hasattr(args, "yes"):
        return
    if args.yes:
        return
    if not input_stream.isatty():
        raise PermissionError("Noninteractive operation requires explicit --yes; no changes made")
    action = f"{args.command} {args.operation}"
    print(f"Confirm {action} for YNDX-0004 (type YES): ", file=err, end="", flush=True)
    if input_stream.readline().strip() != "YES":
        raise PermissionError("Confirmation was not given; no changes made")


def configure_backend(args, workflow):
    use_native = args.usb_backend == "native" or (args.usb_backend == "auto" and sys.platform == "win32")
    if not use_native:
        return "libusb"
    if sys.platform != "win32":
        raise RuntimeError("Native WinUSB is only available on Windows; use --usb-backend libusb")
    from .winusb_transport import NativeTransport

    workflow.transport_type = NativeTransport
    return "native"


def execute_root(args, workflow, config, reporter):
    if args.operation == "verify":
        serial = workflow.verify(config)
        reporter.finish(True, serial=serial, root=True)
    elif args.operation == "install":
        workflow.install(config)
        session = json.loads((Path(config["work"]) / "session.json").read_text(encoding="utf-8"))
        reporter.finish(
            True,
            state=session.get("state"),
            serial=session.get("serial", ""),
            ota_disabled=session.get("ota_disabled", False),
        )
    elif args.operation == "restore":
        if args.backup:
            workflow.connect()
            workflow.restore(config, args.backup)
            workflow.reboot()
        else:
            workflow.unroot(config)
        reporter.finish(True, restored=True)


def execute(args, workflow, dependencies, config, reporter, backend):
    if args.command == "doctor":
        inspect = dependencies.inspect(config)
        reporter.finish(
            True,
            ready=bool(inspect["ready"]),
            adb=bool(inspect["adb"]),
            builder=bool(inspect["builder"]),
            usb=bool(inspect["usb"]),
            workspace=config["work"],
            usb_backend=backend,
            distro=inspect["config"].get("distro", ""),
        )
        return 0 if inspect["ready"] else 3
    if args.command == "dependencies":
        result = dependencies.install(config)
        reporter.finish(True, workspace=config["work"], distro=result.get("distro", ""))
    elif args.command == "capture":
        workflow.usb_wait_seconds = args.timeout
        workflow.connect()
        ident = workflow.device().identify().hex()
        deadline = time.monotonic() + args.hold
        while time.monotonic() < deadline:
            time.sleep(min(0.5, max(0, deadline - time.monotonic())))
            workflow.heartbeat()
        reporter.finish(True, identify=ident, held_seconds=args.hold, usb_backend=backend)
    elif args.command == "backup":
        workflow.connect()
        backup, digest = workflow.backup(Path(config["work"]))
        reporter.finish(True, backup=str(backup), sha256=digest)
    elif args.command == "root":
        execute_root(args, workflow, config, reporter)
    elif args.command == "homebrew":
        workflow.update_homebrew(config)
        reporter.finish(True, updated=True)
    return 0


def run(argv=None, *, input_stream=None, out=None, err=None):
    args = make_parser().parse_args(argv)
    input_stream = input_stream if input_stream is not None else sys.stdin
    out = out if out is not None else sys.stdout
    err = err if err is not None else sys.stderr
    reporter = Reporter(args, out, err)
    config = {
        "work": str(Path(args.workspace).expanduser().resolve()),
        "adb": args.adb,
        "distro": args.distro,
        "builder_python": args.builder_python,
        "serial": args.serial,
        "block_updates": True,
        "_managed_dependencies": True,
    }
    workflow = Workflow(log=reporter.log, progress=reporter.progress)
    workflow.phase = reporter.phase
    dependencies = Dependencies(workflow, resource_root())

    try:
        # Do not even inspect drivers or open USB before permission is established.
        confirm(args, input_stream, err)
        backend = configure_backend(args, workflow)
        if args.command in ("root", "homebrew"):
            config["adb"] = find_adb(args.adb) or args.adb
        return execute(args, workflow, dependencies, config, reporter, backend)
    except (Exception, KeyboardInterrupt) as exc:
        message = str(exc) if str(exc) else type(exc).__name__
        reporter.finish(False, error=message, error_type=type(exc).__name__)
        if isinstance(exc, KeyboardInterrupt):
            return 130
        if isinstance(exc, PermissionError):
            return 2
        return 1
    finally:
        workflow.close()


def main():
    raise SystemExit(run())


if __name__ == "__main__":
    main()
