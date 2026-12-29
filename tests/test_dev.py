"""Exercise the installed-style CLI and a real loopback server."""
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest

from moraine_web import ROOT, request

CLI = ROOT / "moraine"


class DevTests(unittest.TestCase):
    def test_reload(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            subprocess.check_output([CLI, "new", "app", "--template", "zh-web",
                                     "--port", str(port)], cwd=root, timeout=60)
            source = root / "app/main.zh"
            original = source.read_text()
            cmd = [CLI, "dev", "--project", "app"]
            denied = subprocess.run(cmd, cwd=root, capture_output=True, timeout=10)
            self.assertNotEqual(denied.returncode, 0)
            self.assertIn(b"--serve", denied.stderr)
            log = root / "dev.log"
            with log.open("wb") as out:
                proc = subprocess.Popen([*cmd, "--serve"], cwd=root, stdout=out, stderr=out)

            def wait_for(message, count=1):
                until = time.monotonic() + 60
                while time.monotonic() < until and proc.poll() is None:
                    if log.read_text().count(message) >= count:
                        return
                    time.sleep(0.1)
                self.fail(log.read_text()[-1500:])

            def status(path):
                for _ in range(40):
                    try:
                        return request(port, "GET", path)[0]
                    except OSError:
                        time.sleep(0.1)
                self.fail(log.read_text()[-1500:])

            try:
                wait_for("已启动 PID")
                self.assertEqual(status("/health"), 200)
                duplicate = subprocess.run([root / "app/.moraine/server"], cwd=root,
                                           capture_output=True, timeout=5)
                self.assertEqual(duplicate.returncode, 1)
                source.write_text("函数 ???")
                wait_for("更新失败")
                self.assertEqual(status("/health"), 200)
                source.write_text(original.replace('"/health"', '"/ready"'))
                wait_for("已启动 PID", 2)
                self.assertEqual(status("/ready"), 200)
                self.assertEqual(status("/health"), 404)
                time.sleep(0.8)
                self.assertEqual(log.read_text().count("正在构建"), 3)
            finally:
                proc.terminate()
                proc.wait(timeout=15)
            self.assertEqual(proc.returncode, 0)
            with self.assertRaises(OSError):
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
