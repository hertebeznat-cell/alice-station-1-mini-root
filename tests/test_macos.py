import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from station_root import dependencies, macos
from station_root.workflow import Workflow


@patch("sys.platform", "darwin")
class MacTests(unittest.TestCase):
    def test_setup_without_linux_drivers(self):
        workflow = Mock()
        with tempfile.TemporaryDirectory() as temp, patch.dict("os.environ", {"STATION_ROOT_DATA_DIR": temp}):
            deps = dependencies.Dependencies(workflow, temp)
            with patch.object(dependencies, "find_adb", return_value="/tools/adb"):
                with patch.object(dependencies, "install_driver") as driver:
                    config = deps.install({})
                    driver.assert_not_called()
                workflow.ensure_environment.assert_called_once_with(config)
                workflow.connect.assert_called_once()
                with (
                    patch.object(macos, "builder_ready", return_value=True),
                    patch.object(dependencies, "make_backend"),
                ):
                    self.assertTrue(deps.inspect(config)["ready"])

    def test_docker_required_before_flash(self):
        with patch.object(macos, "builder_ready", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "Docker"):
                Workflow(Mock(), Mock()).ensure_environment({}, setup_if_missing=False)

    def test_isolated_output(self):
        with (
            tempfile.TemporaryDirectory(prefix="station test ") as temp,
            patch.object(macos.os, "getuid", return_value=501, create=True),
            patch.object(macos.os, "getgid", return_value=20, create=True),
        ):
            root = Path(temp)
            out = root / "result.ubi"
            public = root / "keys/adbkey.pub"
            with macos.build_command(root, root / "backup", public, out) as cmd:
                self.assertIn("--network=none", cmd)
                self.assertIn(f"{public}:/adbkey.pub:ro", cmd)
                self.assertFalse(any(arg.startswith(f"{root}:") for arg in cmd))
                stage = Path(next(arg.removesuffix(":/out") for arg in cmd if arg.endswith(":/out")))
                (stage / "system.json").write_text("{}")
                (stage / "system.ubi").write_bytes(b"test")
            self.assertFalse(stage.exists())
            self.assertEqual(out.read_bytes(), b"test")
            self.assertEqual(out.with_suffix(".json").read_text(), "{}")
            with self.assertRaises(FileExistsError), macos.build_command(root, root / "backup", public, out):
                self.fail("Existing output was accepted")
