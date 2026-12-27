import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/"moraine"

class GenericTests(unittest.TestCase):
    def run_cmd(self,*args,code=0):
        p=subprocess.run([str(x) for x in args],capture_output=True,timeout=20)
        self.assertEqual(p.returncode,code,p.stderr.decode(errors="replace"))
        return p.stdout,p.stderr

    def test_native_module_and_deterministic_specialization(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/"main.mor"
            (p/"math.mor").write_text('pub fn add<T>(a: T,b: T)->T { return a+b; }')
            f.write_text('import m "math.mor"; export fn main()->i32 { if m.add::<u8>(255u8,1u8)!=0u8 { return 1; } if m.add::<i64>(-5i64,2i64)!=-3i64 { return 2; } return 0; }')
            first=self.run_cmd(CLI,"ir",f,"--profile","core")[0]
            self.assertEqual(first,self.run_cmd(CLI,"ir",f,"--profile","core")[0])
            self.assertIn(b"add$g$u8",first)
            self.assertIn(b"add$g$i64",first)
            self.run_cmd(CLI,"build",f,"-o",p/"app")
            self.run_cmd(p/"app")

    def test_invalid_generic_cases_and_comparison(self):
        with tempfile.TemporaryDirectory() as td:
            f=pathlib.Path(td)/"main.mor"
            template='fn f<T>(x:T)->T { return x; } export fn main()->i32 { %s return 0; }'
            for body, message in (
                ('let n:u32=f::<u32>(2);',b"expected u32"),
                ('let n:i32=f(2);',b"explicit"),
                ('let n:i32=f::<ptr>(2);',b"fixed-width integer"),
                ('let n:i32=f::<i32,u8>(2);',b"expected"),
            ):
                f.write_text(template%body)
                self.assertIn(message,self.run_cmd(CLI,"check",f,code=1)[1])
            for source in ('export fn f<T>(x:T)->T{return x;}',
                           'fn f<T>(x:T)->T{return x;} fn f(x:i32)->i32{return x;}',
                           'fn f<T>(x:T)->T{return 1;}'):
                f.write_text(source)
                self.run_cmd(CLI,"check",f,code=1)
            f.write_text('export fn main()->i32 { if 2<3 { return 0; } return 1; }')
            self.run_cmd(CLI,"check",f)

    def test_project_dependency_capability_and_fixture(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);project=p/"demo";shutil.copytree(ROOT/"examples/morgeneric",project)
            self.run_cmd(CLI,"project","lock","--project",project)
            self.assertIn(b"PASS reuse-types",self.run_cmd(CLI,"project","test","--locked","--project",project)[0])
            vendor=project/"vendor/dep";vendor.mkdir(parents=True)
            (vendor/"moraine.json").write_text(json.dumps({"version":1,"name":"dep","package_version":"0.1.0","entry":"math.mor"}))
            (vendor/"math.mor").write_text('import io "std:io"; pub fn id<T>(x:T)->T { let n:i32=io.eprintln("audit"); return x; }')
            (project/"main.mor").write_text('import d "pkg:dep"; export fn moraine_main(argc:i32)->i32 { return d.id::<i32>(0); }')
            manifest=project/"moraine.json"
            config=json.loads(manifest.read_text());config["dependencies"]={"dep":{"path":"vendor/dep","version":"0.1.0"}};config["capabilities"]=[];config.pop("tests")
            manifest.write_text(json.dumps(config))
            report=json.loads(self.run_cmd(CLI,"project","capabilities","--project",project)[0])
            self.assertEqual(report["missing"],["stderr"])
            self.assertTrue(any(e["source"]=="vendor/dep/math.mor" for e in report["evidence"]))
            self.run_cmd(CLI,"project","build","--project",project,code=1)
            config["capabilities"]=["stderr"];manifest.write_text(json.dumps(config))
            self.run_cmd(CLI,"project","lock","--project",project)
            self.assertIn(b"audit",self.run_cmd(CLI,"project","run","--locked","--project",project)[1])
