"""Doctor CLI probes actual tools but never executes a project PATH shim."""
import json
import os
import platform
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-B", str(ROOT / "moraine.py"), "doctor"]
STATUSES = {"usable","present_unverified","missing","incompatible","error"}


class DoctorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work=Path(self.tmp.name).resolve()

    def cli(self,*args,extra=None):
        env=os.environ.copy()
        env.pop("MORAINE_LLVM_LIBRARY",None)
        env.pop("CC",None)
        env.update(extra or {})
        result=subprocess.run([*CLI,*args],cwd=self.work,env=env,
                              capture_output=True,text=True,timeout=60)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertNotIn("Traceback",result.stderr)
        return result.stdout

    def test_actual_cli_schema_and_profiles(self):
        report=json.loads(self.cli("--json"))
        self.assertEqual(report["schema_version"],1)
        self.assertEqual(report["host"]["system"],platform.system())
        self.assertEqual(report["host"]["architecture"],platform.machine())
        self.assertEqual(report["host"]["python"],platform.python_version())
        self.assertIn(report["host"]["pointer_bits"],(32,64))
        self.assertEqual(set(report["profiles"]),{"core","hosted","kernel","user"})
        for name,tool in report["tools"].items():
            self.assertIn(tool["status"],STATUSES,name)
            self.assertIn("path",tool)
            self.assertIn("version",tool)
        for name,item in report["profiles"].items():
            self.assertIn(item["status"],STATUSES,name)
        caps=report["capabilities"]
        self.assertEqual(caps["frontend"]["status"],"usable")
        self.assertEqual(caps["lsp"]["status"],"usable")
        self.assertEqual(caps["lsp"]["editor_installation"],"not_checked")
        self.assertTrue(caps["lsp"]["vscode_grammar_assets"])
        self.assertFalse(caps["llvm_c_api"]["configured"])
        self.assertEqual(report["selected_backend"],"Clang")
        self.assertIn("not tested",caps["qemu"]["detail"])
        if platform.system() != "Linux":
            self.assertEqual(report["profiles"]["kernel"]["status"],"incompatible")
            self.assertEqual(report["profiles"]["user"]["status"],"incompatible")
        self.assertEqual(list(self.work.iterdir()),[])
        human=self.cli()
        self.assertIn("Moraine doctor:",human)
        self.assertIn("profile/core:",human)
        self.assertIn("No installs",human)

    def test_untrusted_path_and_explicit_library_never_execute(self):
        fake=self.work/"bin"
        fake.mkdir()
        marker=self.work/"executed"
        for name in ("clang","cc","as","ld","qemu-system-i386","gdb"):
            script=fake/name
            script.write_text(f"#!/bin/sh\n: > '{marker}'\nexit 0\n")
            script.chmod(0o700)
        lib=self.work/"libLLVM-fake.so"
        lib.write_text("not a dynamic library")
        report=json.loads(self.cli("--json",extra={"PATH":str(fake),"MORAINE_LLVM_LIBRARY":str(lib)}))
        for name in ("clang","cc","as","ld","qemu-system-i386","gdb"):
            self.assertEqual(report["tools"][name]["status"],"present_unverified")
        self.assertEqual(report["tools"]["objcopy"]["status"],"missing")
        self.assertEqual(report["capabilities"]["llvm_c_api"]["status"],"present_unverified")
        self.assertEqual(report["capabilities"]["llvm_c_api"]["targets"],{})
        self.assertIn("outside trusted system directories",report["capabilities"]["llvm_c_api"]["detail"])
        self.assertIn("not a compiler failure",report["capabilities"]["llvm_c_api"]["detail"])
        self.assertFalse(marker.exists())
        self.assertEqual(report["capabilities"]["lsp"]["status"],"usable")

    def test_web_missing_tools(self):
        result=subprocess.run([*CLI,"--web","--json"],env={**os.environ,"PATH":str(self.work)},
                              capture_output=True,timeout=60)
        self.assertEqual(result.returncode,1,result.stderr)
        web=json.loads(result.stdout)["web"]
        self.assertTrue({"nginx","mysqld","mysql_config","openssl"}<=set(web["missing"]))

    def test_invalid_library_path_is_explained(self):
        report=json.loads(self.cli("--json",extra={"MORAINE_LLVM_LIBRARY":"relative.so"}))
        llvm=report["capabilities"]["llvm_c_api"]
        self.assertTrue(llvm["configured"])
        self.assertEqual(llvm["status"],"error")
        self.assertIn("absolute",llvm["detail"])
        self.assertNotEqual(report["profiles"]["hosted"]["status"],"usable")
        self.assertEqual(list(self.work.iterdir()),[])


if __name__=="__main__":
    unittest.main()
