"""CLI tests use mocks; they never access USB or write firmware."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from station_root import cli


class HeadlessCLITests(unittest.TestCase):
    def invoke(self, argv):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            patch("station_root.cli.Workflow") as flow_factory,
            patch("station_root.cli.Dependencies") as dep_factory,
        ):
            flow = flow_factory.return_value
            dependencies = dep_factory.return_value
            status = cli.run(argv, input_stream=io.StringIO(), out=stdout, err=stderr)
            return status, stdout.getvalue(), stderr.getvalue(), flow, dependencies, flow_factory

    def test_doctor_reports_readiness_as_json(self):
        with (
            patch("station_root.cli.Workflow"),
            patch("station_root.cli.Dependencies") as deps,
        ):
            deps.return_value.inspect.return_value = {
                "ready": True,
                "adb": True,
                "builder": True,
                "usb": True,
                "config": {"distro": "Ubuntu"},
            }
            out, err = io.StringIO(), io.StringIO()
            status = cli.run(["doctor", "--json"], input_stream=io.StringIO(), out=out, err=err)
        self.assertEqual(status, 0)
        report = json.loads(out.getvalue())
        self.assertTrue(report["ready"])
        self.assertEqual(report["distro"], "Ubuntu")

    def test_doctor_missing_dependencies_returns_diagnostic_code(self):
        with patch("station_root.cli.Dependencies") as deps:
            deps.return_value.inspect.return_value = {
                "ready": False,
                "adb": False,
                "builder": False,
                "usb": False,
                "config": {},
            }
            out = io.StringIO()
            status = cli.run(["doctor", "--json"], input_stream=io.StringIO(), out=out, err=io.StringIO())
        self.assertEqual(status, 3)
        self.assertFalse(json.loads(out.getvalue())["ready"])

    def test_noninteractive_write_requires_explicit_permission(self):
        for command in (
            ["root", "install"],
            ["root", "restore"],
            ["dependencies", "install"],
            ["homebrew", "update"],
        ):
            with self.subTest(command=command):
                code, out, _, workflow, deps, _ = self.invoke(command + ["--json"])
                self.assertEqual(code, 2)
                self.assertIn("--yes", json.loads(out)["error"])
                workflow.install.assert_not_called()
                workflow.unroot.assert_not_called()
                workflow.connect.assert_not_called()
                workflow.update_homebrew.assert_not_called()
                deps.install.assert_not_called()
                workflow.close.assert_called_once()

    def test_root_install_uses_existing_safe_pipeline(self):
        with tempfile.TemporaryDirectory() as folder:
            output, error = io.StringIO(), io.StringIO()
            with patch("station_root.cli.Workflow") as flows:

                def simulate_install(config):
                    Path(config["work"], "session.json").write_text(
                        json.dumps({"state": "root-and-homebrew-verified", "serial": "mini-1", "ota_disabled": True}),
                        encoding="utf-8",
                    )

                flows.return_value.install.side_effect = simulate_install
                code = cli.run(
                    ["root", "install", "--yes", "--workspace", folder, "--json"],
                    input_stream=io.StringIO(),
                    out=output,
                    err=error,
                )
                config = flows.return_value.install.call_args.args[0]
                self.assertTrue(config["block_updates"])
                self.assertTrue(config["_managed_dependencies"])
                self.assertEqual(config["work"], str(Path(folder).resolve()))
                flows.return_value.close.assert_called_once()
            self.assertEqual(code, 0)
            report = json.loads(output.getvalue())
            self.assertEqual(report["state"], "root-and-homebrew-verified")
            self.assertTrue(report["ota_disabled"])

    def test_explicit_backup_restore_uses_readback_guarded_workflow(self):
        code, stdout, _, flow, _, _ = self.invoke(["root", "restore", "--backup", "backup.bin", "--yes", "--json"])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(stdout)["restored"])
        flow.connect.assert_called_once()
        flow.restore.assert_called_once()
        flow.reboot.assert_called_once()
        flow.unroot.assert_not_called()

    def test_session_restore_calls_existing_verified_unroot(self):
        code, stdout, _, flow, _, _ = self.invoke(["root", "restore", "--yes", "--json"])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(stdout)["ok"])
        flow.unroot.assert_called_once()
        flow.restore.assert_not_called()

    def test_verify_and_backup_are_available_without_yes(self):
        with patch("station_root.cli.Workflow") as flows:
            flows.return_value.verify.return_value = "mini-station"
            output = io.StringIO()
            code = cli.run(
                ["root", "verify", "--serial", "mini-station", "--json"],
                input_stream=io.StringIO(),
                out=output,
                err=io.StringIO(),
            )
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output.getvalue())["serial"], "mini-station")
            self.assertEqual(flows.return_value.verify.call_args.args[0]["serial"], "mini-station")

        with patch("station_root.cli.Workflow") as flows:
            flows.return_value.backup.return_value = (Path("backup.bin"), "a" * 64)
            output = io.StringIO()
            code = cli.run(["backup", "--json"], input_stream=io.StringIO(), out=output, err=io.StringIO())
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output.getvalue())["sha256"], "a" * 64)
            flows.return_value.connect.assert_called_once()

    def test_capture_is_read_only_and_uses_native_transport_on_windows(self):
        from station_root.winusb_transport import NativeTransport

        with (
            patch("station_root.cli.sys.platform", "win32"),
            patch("station_root.cli.Workflow") as flows,
            patch("station_root.cli.time.monotonic", side_effect=[0, 0, 0, 1]),
            patch("station_root.cli.time.sleep"),
        ):
            flow = flows.return_value
            flow.device.return_value.identify.return_value = bytes.fromhex("0007001000000000")
            out = io.StringIO()
            code = cli.run(
                ["capture", "--hold", "1", "--timeout", "3", "--json"],
                input_stream=io.StringIO(),
                out=out,
                err=io.StringIO(),
            )
            self.assertEqual(code, 0)
            self.assertIs(flow.transport_type, NativeTransport)
            self.assertEqual(flow.usb_wait_seconds, 3)
            flow.connect.assert_called_once()
            flow.heartbeat.assert_called_once()
            flow.backup.assert_not_called()
            flow.install.assert_not_called()
            flow.close.assert_called_once()
            self.assertEqual(json.loads(out.getvalue())["usb_backend"], "native")

    def test_explicit_libusb_keeps_original_transport(self):
        with (
            patch("station_root.cli.sys.platform", "win32"),
            patch("station_root.cli.Workflow") as flows,
            patch("station_root.cli.Dependencies") as deps,
        ):
            deps.return_value.inspect.return_value = dict(ready=True, adb=True, builder=True, usb=True, config={})
            out = io.StringIO()
            code = cli.run(
                ["doctor", "--usb-backend", "libusb", "--json"], input_stream=io.StringIO(), out=out, err=io.StringIO()
            )
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out.getvalue())["usb_backend"], "libusb")
            self.assertNotIn("transport_type", vars(flows.return_value))

    def test_jsonl_has_machine_readable_progress_and_result(self):
        out = io.StringIO()
        with patch("station_root.cli.Workflow") as flows:

            def simulate_update(config):
                flows.call_args.kwargs["log"]("starting")
                flows.call_args.kwargs["progress"](4, 10)
                flows.return_value.phase("complete")

            flows.return_value.update_homebrew.side_effect = simulate_update
            code = cli.run(
                ["homebrew", "update", "--yes", "--jsonl"],
                input_stream=io.StringIO(),
                out=out,
                err=io.StringIO(),
            )
        self.assertEqual(code, 0)
        events = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([e["event"] for e in events], ["log", "progress", "phase", "result"])
        self.assertEqual(events[1]["percent"], 40)
        self.assertTrue(events[-1]["ok"])

    def test_failure_returns_machine_readable_error_and_closes_transport(self):
        with patch("station_root.cli.Workflow") as flows:
            flows.return_value.verify.side_effect = RuntimeError("No speaker")
            out = io.StringIO()
            code = cli.run(["root", "verify", "--json"], input_stream=io.StringIO(), out=out, err=io.StringIO())
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(out.getvalue())["error"], "No speaker")
            flows.return_value.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
