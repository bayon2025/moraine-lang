from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class SDKSmokeTests(unittest.TestCase):
    def test_outside_sdk_starter_and_lsp(self):
        with tempfile.TemporaryDirectory() as temp:
            result = subprocess.run([sys.executable, str(ROOT / "tools/sdk_smoke.py")],
                                    cwd=temp, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("starter, lock, fmt, native build/run/test and stdio LSP passed", result.stdout)
