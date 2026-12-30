"""A fresh user installs and uses a signed SDK and packages over real HTTPS."""
import contextlib
import hashlib
import html
import re
import http.client
import http.server
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from moraine_registry import openssl, public_der
from moraine_sdk import host_platform
from moraine_version import VERSION


CLI = Path(__file__).resolve().parents[1] / "moraine"
PYTHON = [sys.executable, "-E", "-s", "-S", "-B", "-X", "pycache_prefix=/dev/null"]


@contextlib.contextmanager
def https_site(site, cert, tls_key):
    """Serve only the publisher's static files, optionally corrupting one response."""
    requests = []
    corrupt = set()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = self.path.removeprefix("/repo/")
            if self.path != "/repo/" + path or not (site / path).resolve().is_relative_to(site):
                return self.send_error(404)
            requests.append(path)
            if not (site / path).is_file():
                return self.send_error(404)
            data = (site / path).read_bytes()
            if path in corrupt:
                data = bytes([data[0] ^ 1]) + data[1:]
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, tls_key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port, requests, corrupt
        finally:
            server.shutdown()
            thread.join(timeout=3)


class OnlineSiteTests(unittest.TestCase):
    def test_fresh_install_sync_and_offline_projects(self):
        tmp = tempfile.TemporaryDirectory(prefix="moraine-site-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        site = root / "site"
        sdk_key, package_key = root / "sdk.pem", root / "package.pem"
        for key in (sdk_key, package_key):
            openssl("genpkey", "-algorithm", "Ed25519", "-out", key)
            key.chmod(0o600)
        package_fp = hashlib.sha256(public_der(package_key, private=True)).hexdigest()
        cert, tls_key = root / "cert.pem", root / "tls.pem"
        openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                "-keyout", tls_key, "-out", cert, "-subj", "/CN=loopback",
                "-addext", "subjectAltName=IP:127.0.0.1")
        home = root / "fresh home"
        home.mkdir(mode=0o700)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("MORAINE_", "PYTHON"))}
        env["HOME"] = str(home)
        current = home / ".local/share/moraine/sdk/current"

        def invoke(*args, cwd=home, fail=False):
            run = subprocess.run(args, capture_output=True, text=True, timeout=180,
                                 cwd=cwd, env=env, stdin=subprocess.DEVNULL)
            self.assertNotIn("Traceback", run.stderr)
            self.assertEqual(run.returncode == 0, not fail, run.stderr + run.stdout)
            return run.stdout

        with https_site(site, cert, tls_key) as (port, requests, corrupt):
            invoke(CLI, "release", "site", "--url", f"https://127.0.0.1:{port}/repo",
                   "--allow-loopback", "--sdk-key", sdk_key, "--registry-key", package_key,
                   "--platform", host_platform(), "--sequence", "1",
                   "--expires", str(int(time.time()) + 3600), "-o", site, cwd=root)
            # Trust the publisher's copy for the digest, never a checksum from the HTTP server.
            expected = hashlib.sha256((site / "install.pyz").read_bytes()).digest()
            page = (site / "index.html").read_text(encoding="utf-8")
            self.assertIn(expected.hex(), page)
            self.assertNotIn("{{", page)
            self.assertNotIn(".vsix", page)
            self.assertIn(package_fp, page)
            manual = (site / "web.html").read_text()
            self.assertIn('href="web.html"', page)
            self.assertNotIn("无需克隆", page)
            self.assertNotIn("{{", manual)
            self.assertIn("接口 提交 &quot;/tasks&quot;", manual)
            self.assertIn("请求.严格解析为&lt;事项资料&gt;()", manual)
            for i in range(1, 10):
                self.assertIn(f'id="ch{i}"', manual)
            command = html.unescape(re.search(r'<code id="command">([^<]+)</code>', page)[1])
            self.assertEqual(len(command.splitlines()), 1)
            self.assertIn("/install.sh", command)
            env["CURL_CA_BUNDLE"] = str(cert)
            env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1"
            invoke("bash", "-c", command.replace("install.sh", "missing.sh"), fail=True)
            corrupt.add("install.pyz")
            try:
                invoke("bash", "-c", command, fail=True)
            finally:
                corrupt.clear()
            self.assertFalse(os.path.lexists(current))
            if os.environ.get("TEST_PORTABLE"):
                archive = Path(os.environ["TEST_PORTABLE"]).resolve()
                shutil.copyfile(archive, site/archive.name)
                env["MORAINE_TEST_CA"] = str(cert)
                with archive.open("rb") as stream:
                    digest = hashlib.file_digest(stream,"sha256").hexdigest()
                invoke("sh",CLI.parent/"tools/portable.sh",f"https://127.0.0.1:{port}/repo",
                       archive.name.split("-")[1],digest,expected.hex())
                del env["MORAINE_TEST_CA"]
                portable = home/".local/share/moraine/portable"/archive.name.split("-")[1]/"sdk/bin/moraine"
                self.assertEqual(invoke(portable,"--version").strip(),"Moraine "+VERSION)
                self.assertIn("web@",invoke(portable,"search","web"))
                invoke(portable,"upgrade","--online","--dry-run")
            context = ssl.create_default_context(cafile=str(cert))
            client = http.client.HTTPSConnection("127.0.0.1", port, context=context, timeout=10)
            with contextlib.closing(client):
                client.request("GET", "/repo/install.pyz")
                response = client.getresponse()
                self.assertEqual(response.status, 200)
                data = response.read()
            self.assertEqual(hashlib.sha256(data).digest(), expected)
            installer = home / "install.pyz"
            installer.write_bytes(data)
            args = [*PYTHON, installer, "--allow-loopback", "--ca-file", cert]
            self.assertFalse(current.parent.exists())
            zh, = (site / "sdk").glob("*.zh")
            zh_path = zh.relative_to(site).as_posix()
            archives = {p.relative_to(site).as_posix() for p in (site / "registry").glob("*.morpkg")}
            self.assertEqual(len(archives), 10)
            for target in (zh_path, "registry/index.sig", sorted(archives)[0]):
                with self.subTest(corrupt=target):
                    requests.clear()
                    corrupt.add(target)
                    try:
                        invoke(*args, fail=True)
                    finally:
                        corrupt.clear()
                    self.assertIn(target, requests)
                    self.assertFalse(os.path.lexists(current))
            requests.clear()
            result = invoke("bash", "-c", command + " && moraine --version")
            self.assertIn("Moraine " + VERSION, result)
            self.assertTrue({"install.sh", "install.pyz", "sdk/sdk-index.json", zh_path, "registry/index.json",
                             "registry/index.sig", *archives} <= set(requests), requests)
            self.assertTrue(any(p.startswith("sdk/") and p.endswith(".core") for p in requests))
            env["PATH"] = str(current) + os.pathsep + env["PATH"]
            self.assertEqual(shutil.which("moraine", path=env["PATH"]), str(current / "moraine"))
            installer.unlink()
            self.assertEqual(invoke("moraine", "--version").strip(), "Moraine " + VERSION)
            self.assertIn("zh .zh installed", invoke("moraine", "frontend", "list"))
            requests.clear()
            corrupt.add("registry/index.sig")
            invoke("moraine", "search", "--online", fail=True)
            corrupt.clear()
            self.assertIn("[signed]", invoke("moraine", "search", "web"))
            self.assertIn("[sdk]", invoke("moraine", "search", "web", "--bundled"))
            invoke("moraine", "registry", "sync")
            self.assertIn("registry/index.json", requests)
            requests.clear()
            invoke("moraine", "upgrade", "--online", "--dry-run")
            self.assertIn("sdk/sdk-index.json", requests)

        # Neither the installer nor the site is available. Only the verified cache remains.
        packages = json.loads(invoke("moraine", "search", "--json"))
        self.assertTrue({"web", "orm", "mysqlrecords", "pricing"} <=
                        {p["name"] for p in packages if p["source"] == "signed"})
        invoke("moraine", "new", "demo", "--zh")
        app = home / "demo"
        for package in ("web", "orm", "pricing"):
            invoke("moraine", "add", package, cwd=app)
        invoke("moraine", "update", "pricing", cwd=app)
        before = (app / "moraine.lock").read_bytes()
        invoke("moraine", "remove", "web", "--dry-run", cwd=app)
        invoke("moraine", "update", "pricing@9.9.9", cwd=app, fail=True)
        self.assertEqual((app / "moraine.lock").read_bytes(), before)
        invoke("moraine", "remove", "web", cwd=app)
        invoke("moraine", "add", "web", cwd=app)
        lock = json.loads((app / "moraine.lock").read_bytes())
        deps = [p for p in lock["packages"] if p["path"] != "."]
        self.assertEqual({p["name"] for p in deps}, {"web", "orm", "pricing"})
        for dep in deps:
            self.assertEqual(dep["source"]["kind"], "signed-registry")
            self.assertEqual(dep["source"]["fingerprint"], package_fp)
            self.assertIn("registry/" + dep["archive_sha256"] + ".morpkg", archives)
        (app / "main.zh").write_text('导入 定价 "pkg:pricing"\n\n函数 主() 返回 整数\n'
                                     '    输出 定价.合计(6, 7)\n    返回 0\n', encoding="utf-8")
        invoke("moraine", "zh", "prepare", "--project", ".", "--locked", "main.zh", cwd=app)
        self.assertEqual(invoke("moraine", "run", cwd=app).strip(), "42")
        invoke("moraine","remove","pricing",cwd=app,fail=True)
        invoke("moraine","new","empty")
        empty=home/"empty"
        invoke("moraine","add","pricing","--alias","price",cwd=empty)
        invoke("moraine","remove","price",cwd=empty)
        self.assertFalse(any((empty/"vendor").iterdir()))
        self.assertEqual(json.loads(invoke("moraine", "versions", "--verify", "--json"))["verified"],
                         [VERSION])
