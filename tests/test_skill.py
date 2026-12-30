"""Release-distributed official skills, bounded documentation and older receipts."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import moraine_release as release
import moraine_sdk as sdk
from moraine_skill import specification
from moraine_version import VERSION

ROOT = Path(__file__).resolve().parents[1]


class SkillTests(unittest.TestCase):
    def test_concurrent_sdk_readers_still_exclude_writers(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with sdk.locked(root):
                with self.assertRaisesRegex(ValueError, "another SDK operation"):
                    with sdk.locked(root, preview=True):
                        self.fail("reader entered during update")
            with sdk.locked(root, preview=True), sdk.locked(root, preview=True):
                with self.assertRaisesRegex(ValueError, "another SDK operation"):
                    with sdk.locked(root):
                        self.fail("update entered during verification")

    def test_manifest_matches_release_and_old_receipt(self):
        data = specification()
        for path in ("skills/moraine/SKILL.md", "skills/moraine/manifest.json", "moraine_skill.py", "tests/test_skill.py"):
            self.assertIn(path, release.REQUIRED)
            self.assertNotIn(path, sdk.receipt_required("0.162.0"))
            self.assertIn(path, sdk.receipt_required(VERSION))
        for topic in data["topics"]:
            self.assertTrue(release.read_file(ROOT, topic["path"], 180000))
        self.assertEqual(data["checks"]["chinese"], "zh-diagnose-locked")

    def test_archive_install_and_cli(self):
        with tempfile.TemporaryDirectory(prefix="moraine-official-skill-") as work:
            root = Path(work).resolve()
            archive = root / "sdk.tar.gz"
            release.build_release(archive)
            # Managed offline installation exercises the same verified archive and receipt inventory.
            managed = root / "managed"
            sdk.offline(managed, archive.read_bytes())
            cli = managed / "versions" / VERSION / "moraine"
            def call(*args, code=0):
                result = subprocess.run([str(cli), *args], cwd=root, capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, code, result.stderr)
                return result.stdout
            result = json.loads(call("skill", "show", "--json"))
            self.assertEqual(result["sdkVersion"], VERSION)
            self.assertIn("Moraine", result["content"])
            self.assertIn("name: moraine", result["content"])
            self.assertIn("zh-diagnose-locked", {x["id"] for x in result["commands"]})
            self.assertIn("response-example", {x["id"] for x in result["topics"]})
            self.assertIn("BACKEND-TUTORIAL.md", call("skill", "read", "backend", "--lines", "2"))
            call("skill", "read", "../outside", code=1)
            call("skill", "read", "backend", "--lines", "301", code=1)
            state = sdk.read_state(managed)
            sdk.verify_installed(managed, VERSION, state)
            file = managed / "versions" / VERSION / "skills/moraine/SKILL.md"
            file.write_text("tampered")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                sdk.verify_installed(managed, VERSION, state)


if __name__ == "__main__":
    unittest.main()
