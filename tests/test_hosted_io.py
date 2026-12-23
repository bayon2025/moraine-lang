import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLI = str(ROOT / "moraine")


class HostedIOTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.root = pathlib.Path(self.work.name)

    def command(self, *args, status=0):
        done = subprocess.run(args, cwd=self.root, capture_output=True, timeout=20)
        self.assertEqual(done.returncode, status, done.stderr.decode(errors="replace"))
        return done

    def test_starter_has_no_ffi_and_runs(self):
        project = self.root / "starter"
        self.command(CLI, "project", "init", "--template", "starter", "--project", project)
        source = (project / "main.mor").read_text()
        self.assertIn("io.println", source)
        self.assertNotIn("unsafe", source)
        self.assertNotIn("extern", source)
        self.command(CLI, "project", "lock", "--project", project)
        self.assertEqual(self.command(CLI, "project", "run", "--project", project, "--locked").stdout,
                         b"Moraine SDK ready\n")
        self.assertIn(b"PASS starter-output",
                      self.command(CLI, "project", "test", "--project", project, "--locked").stdout)

    def test_binary_files_errors_and_no_overwrite(self):
        example = self.root / "morcopy"
        shutil.copytree(ROOT / "examples" / "morcopy", example)
        self.command(CLI, "project", "lock", "--project", example)
        built = pathlib.Path(self.command(CLI, "project", "build", "--project", example, "--locked").stdout.decode().strip())
        self.assertIn("用法".encode(), self.command(built, "--help").stdout)
        self.assertIn("用法".encode(), self.command(built, status=2).stderr)
        self.assertIn("无法打开".encode(), self.command(built, "absent", "not-created", status=3).stderr)
        self.assertFalse((self.root / "not-created").exists())
        for n, payload in enumerate((bytes(range(256)) * 100, b"")):
            source, target = self.root / f"原始-{n}", self.root / f"副本-{n}"
            source.write_bytes(payload)
            self.command(built, source, target)
            self.assertEqual(target.read_bytes(), payload)
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            self.command(built, source, target, status=4)
            self.assertEqual(target.read_bytes(), payload)
            link = self.root / f"link-{n}"
            link.symlink_to(self.root / "absent-destination")
            self.command(built, source, link, status=4)
        self.assertFalse((self.root / "absent-destination").exists())

    def test_safe_text_rejects_pointer_nul_and_wrong_profile(self):
        source = self.root / "sample.mor"
        for statement, error in (
            ('return io.print(1);', b"expected a string literal"),
            ('return io.print("a\\u0000b");', b"embedded NUL"),
            ('return io.write_text(true, "text");', b"expected i32"),
            ('return cstr("text");', b"requires an explicit unsafe block"),
        ):
            source.write_text('import io "std:io";\nexport fn moraine_main(argc: i32) -> i32 { '
                              + statement + ' }\n')
            result = self.command(CLI, "check", source, status=1)
            self.assertIn(error, result.stderr)
            self.assertIn(b"^", result.stderr)
        source.write_text('import io "std:io";\nexport fn moraine_main(argc: i32) -> i32 { return io.print("x"); }\n')
        self.assertIn(b"forbids hosted std:io",
                      self.command(CLI, "check", source, "--profile", "kernel", status=1).stderr)
