import errno
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLI = str(ROOT / "moraine")


class FileSystemTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = pathlib.Path(work.name).resolve()
        self.tree = self.root / "目录 sample"
        self.tree.mkdir()

    def command(self, *args, status=0):
        p = subprocess.run(args, cwd=self.root, capture_output=True, timeout=20)
        self.assertEqual(p.returncode, status, p.stderr.decode(errors="replace"))
        return p

    def build_tool(self):
        project = self.root / "morfind_project"
        shutil.copytree(ROOT / "examples" / "morfind", project)
        self.command(CLI, "project", "lock", "--project", project)
        result = self.command(CLI, "project", "build", "--project", project, "--locked")
        return pathlib.Path(result.stdout.decode().strip())

    def test_match_recurses_read_only_and_ignores_links_and_dirs(self):
        tool = self.build_tool()
        sub = self.tree / "nested"
        sub.mkdir()
        leaf = sub / "中文 日志.txt"
        leaf.write_bytes(b"contents\x00\xff")
        (self.tree / "日志 directory").mkdir()
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "日志 outside").write_text("outside")
        (sub / "循环").symlink_to(self.tree, target_is_directory=True)
        (self.tree / "外部").symlink_to(outside, target_is_directory=True)
        (self.tree / "日志 alias").symlink_to(leaf)
        self.assertEqual(self.command(tool, self.tree, "日志").stdout, "nested/中文 日志.txt\n".encode())
        self.assertEqual(self.command(tool, self.tree.name, "日志", "0", status=1).stdout, b"")
        self.assertEqual(leaf.read_bytes(), b"contents\x00\xff")
        link = self.root / "alias"
        link.symlink_to(self.tree, target_is_directory=True)
        self.command(tool, link, "日志", status=3)
        self.command(tool, link / "nested", "日志", status=3)
        self.command(tool, self.tree.name + "/../outside", "日志", status=3)
        self.command(tool, self.root / "absent", "日志", status=3)
        self.command(tool, leaf, "日志", status=3)

    def test_empty_wide_depth_and_permission_limits(self):
        tool = self.build_tool()
        self.assertEqual(self.command(tool, self.tree, "yes", status=1).stdout, b"")
        for i in range(1100):
            branch = self.tree / f"branch{i}"
            branch.mkdir()
            if i == 1099:
                (branch / "yes.txt").touch()
        self.assertEqual(self.command(tool, self.tree, "yes").stdout, b"branch1099/yes.txt\n")
        self.command(tool, self.tree, "", status=2)
        self.command(tool, self.tree, "yes", "17", status=2)
        self.command(tool, self.tree, "yes", "-1", status=2)
        secret = self.tree / "blocked"
        secret.mkdir()
        if os.geteuid() != 0:
            secret.chmod(0)
            try:
                denied = self.command(tool, self.tree, "absent", status=4)
                self.assertIn("不可访问".encode(), denied.stderr)
            finally:
                secret.chmod(0o700)
        deep = self.tree / "deep"
        for _ in range(17):
            deep = deep / "a"
        deep.mkdir(parents=True)
        (deep / 'never.txt').touch()
        limit = self.command(tool, self.tree, "never", status=4)
        self.assertIn("结果不完整".encode(), limit.stderr)
        self.command(tool, self.tree, "never", "16", status=1)

    def test_filename_escape_and_optional_non_utf8(self):
        tool = self.build_tool()
        (self.tree / "probe\n\t\x1b\\.log").touch()
        (self.tree / "probe‮.txt").touch()
        base = os.fsencode(self.tree)
        invalid = False
        try:
            fd = os.open(base + b"/probe-\xff.txt", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except OSError as e:
            # Some Mac volumes reject non-UTF-8 names rather than exposing raw bytes.
            if e.errno not in (errno.EINVAL, errno.EILSEQ, errno.ENOENT):
                raise
        else:
            os.close(fd)
            invalid = True
        result = self.command(tool, self.tree, "probe").stdout.splitlines()
        expected = [b"probe\\x0A\\x09\\x1B\\x5C.log", b"probe\\xE2\\x80\\xAE.txt"]
        if invalid:
            self.assertIn(b"probe-\\xFF.txt", result)
            expected.append(b"probe-\\xFF.txt")
        self.assertEqual(sorted(result), sorted(expected))

    def test_raw_descriptor_ops_are_bounded_and_stale_handles_rejected(self):
        source = self.root / "probe.mor"
        source.write_text('''import fs "std:fs";
export fn moraine_main(argc: i32) -> i32 {
    using name = alloc_u8(8u32);
    using tiny = alloc_u8(1u32);
    if !buffer_ok(name) { return 10; }
    if !buffer_ok(tiny) { return 10; }
    let dir: i32 = fs.open_arg(1);
    if dir < 0 { return 11; }
    if fs.kind(dir) >= 0 { return 12; }
    if fs.next(dir) != 1 { return 13; }
    if !fs.is_file(fs.kind(dir)) { return 14; }
    if fs.file_size(dir) != 8u64 { return 15; }
    if fs.read_name(dir, borrow mut tiny) != fs.name_too_long() { return 16; }
    if fs.read_name(dir, borrow mut name) != 5u32 { return 17; }
    if name[0u32] != 97u8 { return 18; }
    if fs.open_child(dir) >= 0 { return 19; }
    if fs.next(dir) != 0 { return 20; }
    if fs.file_size(dir) != fs.unknown_size() { return 21; }
    if fs.close(dir) != 0 { return 22; }
    let reopened: i32 = fs.open_arg(1);
    if reopened < 0 { return 23; }
    if reopened == dir { return 24; }
    if fs.next(dir) >= 0 { return 25; }
    if fs.close(dir) >= 0 { return 26; }
    if fs.read_name(dir, borrow mut name) != fs.invalid_name() { return 27; }
    return fs.close(reopened);
}
''')
        (self.tree / "a.txt").write_bytes(b"1234\x00567")
        compiled = self.root / "probe"
        self.command(CLI, "build", source, "-o", compiled)
        self.command(compiled, self.tree)
        for profile in ("core", "kernel", "user"):
            got = self.command(CLI, "check", source, "--profile", profile, status=1)
            self.assertIn(b"forbids hosted std:fs", got.stderr)

    def test_replacement_race_fails_closed(self):
        # Deterministic fixture only: mutate a synthetic directory between observation and open.
        source = self.root / "host_probe.c"
        source.write_text(r'''
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <sys/stat.h>
#include <unistd.h>
extern int32_t moraine_fs_root_arg(int32_t);
extern int32_t moraine_fs_next(int32_t);
extern int32_t moraine_fs_open_child(int32_t);
extern int32_t moraine_fs_close(int32_t);

int32_t moraine_main(int32_t argc) {
    int32_t dir = moraine_fs_root_arg(1);
    if (dir < 0 || moraine_fs_next(dir) != 1) return 10;
    if (rename("tree/child", "tree/old")) return 11;
    if (argc == 2) {
        if (mkdir("tree/child", 0700)) return 12;
    } else {
        if (symlink("../outside", "tree/child")) return 13;
    }
    if (moraine_fs_open_child(dir) != -4) return 14;
    return moraine_fs_close(dir);
}
''')
        executable = self.root / "host_probe"
        self.command(os.environ.get("CC", "cc"), ROOT / "stdlib" / "host.c", source, "-o", executable)
        tree = self.root / "tree"
        (tree / "child").mkdir(parents=True)
        (self.root / "outside").mkdir()
        self.command(executable, "tree")
        shutil.rmtree(tree)
        (tree / "child").mkdir(parents=True)
        self.command(executable, "tree", "link")
