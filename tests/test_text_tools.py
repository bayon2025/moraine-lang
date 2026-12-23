import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLI = str(ROOT / "moraine")


class TextToolTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)

    def command(self, *args, status=0):
        result = subprocess.run(args, cwd=self.root, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, status, result.stderr.decode(errors="replace"))
        return result

    def tool(self, name):
        project = self.root / name
        shutil.copytree(ROOT / "examples" / name, project)
        self.command(CLI, "project", "lock", "--project", project)
        result = self.command(CLI, "project", "build", "--locked", "--project", project)
        return pathlib.Path(result.stdout.decode().strip())

    def file(self, payload):
        path = self.root / "数据.txt"
        path.write_bytes(payload)
        return path

    def test_stream_search_bytes_crlf_and_final_line(self):
        log = self.tool("morlog")
        path = self.file(b"\n" + "中文".encode() + b"\r\n\xff\x00ERR\nerr\nERR")
        self.assertEqual(self.command(log, path, "ERR").stdout, b"line 3\nline 5\nmatches=2\n")
        self.assertEqual(self.command(log, path, "中文").stdout, b"line 2\nmatches=1\n")
        self.assertEqual(self.command(log, self.file(b""), "ERR").stdout, b"matches=0\n")
        self.assertEqual(self.command(log, self.file(b"AAA"), "AA").stdout, b"line 1\nmatches=1\n")
        self.assertEqual(self.command(log, self.file(b"A" * 4096), "A" * 256).stdout, b"line 1\nmatches=1\n")

    def test_log_capacity_and_errors_dont_print_false_summary(self):
        log = self.tool("morlog")
        path = self.file(b"X" * 4097 + b"\nOK\n")
        result = self.command(log, path, "OK", status=4)
        self.assertIn(b"4096", result.stderr)
        self.assertNotIn(b"matches=", result.stdout)
        self.command(log, path, "", status=2)
        self.command(log, path, "A" * 257, status=2)
        self.command(log, self.root / "missing", "OK", status=3)

    def test_config_signed_limits_and_malformed_values(self):
        config = self.tool("morconfig")
        for raw, expected in (
            (b"+2147483647", b"2147483647"), (b"-2147483648", b"-2147483648"),
            (b"-0", b"0"), (b"000017", b"17"),
        ):
            result = self.command(config, self.file(b"\t# note\r\n retries \t=\t" + raw + b"  "), "retries")
            self.assertEqual(result.stdout, expected + b"\n")
        for raw in (b"", b"+", b"-", b"2147483648", b"-2147483649", b"1e2", b"1\x00", b"7 # note"):
            self.command(config, self.file(b"retries=" + raw), "retries", status=7)
        self.command(config, self.file(b"retries=1\nother=8\nretries=2\n"), "retries", status=8)
        self.command(config, self.file(b"retriesExtra=1\n"), "retries", status=4)
        self.command(config, self.file(b""), "retries", status=4)
        self.command(config, self.file(b"standalone\nretries=1\n"), "retries", status=6)

    def test_read_line_drains_oversized_line_and_preserves_bounds(self):
        source = self.root / "probe.mor"
        source.write_text('''import io "std:io";
export fn moraine_main(argc: i32) -> i32 {
    using buf = alloc_u8(3u32);
    if !buffer_ok(buf) { return 10; }
    let file: i32 = io.open_file_arg(1);
    if file < 0 { return 11; }
    if io.read_line(file, borrow mut buf) != io.too_long() { return 12; }
    if io.read_line(file, borrow mut buf) != 2u32 { return 13; }
    if buf[0u32] != 65u8 { return 14; }
    if buf[1u32] != 13u8 { return 15; }
    if io.read_line(file, borrow mut buf) != 0u32 { return 16; }
    if io.read_line(file, borrow mut buf) != io.line_end() { return 17; }
    return io.close(file);
}
''')
        program = self.root / "probe"
        self.command(CLI, "build", source, "-o", program)
        self.command(program, self.file(b"overlong\nA\r\n\n"))

    def test_core_text_import_has_no_host_abi_or_heap(self):
        source = self.root / "pure.mor"
        source.write_text('import text "std:text";\nexport fn main() -> i32 { if text.ascii_space(9u8) { return 1; } return 0; }\n')
        ir = self.command(CLI, "ir", source, "--profile", "core").stdout
        for forbidden in (b"@moraine_os_", b"@calloc", b"@free"):
            self.assertNotIn(forbidden, ir)
        self.command(CLI, "check", source, "--profile", "kernel")
        source.write_text("export fn main() -> i32 { let bad: u8 = narrow_u8(1u64); return 0; }\n")
        self.assertIn(b"expected u32", self.command(CLI, "check", source, status=1).stderr)
