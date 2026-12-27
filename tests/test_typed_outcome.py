import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/"moraine"

class TypedOutcomeTests(unittest.TestCase):
    def cmd(self,*args,code=0):
        p=subprocess.run([str(x) for x in args],capture_output=True,timeout=20)
        self.assertEqual(p.returncode,code,p.stderr.decode(errors="replace"))
        return p.stdout,p.stderr

    def test_native_generic_cross_module_and_legacy_layout(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td); f=p/"main.mor"
            (p/"helper.mor").write_text('pub fn choose<T>(value:T,flag:bool)->outcome<T,u8> { if flag { return ok::<T,u8>(value); } return err::<T,u8>(7u8); }')
            f.write_text('''import m "helper.mor";
fn legacy()->outcome { return ok(5); }
fn flip(x:outcome<u64,u8>)->outcome<bool,i64> {
    match x {
        ok(v) { return ok::<bool,i64>(v==18446744073709551615u64); }
        err(e) { return err::<bool,i64>(-5i64); }
    }
}
export fn main()->i32 {
    match legacy() { ok(n) { if n!=5 { return 1; } } err(e) { return 2; } }
    match flip(m.choose::<u64>(18446744073709551615u64,true)) {
        ok(v) { if !v { return 3; } } err(e) { return 4; }
    }
    match m.choose::<u8>(5u8,false) { ok(v) { return 5; } err(e) { if e!=7u8 { return 6; } return 0; } }
}
''')
            self.cmd(CLI,"build",f,"-o",p/"app");self.cmd(p/"app")
            ir=self.cmd(CLI,"ir",f,"--profile","core")[0]
            self.assertIn(b"{ i1, i32 }",ir)
            self.assertIn(b"{ i1, i64, i8 }",ir)
            self.assertIn(b"{ i1, i1, i64 }",ir)

    def test_negative_constructors_matches_and_abi(self):
        with tempfile.TemporaryDirectory() as td:
            f=pathlib.Path(td)/"bad.mor"
            cases=[
                ('fn f()->outcome<u64,u8>{ return ok::<u64,u8>(1); }',b"expected u64"),
                ('fn f()->outcome<u64,u8>{ return err::<u64,u8>(false); }',b"expected u8"),
                ('fn f()->outcome<u64,u8>{ return ok(1); }',b"expected outcome<u64,u8>"),
                ('fn f()->outcome<ptr,u8>{ return err::<u64,u8>(1u8); }',b"scalar"),
                ('export fn f()->outcome<u64,u8>{ return ok::<u64,u8>(1u64); }',b"C ABI"),
                ('fn f()->i32 { match ok::<u64,u8>(1u64) { ok(n) { return 0; } } }',b"expected"),
                ('fn f()->i32 { match ok::<u64,u8>(1u64) { ok(n) { return n; } err(e) { return 0; } } }',b"expected i32"),
            ]
            for source,msg in cases:
                f.write_text(source)
                self.assertIn(msg,self.cmd(CLI,"check",f,code=1)[1])

    def test_native_config_and_audit_both_branches(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td); project=p/"demo";shutil.copytree(ROOT/"examples/morresult",project)
            self.cmd(CLI,"project","lock","--project",project)
            self.assertIn(b"5/5",self.cmd(CLI,"project","test","--locked","--project",project)[0])
            (project/"main.mor").write_text('import io "std:io"; fn value()->outcome<u64,u8>{return ok::<u64,u8>(1u64);} export fn moraine_main(argc:i32)->i32 { match value(){ ok(n){return 0;} err(e){return io.eprintln("unused");} } }')
            manifest=project/"moraine.json";config=json.loads(manifest.read_text());config["capabilities"]=[];config.pop("tests");manifest.write_text(json.dumps(config))
            result=json.loads(self.cmd(CLI,"project","capabilities","--project",project)[0])
            self.assertEqual(result["missing"],["stderr"])
            self.cmd(CLI,"project","build","--project",project,code=1)
