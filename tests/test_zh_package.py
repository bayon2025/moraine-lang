"""Pinned ordinary package archives from an explicit Chinese project, no implicit mutation."""
import hashlib
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/"moraine"
class ChinesePackageTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
        fixture=ROOT/"examples/zh-package-demo"
        self.app=self.root/"app";self.lib=self.root/"petmath"
        shutil.copytree(fixture/"app",self.app);shutil.copytree(fixture/"petmath",self.lib)
        self.zh=self.app/"main.zh";self.entry=self.app/"main.mor";self.archive=self.root/"petmath.morpkg"
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr);self.assertNotIn(b"Traceback",r.stderr);return r.stdout,r.stderr
    def zhcmd(self,action,code=0):
        return self.cmd(CLI,"zh",action,"--project",self.app,"--locked",self.zh,code=code)
    def setup_project(self,managed=False):
        self.cmd(CLI,"package","pack","--project",self.lib,"-o",self.archive)
        self.entry.write_bytes(self.cmd(CLI,"zh","lower","--project",self.app,self.zh)[0])
        if managed:
            cache=self.root/"cache"
            self.cmd(CLI,"package","cache-add","--cache",cache,self.archive)
            self.cmd(CLI,"package","resolve","--project",self.app,"--cache",cache)
        else:self.cmd(CLI,"package","install","--project",self.app,"--alias","petmath",self.archive)
        self.cmd(CLI,"project","lock","--project",self.app)
    def snapshot(self):
        return {str(p.relative_to(self.app)):hashlib.sha256(p.read_bytes()).hexdigest() for p in self.app.rglob("*") if p.is_file()}
    def test_real_archive_and_readonly_run(self):
        self.setup_project()
        before=self.snapshot()
        expected="你好😀é👩‍💻\n25\n".encode()
        self.assertEqual(self.zhcmd("run")[0],expected)
        self.assertEqual(self.zhcmd("transpile")[0],self.entry.read_bytes())
        self.assertEqual(self.zhcmd("check")[0],b"")
        self.assertEqual(json.loads(self.zhcmd("map")[0])["version"],1)
        self.assertEqual(self.snapshot(),before)
        self.assertFalse((self.app/".moraine").exists())
        # Same locked dependency/source through ordinary native CLI.
        self.assertEqual(self.cmd(CLI,"project","run","--locked","--project",self.app)[0],expected)
    def test_stale_missing_tamper_and_draft_recovery(self):
        self.setup_project()
        lock=self.app/"moraine.lock";lockbytes=lock.read_bytes();entry=self.entry.read_bytes();zh=self.zh.read_text()
        self.cmd(CLI,"zh","run","--project",self.app,self.zh,code=1)
        self.zh.write_text(zh.replace("能量: 整数 = 10","能量: 整数 = 20"))
        self.zhcmd("diagnose")
        self.assertIn("已锁入口不一致".encode(),self.zhcmd("run",code=1)[1])
        self.assertEqual(lock.read_bytes(),lockbytes);self.assertEqual(self.entry.read_bytes(),entry)
        # Type errors from edited Chinese draft map to correct token and never build.
        self.zh.write_text(zh.replace("score(能量)","score(真)"))
        err=self.zhcmd("diagnose",code=1)[1].decode()
        self.assertIn(":6:17: error: expected i32, found bool",err)
        self.zh.write_text(zh)
        lock.unlink();self.assertIn(b"missing or invalid moraine.lock",self.zhcmd("run",code=1)[1])
        self.assertFalse(lock.exists());lock.write_bytes(lockbytes)
        module=self.app/"vendor/petmath/math.mor";data=module.read_bytes()
        module.write_bytes(data+b"\n// tamper\n")
        self.assertIn(b"installed package checksum mismatch",self.zhcmd("run",code=1)[1])
        self.assertEqual(lock.read_bytes(),lockbytes);module.write_bytes(data)
        saved=module.with_suffix(".save");module.rename(saved)
        self.zhcmd("run",code=1);saved.rename(module)
        self.assertEqual(self.zhcmd("run")[0],"你好😀é👩‍💻\n25\n".encode())
    def test_capability_and_import_boundary(self):
        # Real package requiring an unauthorized file capability: normal project lock refuses.
        (self.lib/"math.mor").write_text('import io "std:io"; pub fn score(n:i32)->i32 {return io.open_file_arg(n);}')
        self.cmd(CLI,"package","pack","--project",self.lib,"-o",self.archive)
        self.entry.write_bytes(self.cmd(CLI,"zh","lower","--project",self.app,self.zh)[0])
        self.cmd(CLI,"package","install","--project",self.app,"--alias","petmath",self.archive)
        self.assertIn(b"missing capabilities",self.cmd(CLI,"project","lock","--project",self.app,code=1)[1])
        self.assertFalse((self.app/"moraine.lock").exists())
        original=self.zh.read_text()
        for text in (original.replace('pkg:petmath','../petmath/math.mor'),original.replace('pkg:petmath','https://example.test/a'),original.replace('pkg:petmath','pkg:missing'),original.replace('数学.score','io.write_i32'),original.replace('数学.score','数学.隐藏')):
            self.zh.write_text(text);self.cmd(CLI,"zh","lower","--project",self.app,self.zh,code=1)
        self.zh.write_text(original)
        self.cmd(CLI,"zh","check",self.zh,code=1)
        config=json.loads((self.app/"moraine.json").read_text());config["capabilities"].append("file.read")
        (self.app/"moraine.json").write_text(json.dumps(config))
        self.assertIn("只允许".encode(),self.cmd(CLI,"zh","lower","--project",self.app,self.zh,code=1)[1])
    def test_locked_draft_cannot_add_package_effect(self):
        # A locked project may declare dormant dependencies. Turning on an imported
        # effect in an unsaved draft must still fail actual capability enforcement.
        (self.lib/"math.mor").write_text('import io "std:io"; pub fn score(n:i32)->i32 {return io.open_file_arg(n);}')
        original=self.zh.read_text()
        self.zh.write_text('函数 主() 返回 整数\n    输出 1\n    返回 0\n')
        self.setup_project()
        before=self.snapshot()
        self.zh.write_text(original)
        self.assertIn(b"missing capabilities",self.zhcmd("diagnose",code=1)[1])
        after=self.snapshot()
        self.assertEqual({k:v for k,v in before.items() if k!="main.zh"},{k:v for k,v in after.items() if k!="main.zh"})
        self.assertFalse((self.app/".moraine").exists())

    def test_cache_resolved_archive_and_version_policy(self):
        self.setup_project(managed=True)
        self.assertEqual(self.zhcmd("run")[0],"你好😀é👩‍💻\n25\n".encode())
        manifest=self.app/"moraine.json";config=json.loads(manifest.read_text())
        config["dependencies"]["petmath"]["version"]="^1.0.0"
        manifest.write_text(json.dumps(config))
        self.assertIn("精确版本".encode(),self.zhcmd("check",code=1)[1])
