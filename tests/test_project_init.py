import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ProjectInitTests(unittest.TestCase):
    def command(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "moraine.py"), "project", *map(str,args)],
                              capture_output=True, text=True, timeout=15)

    def test_init_app_and_library_check_lock_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for template, source in (("app", "main.mor"), ("library", "lib.mor")):
                with self.subTest(template=template):
                    dest = root / template
                    result = self.command("init", "--project", dest, "--template", template)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads((dest / "moraine.json").read_text())["entry"], source)
                    old = (dest / source).read_bytes()
                    self.assertNotEqual(self.command("init", "--project", dest).returncode, 0)
                    self.assertEqual((dest / source).read_bytes(), old)
                    self.assertNotEqual(self.command("check", "--locked", "--project", dest).returncode, 0)
                    lock = self.command("lock", "--project", dest)
                    self.assertEqual(lock.returncode, 0, lock.stderr)
                    checked = self.command("check", "--locked", "--project", dest)
                    self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_init_refuses_symlink_and_nonempty(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            real = root / "real"
            real.mkdir()
            target = root / "linked"
            target.symlink_to(real, target_is_directory=True)
            self.assertNotEqual(self.command("init", "--project", target).returncode, 0)
            self.assertEqual(list(real.iterdir()), [])
            (real / "keep").write_text("untouched")
            self.assertNotEqual(self.command("init", "--project", real).returncode, 0)
            self.assertEqual((real / "keep").read_text(), "untouched")
            self.assertFalse((real / "main.mor").exists())
