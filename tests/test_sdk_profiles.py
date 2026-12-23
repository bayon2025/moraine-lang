import pathlib
import subprocess
import sys
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
CLI = [sys.executable, str(ROOT / "moraine.py")]


class SDKTests(unittest.TestCase):
    def command(self, *args, code=0):
        result = subprocess.run([*CLI, *map(str, args)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def test_four_sdk_profiles(self):
        result = self.command("sdk", "check", ROOT / "examples/sdk.json")
        self.assertEqual(result.stdout.splitlines(), ["core: ok", "hosted: ok", "kernel: ok", "user: ok"])
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td) / "pure.o"
            self.command("sdk", "build", ROOT / "examples/sdk.json", "--profile", "core", "-o", out)
            self.assertGreater(out.stat().st_size, 0)

    def test_target_capability_spans(self):
        examples = [
            ("core", 'import io "std:io";', "profile core forbids hosted std:io"),
            ("user", 'import io "std:io";', "profile user forbids hosted std:io"),
            ("kernel", 'import io "std:io";', "profile kernel forbids hosted std:io"),
            ("user", 'extern "C" fn printf() -> unit;', "unsupported ring3 external ABI: printf"),
            ("kernel", 'extern "C" fn printf() -> unit;', "unsupported freestanding external ABI: printf"),
            ("core", 'extern "C" fn putchar(x: i32) -> i32;', "unsupported core external ABI: putchar"),
            ("core", 'export fn main() -> i32 { using a = alloc_u8(2u32); return 0; }', "profile core forbids heap"),
        ]
        with tempfile.TemporaryDirectory() as td:
            source = pathlib.Path(td) / "case.mor"
            for profile, program, expected in examples:
                with self.subTest(profile=profile, expected=expected):
                    source.write_text(program + "\n")
                    result = self.command("check", source, "--profile", profile, code=1)
                    self.assertIn(":1:", result.stderr)
                    self.assertIn("^", result.stderr)
                    self.assertIn(expected, result.stderr)

    def test_sdk_rejects_manifest_hooks_escape_and_duplicates(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            manifest = root / "bad.json"
            for text in (
                '{"version":1,"targets":{"core":"../out.mor"}}',
                '{"version":1,"targets":{"core":"a.mor","core":"b.mor"}}',
                '{"version":1,"targets":{"core":"a.mor"},"scripts":["echo nope"]}',
                '{"version":true,"targets":{"core":"a.mor"}}',
            ):
                manifest.write_text(text)
                self.command("sdk", "check", manifest, code=1)
            (root / "link.mor").symlink_to(ROOT / "examples/core-target.mor")
            manifest.write_text('{"version":1,"targets":{"core":"link.mor"}}')
            self.assertIn("symbolic link", self.command("sdk", "check", manifest, code=1).stderr)


    def test_checked_integer_conversion(self):
        import resource
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td)
            source = path / "cast.mor"
            out = path / "cast"
            source.write_text("export fn main() -> i32 { if narrow_u32(widen_u64(4294967295u32)) == 4294967295u32 {return 0;} return 9;}\n")
            self.command("build", source, "-o", out)
            self.assertEqual(subprocess.run([out], timeout=3).returncode, 0)
            source.write_text("export fn main() -> i32 {let bad:u32=narrow_u32(4294967296u64); return 0;}\n")
            self.command("build", source, "-o", out)
            def no_core():
                resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            self.assertLess(subprocess.run([out], timeout=3, preexec_fn=no_core).returncode, 0)
            source.write_text("export fn main() -> i32 {let bad:u32=narrow_u32(3u32); return 0;}\n")
            result = self.command("check", source, code=1)
            self.assertIn("expected u64", result.stderr)
            self.assertIn("^", result.stderr)
