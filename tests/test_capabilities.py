import json
import pathlib
import subprocess
import tempfile
import unittest

CLI = pathlib.Path(__file__).resolve().parents[1] / "moraine"


class Capabilities(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)

    def cmd(self, *args, status=0):
        result = subprocess.run([CLI, "project", *args, "--project", self.root], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, status, result.stderr)
        return result

    def manifest(self, caps=None, deps=None):
        config = {"version":1,"name":"sample","entry":"main.mor","package_version":"0.1.0"}
        if caps is not None: config["capabilities"]=caps
        if deps: config["dependencies"]=deps
        (self.root/"moraine.json").write_text(json.dumps(config))

    def report(self):
        return json.loads(self.cmd("capabilities").stdout)

    def test_starter_and_missing_contract(self):
        self.cmd("init", "--template", "starter", "--name", "sample")
        self.assertEqual(self.report()["required"], ["stdout"])
        self.cmd("lock")
        self.assertEqual(self.cmd("run","--locked").stdout, "Moraine SDK ready\n")
        self.manifest([])
        self.assertEqual(self.report()["missing"], ["stdout"])
        for action in ("check","build","run","lock"):
            self.assertIn("missing capabilities: stdout",self.cmd(action,status=1).stderr)
        self.assertIn("stale",self.cmd("check","--locked",status=1).stderr)

    def test_local_dependency_and_alias(self):
        self.manifest([],{"helper":{"path":"vendor/helper","version":"0.1.0"}})
        package=self.root/"vendor/helper"
        package.mkdir(parents=True)
        (package/"moraine.json").write_text(json.dumps({"version":1,"name":"helper","entry":"main.mor","package_version":"0.1.0","capabilities":[]}))
        (package/"main.mor").write_text('import out "std:io"; pub fn log() -> i32 { return out.eprintln("note"); }')
        (self.root/"main.mor").write_text('import h "pkg:helper"; export fn moraine_main(argc: i32) -> i32 { return h.log(); }')
        result=self.report()
        self.assertEqual(result["missing"],["stderr"])
        self.assertTrue(any(e["source"]=="vendor/helper/main.mor" for e in result["evidence"]))
        self.manifest(["stderr"],{"helper":{"path":"vendor/helper","version":"0.1.0"}})
        self.cmd("lock")
        self.assertIn("note",self.cmd("run","--locked").stderr)

    def test_unused_untrusted_ffi_and_legacy(self):
        (self.root/"main.mor").write_text('extern "C" fn getpid() -> i32; fn hidden() -> i32 { unsafe { return getpid(); } } export fn main() -> i32 { return 0; }')
        self.manifest([])
        self.assertEqual(self.report()["missing"],["ffi","unsafe"])
        self.cmd("check",status=1)
        self.manifest()
        self.assertFalse(self.report()["strict"])
        self.cmd("check")

    def test_files_net_and_unknown_names(self):
        (self.root/"main.mor").write_text('import io "std:io"; import n "std:net"; export fn moraine_main(argc: i32) -> i32 { let f: i32=io.create_file_arg(1); let s: i32=n.listen(0); return 0; }')
        self.manifest([])
        self.assertEqual(self.report()["missing"],["args","file.write","net.loopback"])
        self.manifest(["typo"])
        self.cmd("capabilities",status=1)

    def test_worker_explicit_capability(self):
        src=self.root/"main.mor"
        src.write_text('import n "std:net"; export fn moraine_main(argc:i32)->i32{return n.worker_drain();}')
        self.manifest(["net.loopback"])
        self.assertEqual(self.report()["missing"],["task.worker"])
        self.assertIn("task.worker",self.cmd("check",status=1).stderr)
        self.manifest()
        self.assertIn("explicit capabilities",self.cmd("check",status=1).stderr)
        self.manifest(["net.loopback","task.worker"])
        self.cmd("lock")
        self.cmd("run","--locked")
        src.write_text('import n "std:net"; extern "C" fn getpid()->i32; export fn moraine_main(argc:i32)->i32{return n.worker_drain();}')
        self.manifest(["net.loopback","task.worker","ffi"])
        self.assertIn("cannot combine with: ffi",self.cmd("check",status=1).stderr)
