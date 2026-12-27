"""Concrete numeric domains, bounded nested by-value records and float outcomes."""
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/"moraine"
class CompositionTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr);self.assertNotIn(b"Traceback",r.stderr);return r.stdout
    def src(self,text):
        p=self.root/"test.mor";p.write_text(text);return p
    def test_project_and_native_layout(self):
        p=self.root/"project";shutil.copytree(ROOT/"examples/morcompose",p)
        self.cmd(CLI,"project","lock","--project",p);self.cmd(CLI,"project","test","--locked","--project",p)
        exe=pathlib.Path(self.cmd(CLI,"project","build","--locked","--project",p).decode().strip())
        self.assertEqual(self.cmd(exe,"normal"),b"scaled tenths=37 count=2\n")
        self.assertEqual(self.cmd(exe,"zero",code=3),b"division by zero\n")
        report=json.loads(self.cmd(CLI,"project","capabilities","--project",p))
        self.assertEqual(report["required"],["args","stderr","stdout"])
        p=self.src('''struct Metric {x:f32,y:f64}
struct Batch {metric:Metric, result:outcome<f32,f64>}
fn copy(value:Batch)->Batch {return value;}
fn good(n:f32)->outcome<f32,f64> {return ok::<f32,f64>(n);}
fn bad(n:f64)->outcome<f32,f64> {return err::<f32,f64>(n);}
fn twice<T: float>(n:T)->T {return n+n;}
fn relay<T: number>(n:T)->T {return n+n;}
export fn main()->i32 {
    let a:Batch=copy(Batch(Metric(1.5f32,2.5),good(3.0f32)));
    if a.metric.x!=1.5f32 {return 1;}
    if a.metric.y!=2.5 {return 2;}
    match a.result {ok(n) {if twice::<f32>(n)!=6.0f32 {return 3;}} err(e) {return 4;}}
    match bad(-0.0) {ok(n) {return 5;} err(e) {if 1.0/e>=0.0 {return 6;}}}
    match bad(0.0/0.0) {ok(n) {return 7;} err(e) {if e==e {return 8;}}}
    if relay::<u8>(255u8)!=254u8 {return 9;}
    if relay::<f64>(1.25)!=2.5 {return 10;}
    return 0;
}''')
        ir=self.cmd(CLI,"ir",p,"--profile","core")
        self.assertEqual(ir,self.cmd(CLI,"ir",p,"--profile","core"))
        self.assertIn(b"%struct.Batch = type { %struct.Metric, { i1, float, double } }",ir)
        self.assertIn(b"double zeroinitializer",ir)
        self.assertIn(b"float zeroinitializer",ir)
        for name in (b"twice$g$f32",b"twice$g$f64",b"relay$g$u8",b"relay$g$f64"):self.assertIn(name,ir)
        exe=self.root/"copy";self.cmd(CLI,"build",p,"-o",exe);self.cmd(exe)
        self.cmd(CLI,"fmt",p);self.cmd(CLI,"fmt","--check",p);self.cmd(CLI,"build",p,"-o",exe);self.cmd(exe)
    def test_rejections_and_legacy(self):
        snippets=[
            "struct A {a:A}", "struct A {b:B} struct B {a:A}",
            "struct A {p:ptr}", "struct A {p:alloc_u8}", "struct A {p:borrow [u8]}",
            "struct A {p:outcome<f32,ptr>}", "enum X {Float(f32)}",
            "struct A {x:f32} export fn a(x:A)->i32 {return 0;}",
            "fn f<T: bogus>(n:T)->T {return n;}",
            "fn f<T: float>(n:T)->T {return n%n;}",
            "fn f<T: number>(n:T)->T {return n%n;}",
            "fn f<T: float>(n:T)->T {return n;} export fn main()->i32 {return f::<i32>(0);}",
            "fn f<T>(n:T)->T {return n;} export fn main()->i32 {let n:f32=f::<f32>(0.0f32);return 0;}",
            "export fn main()->i32 {let x:outcome<f32,u8>=ok::<f32,u8>(1.0);return 0;}",
            "export fn main()->i32 {let x:outcome<f64,u8> = ok::<f64,u8>(1.0); match x {ok(n) {return n;} err(e) {return 1;}}}",
        ]
        for s in snippets:self.cmd(CLI,"check",self.src(s),code=1)
        # Layout depth and storage expansion must fail before LLVM or Python recursion.
        deep="struct V0 {x:i32} "+" ".join(f"struct V{i} {{x:V{i-1}}}" for i in range(1,20))
        self.cmd(CLI,"check",self.src(deep),code=1)
        wide="struct V0 {x:i32} "+" ".join(f"struct V{i} {{a:V{i-1},b:V{i-1}}}" for i in range(1,10))
        self.cmd(CLI,"check",self.src(wide),code=1)
        self.cmd(CLI,"check",self.src("struct A {x:f32} export fn main()->i32 {return 0;}"),"--profile","kernel",code=1)
        old=self.src("fn rem<T>(x:T,y:T)->T {return x%y;} export fn main()->i32 {return rem::<i32>(8,3);}")
        ir=self.cmd(CLI,"ir",old,"--profile","kernel")
        self.assertNotIn(b"rem$g$f",ir)
    def test_capability_audit_generic_domain(self):
        p=self.root/"project";p.mkdir()
        (p/"main.mor").write_text('import io "std:io"; fn probe<T:float>(x:T)->T {let n:i32=io.eprintln("audit");return x;} export fn moraine_main(argc:i32)->i32 {return 0;}')
        (p/"moraine.json").write_text(json.dumps({"version":1,"name":"probe","package_version":"0.1.0","entry":"main.mor","capabilities":[]}))
        report=json.loads(self.cmd(CLI,"project","capabilities","--project",p))
        self.assertEqual(report["missing"],["stderr"])
        self.cmd(CLI,"project","check","--project",p,code=1)
