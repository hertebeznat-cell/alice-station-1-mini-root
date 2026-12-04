"""The WSL image builder must support Ubuntu 22.04's Python 3.10."""

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from station_root.image_builder import sha256


class HashCompatibilityTests(unittest.TestCase):
    def test_hash_without_python311_file_digest(self):
        data = b"station-mini-root" * 100000
        expected = hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "backup.bin"
            path.write_bytes(data)
            with patch("hashlib.file_digest", side_effect=AssertionError("Python 3.11 only"), create=True):
                self.assertEqual(sha256(path), expected)


if __name__ == "__main__":
    unittest.main()
