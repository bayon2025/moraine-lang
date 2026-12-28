"""Clean-user extension export, locked project creation and a real local API."""
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from test_desktop import available

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, str(ROOT / "moraine.py")]
QUICK = [sys.executable, str(ROOT / "tools/quickstart.py")]


class Quickstart(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.work = Path(td.name).resolve()
        (self.work / "home").mkdir()
        self.env = {**os.environ, "HOME": str(self.work / "home"),
                    "PYTHONDONTWRITEBYTECODE": "1", "SDL_VIDEODRIVER": "dummy",
                    "SDL_RENDER_DRIVER": "software", "SDL_AUDIODRIVER": "dummy",
                    "SDL_MAC_BACKGROUND_APP": "1"}

    def command(self, command, *args, code=0):
        r = subprocess.run([*map(str, command), *map(str, args)], cwd=self.work,
                           env=self.env, capture_output=True, timeout=60)
        self.assertEqual(r.returncode, code, r.stderr.decode(errors="replace"))
        return r.stdout

    def test_archive_catalog_and_non_overwrite(self):
        self.assertIn(b"petdemo@1.3.1", self.command(QUICK, "list"))
        first, second = self.work / "first", self.work / "second"
        self.command(QUICK, "export", "petdemo", first)
        self.command(QUICK, "export", "petdemo", second)
        self.assertEqual({p.name for p in first.iterdir()},
                         {"petdemo.morpkg", "modelclient.morpkg", "modelsettings.morpkg"})
        for p in first.iterdir():
            self.assertEqual(p.read_bytes(), (second / p.name).read_bytes())
            self.command(CLI, "package", "verify", p)
        before = {p.name: p.read_bytes() for p in first.iterdir()}
        self.command(QUICK, "export", "petdemo", first, code=1)
        self.assertEqual(before, {p.name: p.read_bytes() for p in first.iterdir()})
        link = self.work / "link"
        link.symlink_to(first, target_is_directory=True)
        self.command(QUICK, "create", "api", link, code=1)
        self.assertTrue(link.is_symlink())

    def test_all_templates_and_exact_locked_imports(self):
        for name in ("api", "crud", "mysql", "desktop", "chat", "zh-api",
                     "zh-crud", "zh-mysql", "zh-desktop", "zh-chat", "zh-crud-dev", "zh-rest-dev"):
            with self.subTest(name=name):
                project = self.work / name
                self.command(QUICK, "create", name, project)
                self.assertTrue((project / "moraine.lock").is_file())
                self.assertEqual(project.stat().st_mode & 0o777, 0o700)
                self.command(CLI, "project", "check", "--locked", "--project", project)
                self.assertTrue((project / "vendor").is_dir())
                before = (project / "main.mor").read_bytes()
                self.command(QUICK, "create", name, project, code=1)
                self.assertEqual((project / "main.mor").read_bytes(), before)
                self.assertEqual((project / "main.zh").is_file(), name.startswith("zh-"))

    def test_direct_quickstarts_and_edit_prepare_run(self):
        import sqlite3
        listing=self.command(QUICK,"list")
        for template in ("zh-direct-codec","zh-direct-http","zh-direct-sqlite"):
            self.assertIn(template.encode(),listing)
            target=self.work/template
            self.command(QUICK,"create",template,target)
            self.assertEqual(target.stat().st_mode&0o777,0o700)
            self.assertFalse((target/"vendor").exists())
            self.assertFalse((target/".moraine").exists())
            self.assertEqual(set(p.name for p in target.iterdir()),{"main.zh","main.mor","moraine.json","moraine.lock"})
            self.command(CLI,"project","check","--locked","--project",target)
            self.command(QUICK,"create",template,target,code=1)
        codec=self.work/"zh-direct-codec"
        self.command(CLI,"zh","run","--project",codec,"--locked",codec/"main.zh")
        db=self.work/"zh-direct-sqlite";source=db/"main.zh"
        source.write_text(source.read_text().replace("中文记录","新记录"))
        self.command(CLI,"zh","prepare","--project",db,"--locked",source)
        self.command(CLI,"project","build","--project",db,"--locked")
        proc=subprocess.run([db/".moraine/directdb"],cwd=db,capture_output=True,timeout=5)
        self.assertEqual(proc.returncode,0,proc.stderr)
        with sqlite3.connect(db/"direct.db") as connection:
            self.assertEqual(connection.execute("select id,title from records").fetchall(),[(9223372036854775807,"新记录")])
        project=self.work/"zh-direct-http";source=project/"main.zh"
        source.write_text(source.read_text().replace('"/health"','"/status"'))
        self.command(CLI,"zh","prepare","--project",project,"--locked",source)
        self.command(CLI,"zh","run","--project",project,"--locked",source,code=1)
        self.command(CLI,"project","build","--project",project,"--locked")
        import select
        with subprocess.Popen([project/".moraine/directhttp"],cwd=project,stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0) as proc:
            try:
                self.assertTrue(select.select([proc.stdout],[],[],10)[0])
                port=int(proc.stdout.readline());client=http.client.HTTPConnection("127.0.0.1",port,timeout=3)
                try:
                    client.request("GET","/status");response=client.getresponse()
                    self.assertEqual(response.status,200)
                    self.assertEqual(json.loads(response.read()),{"status":"中文接口正常"})
                finally:client.close()
                self.assertEqual(proc.wait(timeout=5),0)
            finally:
                if proc.poll() is None:proc.kill();proc.wait()

    def test_public_cli_rest_template_ready_to_run_and_port_validation(self):
        import select
        import sqlite3
        cli = [ROOT / "moraine", "quickstart"]
        self.assertEqual(self.command(cli, "list"), self.command(QUICK, "list"))
        self.assertIn(b"zh-rest-dev", self.command(cli, "list"))
        for template, port in (("zh-rest-dev", -1), ("zh-rest-dev", 80),
                               ("zh-rest-dev", 65536), ("zh-api", 0)):
            with self.subTest(template=template, port=port):
                target = self.work / f"invalid-{template}-{port}"
                self.command(cli, "create", template, target, "--port", port, code=2)
                self.assertFalse(target.exists())
        exports = self.work / "包 exports"
        self.command(cli, "export", "recordcrud", exports)
        self.command(CLI, "package", "verify", exports / "recordcrud.morpkg")
        target = self.work / "中文 REST project"
        self.command(cli, "create", "zh-rest-dev", target, "--port", 0)
        self.assertIn("记录.serve_rest_dev(0, 100000", (target / "main.zh").read_text())
        self.assertTrue((target / "moraine.lock").is_file())
        before = (target / "main.zh").read_bytes()
        self.command(cli, "create", "zh-rest-dev", target, "--port", 8766, code=1)
        self.assertEqual((target / "main.zh").read_bytes(), before)
        self.command(CLI, "project", "build", "--locked", "--project", target)
        with subprocess.Popen([str(target / ".moraine/zhrestdev")], cwd=target,
                              env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0) as proc:
            try:
                self.assertTrue(select.select([proc.stdout], [], [], 10)[0])
                self.assertIn(b"REST", proc.stdout.readline())
                self.assertTrue(select.select([proc.stdout], [], [], 10)[0])
                line = proc.stdout.readline()
                self.assertRegex(line, rb"^port=\d+\n$")
                port = int(line.split(b"=")[1])
                def request(method, path, payload=None):
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                    body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
                    try:
                        conn.request(method, path, body=body, headers={"Content-Type": "application/json"} if body else {})
                        response = conn.getresponse()
                        data = response.read()
                        return response.status, json.loads(data) if data else None
                    finally:
                        conn.close()
                self.assertEqual(request("GET", "/health"), (200, {"ok": 1}))
                self.assertEqual(request("POST", "/records", {"id": 7, "value": 1, "label": "你好😀"})[0], 201)
                self.assertEqual(request("GET", "/records/7"), (200, {"id": 7, "value": 1, "label": "你好😀"}))
                self.assertEqual(request("PUT", "/records/7", {"value": 2, "label": "更新"})[0], 200)
                self.assertEqual(request("GET", "/records/7"), (200, {"id": 7, "value": 2, "label": "更新"}))
                with sqlite3.connect(target / "items.db") as db:
                    self.assertEqual(db.execute("select id, value, label from items where id=7").fetchone(), (7, 2, "更新"))
                self.assertEqual(request("DELETE", "/records/7")[0], 200)
                self.assertEqual(request("GET", "/records/7")[0], 404)
            finally:
                proc.terminate()
                proc.wait(timeout=5)

    def test_created_chinese_api_real_request(self):
        project = self.work / "api"
        self.command(QUICK, "create", "zh-api", project)
        self.command(CLI, "project", "build", "--locked", "--project", project)
        executable = project / ".moraine" / "zhrecords"
        with subprocess.Popen([str(executable)], cwd=project, env=self.env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                # Use an independent client thread so a broken startup cannot
                # block the test indefinitely.
                import queue
                import threading
                lines = queue.Queue()
                def read_port():
                    for line in proc.stdout:
                        lines.put(line)
                reader = threading.Thread(target=read_port, daemon=True)
                reader.start()
                port = None
                for _ in range(5):
                    line = lines.get(timeout=5)
                    if line.startswith(b"port="):
                        port = int(line[5:])
                        break
                self.assertIsNotNone(port)
                def request(method, path, data=None):
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                    try:
                        conn.request(method, path, body=data, headers={"Content-Type": "application/json"} if data else {})
                        response = conn.getresponse()
                        body = response.read()
                        return response.status, json.loads(body) if body else None
                    finally:
                        conn.close()
                self.assertEqual(request("GET", "/health")[0], 200)
                status, response = request("POST", "/api/summary",
                                           json.dumps({"value": 7, "label": "你好😀é👩‍💻"}, ensure_ascii=False).encode())
                self.assertEqual((status, response), (200, {"result": 36}))
                self.assertEqual(request("POST", "/api/summary", b'{"value":-1,"label":"x"}')[0], 400)
                self.assertEqual(request("POST", "/api/echo", b'{"text":"ok"}'), (200, {"text": "ok"}))
                self.assertEqual(proc.wait(timeout=5), 0)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                if "reader" in locals():
                    reader.join(timeout=2)

    def test_development_crud_survives_idle_and_old_request_cap(self):
        import select
        import time
        project = self.work / "dev"
        self.command(QUICK, "create", "zh-crud-dev", project)
        source = project / "main.zh"
        source.write_text(source.read_text().replace("8765, 100000", "0, 67"))
        (project / "main.mor").write_bytes(self.command(CLI, "zh", "lower", "--project", project, source))
        self.command(CLI, "project", "lock", "--project", project)
        self.command(CLI, "project", "build", "--locked", "--project", project)
        with subprocess.Popen([str(project / ".moraine" / "zhcruddev")], cwd=project,
                              env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0) as proc:
            try:
                self.assertTrue(select.select([proc.stdout], [], [], 10)[0])
                self.assertIn("开发服务".encode(), proc.stdout.readline())
                self.assertTrue(select.select([proc.stdout], [], [], 10)[0])
                line = proc.stdout.readline()
                self.assertRegex(line, rb"^port=\d+\n$")
                port = int(line.split(b"=")[1])
                def request(method, path, body=None):
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                    try:
                        conn.request(method, path, body=body, headers={"Content-Type": "application/json"} if body else {})
                        response = conn.getresponse()
                        data = response.read()
                        return response.status, json.loads(data) if data else None
                    finally:
                        conn.close()
                self.assertEqual(request("POST", "/records/create", b'{"id":7,"value":42,"label":"dev"}')[0], 201)
                time.sleep(31)  # cross both the old 20s demo timeout and a real idle poll
                self.assertEqual(request("GET", "/record?id=7"), (200, {"id": 7, "value": 42, "label": "dev"}))
                for _ in range(65):
                    self.assertEqual(request("GET", "/health"), (200, {"ok": 1}))
                self.assertEqual(proc.wait(timeout=5), 0)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()

    @unittest.skipUnless(available(), "requires installed SDL2 native ABI")
    def test_created_desktop_native(self):
        project = self.work / "desktop"
        self.command(QUICK, "create", "desktop", project)
        self.command(CLI, "project", "build", "--locked", "--project", project)
        self.assertEqual(self.command([project / ".moraine" / "morcanvas"], "hidden"), b"canvas closed\n")
