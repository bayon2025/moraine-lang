"""Bounded explicit independent numeric type parameters in native code."""
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]; CLI=ROOT/"moraine"
class MultiGenericTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr);self.assertNotIn(b"Traceback",r.stderr);return r.stdout,r.stderr
    def src(self,s):
        p=self.root/"main.mor";p.write_text(s);return p
    def test_native_independent_domains_and_return_types(self):
        p=self.root/"project";shutil.copytree(ROOT/"examples/mormulti",p)
        self.cmd(CLI,"project","lock","--project",p);self.cmd(CLI,"project","test","--locked","--project",p)
        exe=pathlib.Path(self.cmd(CLI,"project","build","--locked","--project",p)[0].decode().strip())
        self.assertEqual(self.cmd(exe,"normal")[0],b"measurement tenths=32\n")
        self.assertEqual(self.cmd(exe,"error",code=3)[0],b"error code=42\n")
        (self.root/"math.mor").write_text('''pub fn choose<A: float,B: integer>(flag:bool,x:A,y:B)->outcome<A,B> {if flag {return ok::<A,B>(x);} return err::<A,B>(y);}
pub fn relay<B: integer,A: float>(flag:bool,x:A,y:B)->outcome<A,B> { return choose::<A,B>(flag,x,y); }
''')
        p=self.src('''import math "math.mor";
fn recurse<X: integer,Y: integer>(a:X,b:Y,steps:u32)->outcome<X,Y> {
    if steps==0u32 {return ok::<X,Y>(a);}
    return recurse::<X,Y>(a,b,steps-1u32);
}
export fn main()->i32 {
    match math.relay::<u16,f32>(true,1.25f32,65535u16) {ok(n) {if n!=1.25f32 {return 1;}} err(e) {return 2;}}
    match math.relay::<i64,f64>(false,-0.0,-9223372036854775808i64) {ok(n) {return 3;} err(e) {if e!=-9223372036854775808i64 {return 4;}}}
    match recurse::<u8,i32>(255u8,0,3u32) {ok(n) {if n!=255u8 {return 5;}} err(e) {return 6;}}
    return 0;
}''')
        ir=self.cmd(CLI,"ir",p,"--profile","core")[0]
        self.assertEqual(ir,self.cmd(CLI,"ir",p,"--profile","core")[0])
        self.assertIn(b"choose$g$f32$u16",ir);self.assertIn(b"relay$g$i64$f64",ir);self.assertIn(b"recurse$g$u8$i32",ir)
        exe=self.root/"app";self.cmd(CLI,"build",p,"-o",exe);self.cmd(exe)
        self.cmd(CLI,"fmt",p);self.cmd(CLI,"fmt","--check",p);self.cmd(CLI,"build",p,"-o",exe);self.cmd(exe)
    def test_precise_diagnostics_and_scope(self):
        (self.root/"math.mor").write_text('pub fn f<A:float,B:integer>(x:A,y:B)->A {return x;} fn hidden<A:float,B:integer>(x:A,y:B)->A{return x;}')
        for call,expected in (
            ('math.f::<u32,u8>(1u32,1u8)',b'argument 1: u32 is not in float'),
            ('math.f::<f32,f64>(1.0f32,1.0)',b'argument 2: f64 is not in integer'),
            ('math.f::<f32>(1.0f32,1u8)',b'expected 2, found 1'),
            ('math.f(1.0f32,1u8)',b'requires explicit'),
            ('math.hidden::<f32,u8>(1.0f32,1u8)',b'private or missing'),
            ('math.nope::<f32,u8>(1.0f32,1u8)',b'private or missing'),
        ):
            p=self.src('import math "math.mor"; export fn main()->i32 {let x:f32='+call+';return 0;}')
            self.assertIn(expected,self.cmd(CLI,"check",p,code=1)[1])
        for source,expected in (
            ('fn f<T,T>(a:T,b:T)->T{return a;}',b'duplicate generic type parameter'),
            ('fn f<A,B,C>(a:A,b:B,c:C)->A{return a;}',b'at most two'),
            ('fn f<A,B>(a:A)->A{return a;}',b'every type parameter'),
            ('fn f<A: bad,B>(a:A,b:B)->A{return a;}',b'generic type domain'),
            ('fn f<A:float,B:integer>(a:A,b:B)->A{return a+b;}',b'expected'),
            ('fn f<A:float,B:integer>(a:A,b:B)->A{return f::<B,A>(b,a);}',b'generic domain mismatch'),
            ('fn f<A:float,B:integer>(a:A,b:B)->A{return a;} export fn main()->i32 {let x:f32=f::<f32,ptr>(1.0f32,1);return 0;}',b'fixed-width integer'),
            ('fn f(x:i32)->i32{return x;} export fn main()->i32{return f::<i32>(1);}',b'not generic'),
        ):
            self.assertIn(expected,self.cmd(CLI,"check",self.src(source),code=1)[1])
    def test_bounded_instances_graph_and_work(self):
        def funcs(prefix,count):
            return ' '.join(f'pub fn {prefix}{i}<A:number,B:number>(a:A,b:B)->outcome<A,B> {{return ok::<A,B>(a);}}' for i in range(count))
        self.assertIn(b'512 instances',self.cmd(CLI,"check",self.src(funcs("f",6)),code=1)[1])
        (self.root/"a.mor").write_text(funcs("a",3));(self.root/"b.mor").write_text(funcs("b",3))
        p=self.src('import a "a.mor"; import b "b.mor"; export fn main()->i32 {return 0;}')
        self.assertIn(b'512 instances',self.cmd(CLI,"check",p,code=1)[1])
        # Weighted expansion checked before cloning a huge body.
        body=''.join(f'let x{i}:i32=0;' for i in range(400))
        p=self.src('fn many<A:number,B:number>(a:A,b:B)->outcome<A,B>{'+body+'return ok::<A,B>(a);}')
        self.assertIn(b'expansion work limit',self.cmd(CLI,"check",p,code=1)[1])
    def test_legacy_and_capability(self):
        p=self.src('fn rem<T>(x:T,y:T)->T{return x%y;} export fn main()->i32{return rem::<i32>(8,3);}')
        ir=self.cmd(CLI,"ir",p,"--profile","kernel")[0]
        self.assertNotIn(b"rem$g$f",ir)
        project=self.root/"project";project.mkdir()
        (project/"main.mor").write_text('import io "std:io"; fn probe<A:float,B:integer>(a:A,b:B)->outcome<A,B> {let n:i32=io.eprintln("audit");return ok::<A,B>(a);} export fn moraine_main(argc:i32)->i32{return 0;}')
        (project/"moraine.json").write_text(json.dumps({"version":1,"name":"probe","package_version":"0.1.0","entry":"main.mor","capabilities":[]}))
        report=json.loads(self.cmd(CLI,"project","capabilities","--project",project)[0])
        self.assertEqual(report["missing"],["stderr"])
        self.cmd(CLI,"project","check","--project",project,code=1)
