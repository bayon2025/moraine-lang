"""IEEE scalar floating point: exact decimal rounding, native arithmetic, checked casts."""
import json
import pathlib
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/"moraine"

class FloatTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr)
        self.assertNotIn(b"Traceback",r.stderr)
        return r.stdout
    def source(self,text):
        p=self.root/"probe.mor";p.write_text(text);return p
    def test_real_project(self):
        p=self.root/"morfloat";shutil.copytree(ROOT/"examples/morfloat",p)
        self.cmd(CLI,"project","lock","--project",p);self.cmd(CLI,"project","test","--locked","--project",p)
        exe=pathlib.Path(self.cmd(CLI,"project","build","--locked","--project",p).decode().strip())
        for n in (0,235,-400,-1000,980,100000):
            self.assertEqual(self.cmd(exe,n),f"fahrenheit={int(n/10*1.8+32)}\n".encode())
        report=json.loads(self.cmd(CLI,"project","capabilities","--project",p))
        self.assertEqual(report["required"],["args","heap","stderr","stdout"])
    def test_float_native_ieee_and_casts(self):
        p=self.source('''fn plus(x:f32,y:f32)->f32 {return x+y;}
export fn main()->i32 {
    let pos:f64=0.0; let neg:f64=-0.0;
    let inf:f64=1.0/pos; let ninf:f64=1.0/neg;
    let nan:f64=pos/pos;
    if inf<=1000.0 {return 1;} if ninf>=-1000.0 {return 2;}
    if pos!=neg {return 3;} if nan==nan {return 4;}
    if nan<1.0 {return 5;} if nan>=1.0 {return 6;}
    if !(nan!=0.0) {return 7;}
    if !(1.25f32*2.0f32==2.5f32) {return 8;}
    if !(plus(1.0f32,0.000000059604644775390625f32)==1.0f32) {return 9;}
    if 1.0000000596046447753906250001f32!=1.00000011920928955078125f32 {return 10;}
    if 1.000000059604644775390625f32!=1.0f32 {return 11;}
    if 1.0e-1000!=0.0 {return 12;}
    if 1.0e-45f32==0.0f32 {return 13;}
    if to_i32(-3.9)!=-3 {return 14;}
    if to_i32(-2147483648.0)!=-2147483648 {return 15;}
    if to_u32(4294967295.0)!=4294967295u32 {return 16;}
    if to_f64(9007199254740993u64)!=9007199254740992.0 {return 17;}
    if to_f32(16777217u32)!=16777216.0f32 {return 18;}
    if to_f32(1.0e100)!=1.0f32/0.0f32 {return 19;}
    var x:f64=1.5; x=-x;
    if x!=-1.5 {return 20;}
    if 3.5-1.5!=2.0 {return 21;}
    if 3.0/2.0!=1.5 {return 22;}
    return 0;
}
''')
        ir=self.cmd(CLI,"ir",p,"--debug","--profile","core")
        for op in (b"fadd",b"fsub",b"fmul",b"fdiv",b"fneg",b"fcmp une",b"fptosi",b"fptoui",b"uitofp",b"fptrunc",b"DW_ATE_float"):
            self.assertIn(op,ir)
        self.assertNotIn(b"fast ",ir)
        exe=self.root/"native"
        self.cmd(CLI,"build",p,"--debug","-o",exe);self.cmd(exe)
        self.cmd(CLI,"fmt",p)
        self.cmd(CLI,"fmt","--check",p)
        self.cmd(CLI,"build",p,"-o",exe);self.cmd(exe)
        for value,cast in (("0.0/0.0","to_i32"),("1.0/0.0","to_i32"),("-1.0/0.0","to_u32"),("2147483648.0","to_i32"),("-2147483649.0","to_i32"),("4294967296.0","to_u32"),("-0.1","to_u32")):
            p=self.source(f"export fn main()->i32 {{ let x={cast}({value}); return 0; }}".replace("let x=","let x: "+("u32" if cast=="to_u32" else "i32")+"="))
            self.cmd(CLI,"build",p,"-o",exe)
            r=subprocess.run([exe],capture_output=True,timeout=5)
            self.assertLess(r.returncode,0,(value,r.returncode))
    def test_cross_module_and_float_limits(self):
        (self.root/"calc.mor").write_text('pub fn ratio(x:f64,y:f64)->f64 {return x/y;}')
        p=self.source('import calc "calc.mor"; export fn main()->i32 { if calc.ratio(9.0,2.0)!=4.5 {return 1;} if 4.9406564584124654e-324==0.0 {return 2;} if 2.0e-324!=0.0 {return 3;} if 1.7976931348623157e308==1.0/0.0 {return 4;} if 1.0/-1.0e-1000>=0.0 {return 5;} return 0;}')
        exe=self.root/"module"
        self.cmd(CLI,"check",p,"--profile","core")
        self.cmd(CLI,"build",p,"-o",exe)
        self.cmd(exe)
    def test_decimal_reference_and_negative(self):
        # Compare exact generated LLVM literals against Python binary64/binary32 oracle
        # on decimal inputs well away from double-rounding midpoints.
        rng=random.Random(60); cases=[]
        for typ in ("f32","f64"):
            for _ in range(100):
                raw=f"{rng.randrange(1000000)}.{rng.randrange(1000000):06d}e{rng.randrange(-30,30):+d}"
                value=float(raw)
                if typ=="f32": value=struct.unpack(">f",struct.pack(">f",value))[0]
                bits=struct.pack(">d",value).hex().upper()
                cases.append((typ,raw+typ,bits))
        # One function, no repeated compilation of each value.
        p=self.source("export fn main()->i32 { "+" ".join(f"let x{i}:{ty}={raw};" for i,(ty,raw,_) in enumerate(cases))+" return 0;}")
        ir=self.cmd(CLI,"ir",p)
        for ty,raw,bits in cases:self.assertIn(("0x"+bits).encode(),ir)
        for text in ("let x:f32=1.0;", "let x:f64=1;", "let x:f64=1.0%2.0;", "let x:f64=1.0f32+2.0;", "let x:f64=1.0e1001;", "let x:f32=1.0e39f32;", "let x:f64=1.0e309;", "let x:i32=to_i32(1);", "let x:f32=to_f32(true);", "let x:[f32;2]=[1.0f32,2.0f32];"):
            self.cmd(CLI,"check",self.source("export fn main()->i32 { "+text+" return 0;}"),code=1)
        self.cmd(CLI,"check",self.source("export fn wrong(x:f32)->i32 {return 0;}"),code=1)
        self.cmd(CLI,"check",self.source("extern \"C\" fn wrong()->f64; export fn main()->i32 {return 0;}"),code=1)
        p=self.source("export fn main()->i32 { let x:f64=1.0; return 0; }")
        for profile in ("kernel","user"):self.cmd(CLI,"check",p,"--profile",profile,code=1)
