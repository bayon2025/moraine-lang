"""Offline dependency workflow through the public CLI and real Chinese frontend."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import moraine_deps


class DependencyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.app = self.work / "demo"
        self.cli("new", "demo", "--zh", cwd=self.work)

    def cli(self, *args, code=0, cwd=None):
        result = subprocess.run([ROOT/"moraine", *args], cwd=cwd or self.app,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout

    def snapshot(self):
        return {p.relative_to(self.app): p.read_bytes() if p.is_file() else None
                for p in self.app.rglob("*")}

    def test_chinese_package_lifecycle(self):
        source = self.app/"main.zh"
        original = source.read_bytes()
        before = self.snapshot()
        self.assertIn("db.mysql.local", self.cli("add", "mysqlrecords", "--dry-run"))
        self.assertEqual(self.snapshot(), before)
        self.cli("add", "pricing@0.1.0")
        self.assertIn("pricing -> pricing@0.1.0", self.cli("list"))
        source.write_bytes((ROOT/"examples/zh-module-library/main.zh").read_bytes())
        before = self.snapshot()
        self.cli("remove", "pricing", code=1)
        self.assertEqual(self.snapshot(), before)
        self.assertIn("42\n", self.cli("run", "--prepare"))
        self.assertEqual(self.cli("run"), "42\n")
        before = self.snapshot()
        self.cli("remove", "pricing", code=1)
        self.cli("add", "pricing", code=1)
        self.assertEqual(self.snapshot(), before)
        source.write_bytes(original)
        self.cli("run", "--prepare")
        before = self.snapshot()
        self.cli("remove", "pricing", "--dry-run")
        self.assertEqual(self.snapshot(), before)
        self.cli("remove", "pricing")
        self.assertNotIn("pricing", self.cli("list"))
        self.assertIn("你好", self.cli("run"))

    def test_archive_cache_alias_and_capabilities(self):
        for n in (1, 2):
            file = self.work/f"{n}.morpkg"
            self.cli("package", "pack", "--project", ROOT/f"examples/package-resolver-demo/number-{n}", "-o", file)
            self.cli("package", "cache-add", "--cache", self.work/"cache", file)
        self.cli("add", self.work/"1.morpkg", "--alias", "n")
        self.assertIn("n -> number@1.0.0", self.cli("list"))
        self.cli("remove", "n")
        self.cli("add", "number@1.0.0", "--cache", self.work/"cache")
        self.assertIn("number@1.0.0", self.cli("list"))
        self.cli("remove", "number")
        self.cli("add", "number", "--cache", self.work/"cache")
        self.assertIn("number@1.1.0", self.cli("list"))
        self.assertIn("db.mysql.local", self.cli("add", "mysqlrecords"))
        self.assertNotIn("db.mysql.local", json.loads((self.app/"moraine.json").read_text())["capabilities"])
        self.cli("remove", "number")
        self.assertIn("mysqlrecords", self.cli("list"))

    def test_chinese_publish_search_update(self):
        author=self.work/"author"
        author.mkdir()
        cache=self.work/"cache"
        src=author/"lib.zh"
        original=(ROOT/"examples/zh-module-library/lib.zh").read_text()
        src.write_text(original)
        def version(v):
            (author/"moraine.json").write_text(json.dumps(dict(
                name="pricing",entry="lib.mor",version=1,package_version=v,capabilities=[])))
        version("0.1.0")
        publish=["publish","--project",author,"--cache",cache]
        self.assertIn("pricing@0.1.0",self.cli(*publish,"--dry-run"))
        self.assertFalse(cache.exists())
        self.cli(*publish)
        self.assertFalse((author/"lib.mor").exists())
        self.assertIn("web@0.12.0",self.cli("search","WEB"))
        self.assertEqual(self.cli("search","missing"),"")
        self.cli("add","pricing","--alias","calc","--cache",cache)
        (self.app/"main.zh").write_text((ROOT/"examples/zh-module-library/main.zh").read_text().replace("pkg:pricing","pkg:calc"))
        self.assertIn("42\n",self.cli("run","--prepare"))
        src.write_text(original.replace("甲 * 乙","甲 + 乙"))
        self.cli(*publish,code=1)
        version("0.10.0")
        self.cli(*publish)
        rows=json.loads(self.cli("search","pric","--cache",cache,"--json"))
        self.assertEqual([x["version"] for x in rows],["0.10.0","0.1.0"])
        before=self.snapshot()
        self.assertIn("0.1.0 -> 0.10.0",self.cli("update","calc","--cache",cache,"--dry-run"))
        self.assertEqual(self.snapshot(),before)
        self.cli("update","calc@0.10.0","--cache",cache)
        self.assertIn("calc -> pricing@0.10.0",self.cli("list"))
        self.assertEqual(self.cli("run"),"13\n")
        before=self.snapshot()
        self.assertIn("Already current",self.cli("update","calc","--cache",cache))
        self.cli("update","calc@0.1.0","--cache",cache,code=1)
        self.cli("update","calc","--cache",ROOT/"examples",code=1)
        version("0.11.0")
        src.write_text(original.replace("合计","另计"))
        self.cli(*publish)
        self.cli("update","calc","--cache",cache,code=1)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.cli("run"),"13\n")
        (author/"lib.mor").write_text("stale")
        self.cli(*publish,code=1)

    def test_publish_pinned_dependencies(self):
        author=self.work/"author"
        cache=self.work/"cache"
        self.cli("new",author)
        cfg=author/"moraine.json"
        data=json.loads(cfg.read_text())
        data.update(name="calculation",package_version="1.0.0")
        cfg.write_text(json.dumps(data))
        (author/data["entry"]).write_text("pub fn result()->i32 {return 1;}\n")
        self.cli("project","lock","--project",author)
        number=ROOT/"examples/package-resolver-demo/number-1"
        self.cli("package","pack","--project",number,"-o",self.work/"number.morpkg")
        self.cli("add",self.work/"number.morpkg","--project",author)
        self.cli("publish","--project",author,"--cache",cache,code=1)
        self.assertFalse(cache.exists())
        self.cli("publish","--project",number,"--cache",cache)
        self.cli("publish","--project",author,"--cache",cache)
        self.cli("add","calculation","--cache",cache)
        self.assertIn("number@1.0.0",self.cli("list"))

    def test_update_rollback(self):
        cache=self.work/"cache"
        for n in (1,2):
            self.cli("publish","--project",ROOT/f"examples/package-resolver-demo/number-{n}","--cache",cache)
        self.cli("add","number@1.0.0","--cache",cache)
        before=self.snapshot()
        replace=os.replace
        def fail(src,dst):
            if Path(dst)==self.app/"moraine.lock" and Path(src).parent.name=="project":
                raise OSError("simulated update failure")
            return replace(src,dst)
        with patch.object(os,"replace",side_effect=fail):
            self.assertEqual(moraine_deps.main(["update","number","--cache",str(cache),"--project",str(self.app)]),1)
        self.assertEqual(self.snapshot(),before)
        (self.app/"vendor/number/notes.txt").write_text("keep")
        before=self.snapshot()
        self.cli("update","number","--cache",cache,code=1)
        self.assertEqual(self.snapshot(),before)

    def test_rollback_and_preserve_user_files(self):
        self.cli("add", "pricing")
        before = self.snapshot()
        replace = os.replace
        def fail_lock(src, dst):
            if Path(dst) == self.app/"moraine.lock" and Path(src).parent.name == "project":
                raise OSError("simulated lock write failure")
            return replace(src, dst)
        with patch.object(os, "replace", side_effect=fail_lock):
            self.assertEqual(moraine_deps.main(["remove", "pricing", "--project", str(self.app)]), 1)
        self.assertEqual(self.snapshot(), before)
        (self.app/"vendor/pricing/notes.txt").write_text("local")
        before = self.snapshot()
        self.cli("remove", "pricing", code=1)
        self.assertEqual(self.snapshot(), before)
