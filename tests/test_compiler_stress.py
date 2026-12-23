"""Deterministic native differential tests, plus bounded invalid-source stress."""
import os
import random
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, str(ROOT / "moraine.py")]
CC = os.environ.get("CC", "clang" if sys.platform == "darwin" else "cc")
SEED = 0x4D4F5241


def wrap(value, bits, signed):
    value %= 1 << bits
    if signed and value >= 1 << (bits - 1):
        value -= 1 << bits
    return value


def quotient(a, b):
    return (-1 if (a < 0) != (b < 0) else 1) * (abs(a) // abs(b))


def no_core():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


@unittest.skipUnless(shutil.which(CC), "native compiler required")
class CompilerStressTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name)

    def run_cmd(self, args, *, success=True, timeout=30):
        result = subprocess.run(
            args, cwd=self.work, capture_output=True, text=True,
            timeout=timeout, preexec_fn=no_core
        )
        if success:
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        return result

    def source(self, text):
        src = self.work / "stress.mor"
        src.write_text(text)
        return src

    def native(self, source, driver):
        src = self.source(source)
        obj = self.work / "stress.o"
        binary = self.work / "stress"
        c = self.work / "driver.c"
        c.write_text(driver)
        self.run_cmd([*CLI, "obj", src, "-o", obj])
        self.run_cmd([CC, c, obj, "-o", binary])
        return binary

    def test_seeded_integer_native_differential(self):
        rng = random.Random(SEED)
        sources, prototypes, statements, expected = [], [], [], []
        operators = {
            "add": ("+", lambda a, b: a+b),
            "sub": ("-", lambda a, b: a-b),
            "mul": ("*", lambda a, b: a*b),
            "div": ("/", quotient),
            "rem": ("%", lambda a, b: a - quotient(a,b)*b),
        }
        for bits in (32, 64):
            for signed in (False, True):
                ty = ("i" if signed else "u") + str(bits)
                cty = ("int" if signed else "uint") + str(bits) + "_t"
                fmt = ("PRId" if signed else "PRIu") + str(bits)
                low = -(1 << (bits-1)) if signed else 0
                high = (1 << (bits-1 if signed else bits)) - 1
                edge = sorted({low, low+1, max(low,-1), 0, 1, 2, high-1, high})
                pairs = [(a,b) for a in edge for b in edge]
                pairs += [(rng.randint(low,high),rng.randint(low,high)) for _ in range(64)]
                # Use raw 64-bit constants cast to the agreed C ABI type,
                # avoiding host signed-literal limitations at INT64_MIN.
                def lit(v):
                    return f"({cty})UINT64_C({v % (1<<bits)})"
                for name,(op,ref) in operators.items():
                    name = f"{ty}_{name}"
                    sources.append(f"export fn {name}(a:{ty},b:{ty})->{ty} {{return a {op} b;}}")
                    prototypes.append(f"extern {cty} {name}({cty},{cty});")
                    for a,b in pairs:
                        if op in "/%" and (b == 0 or signed and a == low and b == -1):
                            continue
                        statements.append(f'printf("%" {fmt} "\\n",{name}({lit(a)},{lit(b)}));')
                        expected.append((name,a,b,wrap(ref(a,b),bits,signed)))
                name = f"{ty}_cmp"
                sources.append(f"""export fn {name}(a:{ty},b:{ty})->i32 {{
                    if a<b {{return 1;}} if a==b {{return 2;}} return 3;
                }}""")
                prototypes.append(f"extern int32_t {name}({cty},{cty});")
                for a,b in pairs:
                    statements.append(f'printf("%" PRId32 "\\n",{name}({lit(a)},{lit(b)}));')
                    expected.append((name,a,b,1 if a<b else 2 if a==b else 3))
        driver = "#include <stdint.h>\n#include <inttypes.h>\n#include <stdio.h>\n" + "\n".join(prototypes) + "\nint main(void){\n" + "\n".join(statements) + "\nreturn 0;}"
        binary = self.native("\n".join(sources), driver)
        results = self.run_cmd([binary],timeout=10).stdout.splitlines()
        self.assertEqual(len(results),len(expected))
        for result,(op,a,b,wanted) in zip(results,expected):
            self.assertEqual(int(result),wanted,f"{op}({a},{b}) seed={SEED:#x}")

    def test_seeded_narrow_integer_and_traps(self):
        rng=random.Random(SEED+3)
        sources=[]
        cases=[]
        for bits in (8,16):
            for signed in (False,True):
                ty=("i" if signed else "u")+str(bits)
                low=-(1 << (bits-1)) if signed else 0
                high=(1 << (bits-1 if signed else bits))-1
                edge=[low,low+1,0,1,high-1,high]
                pairs=[(a,b) for a in edge for b in edge]
                pairs.extend((rng.randint(low,high),rng.randint(low,high)) for _ in range(24))
                # Narrow types are deliberately kept behind the C ABI.
                for op,calc in [("+",lambda a,b:a+b),("-",lambda a,b:a-b),
                                ("*",lambda a,b:a*b),("/",quotient),
                                ("%",lambda a,b:a-quotient(a,b)*b)]:
                    for a,b in pairs:
                        if op in "/%" and (not b or signed and a==low and b==-1):
                            continue
                        wanted=wrap(calc(a,b),bits,signed)
                        cases.append((ty,a,b,op,wanted))
                if signed:
                    for a in edge:
                        cases.append((ty,a,0,"neg",wrap(-a,bits,signed)))
        for i,(ty,a,b,op,wanted) in enumerate(cases):
            expr="-a" if op=="neg" else f"a {op} b"
            sources.append(f"fn narrow_{i}(a:{ty},b:{ty})->{ty} {{return {expr};}}")
        statements=[f"if narrow_{i}({a}{ty},{b}{ty}) != {wanted}{ty} {{return {i+1};}}" for i,(ty,a,b,_,wanted) in enumerate(cases)]
        sources.append("export fn narrow_probe()->i32 {"+ "\n".join(statements)+"return 0;}")
        # Dynamic trap tests: C supplies the divisor, so neither front-end
        # constant folding nor optimizer can remove the invalid operation.
        prototypes=[]
        dispatch=[]
        for bits in (32,64):
            for signed in (False,True):
                ty=("i" if signed else "u")+str(bits)
                cty=("int" if signed else "uint")+str(bits)+"_t"
                for op,name in [("/","div"),("%","rem")]:
                    fn=f"trap_{ty}_{name}"
                    sources.append(f"export fn {fn}(a:{ty},b:{ty})->{ty} {{return a {op} b;}}")
                    prototypes.append(f"extern {cty} {fn}({cty},{cty});")
                    dispatch.append(f'if (n=={len(dispatch)+1}) return {fn}(1,0)!=0;')
                    if signed:
                        dispatch.append(f'if (n=={len(dispatch)+1}) return {fn}(INT{bits}_MIN,-1)!=0;')
        driver="#include <stdint.h>\n#include <stdio.h>\n#include <stdlib.h>\nextern int32_t narrow_probe(void);\n"+"\n".join(prototypes)+"\nint main(int argc,char**argv){if(argc==1){printf(\"%d\\n\",narrow_probe());return 0;}int n=atoi(argv[1]);"+" ".join(dispatch)+"return 9;}"
        binary=self.native("\n".join(sources),driver)
        failure=int(self.run_cmd([binary],timeout=10).stdout)
        detail=cases[failure-1] if failure else None
        self.assertEqual(failure,0,f"narrow differential case: {detail}")
        for case in range(1,len(dispatch)+1):
            result=self.run_cmd([binary,str(case)],success=False,timeout=5)
            self.assertLess(result.returncode,0,f"native trap case {case} returned normally")

    def test_seeded_control_flow_owned_borrowed_outcome(self):
        rng=random.Random(SEED+1)
        sources=["""
fn step(data:borrow mut [u8], index:u32, delta:u8)->unit {
    data[index]=data[index]+delta;
}
fn digest(data:borrow [u8], reject:i32)->outcome {
    var i:u32=0u32; var total:i32=0;
    while i<len(data) {
        total=total+widen_i32(data[i]);
        i=i+1u32;
    }
    if reject==1 {return err(total);}
    return ok(total);
}
"""]
        calls,expected=[],[]
        for case in range(64):
            n=rng.randrange(1,17)
            rounds=rng.randrange(1,33)
            reject=rng.randrange(2)
            values=[rng.randrange(256) for _ in range(n)]
            mutations=[(rng.randrange(n),rng.randrange(256)) for _ in range(rounds)]
            name=f"ownership_{case}"
            body=[f"using original=alloc_u8({n}u32);"]
            body.extend(f"original[{i}u32]={v}u8;" for i,v in enumerate(values))
            body.append("using moved=move original;")
            for i,delta in mutations:
                body.append(f"step(borrow mut moved,{i}u32,{delta}u8);")
                values[i]=(values[i]+delta)%256
            body.append(f"match digest(borrow moved,{reject}) {{ok(v) {{return v;}} err(e) {{return -e-1;}}}}")
            sources.append(f"export fn {name}()->i32 {{"+ " ".join(body)+"}")
            calls.append(name)
            expected.append(-sum(values)-1 if reject else sum(values))
        # The object needs the runtime allocator supplied by the normal build
        # path. Build a Moraine native main with a separate C output helper.
        helper=self.work/"driver.c"
        helper.write_text("#include <stdint.h>\n#include <stdio.h>\nvoid report(int32_t x){printf(\"%d\\n\",x);}")
        obj=self.work/"driver.o"
        self.run_cmd([CC,"-c",helper,"-o",obj])
        sources.append('extern "C" fn report(x:i32)->unit;')
        sources.append('export fn main()->i32 { unsafe {'+" ".join(f"report({name}());" for name in calls)+'} return 0;}')
        binary=self.work/"owned"
        self.run_cmd([*CLI,"build",self.source("\n".join(sources)),"--link",obj,"-o",binary])
        actual=list(map(int,self.run_cmd([binary],timeout=10).stdout.splitlines()))
        self.assertEqual(actual,expected)

    def test_seeded_invalid_diagnostics(self):
        rng=random.Random(SEED+2)
        cases=[
            ('fn f()->i32 { return 2u32; }','expected i32'),
            ('fn f()->i32 { if true {return 2;} }','not all paths'),
            ('fn f()->unit {let x:i32=1; x=2;}','immutable'),
            ('fn f()->i8 {return 128i8;}','outside i8 range'),
            ('fn f()->unit {using data=alloc_u8(1u32); free data; free data;}','freed'),
            ('fn f()->unit {using data=alloc_u8(1u32);using moved=move data; data[0u32]=1u8;}','moved'),
            ('fn g(a:borrow [u8],b:borrow mut [u8])->unit {} fn f()->unit {using data=alloc_u8(1u32);g(borrow data,borrow mut data);}','conflicting borrow'),
            ('fn f(a:borrow [u8])->unit {a[0u32]=1u8;}','read-only borrow'),
            ('fn f()->outcome {return ok(false);}','expected i32'),
            ('fn f()->i32 {match ok(1) {ok(v) {return v;}}}',"expected 'err'"),
        ]
        for body,diagnostic in cases:
            for _ in range(3):
                prefix="// seeded fixture\n"+"\n"*rng.randrange(0,7)+" "*rng.randrange(0,9)
                with self.subTest(diagnostic=diagnostic,prefix=len(prefix)):
                    src=self.source(prefix+body+"\n")
                    result=self.run_cmd([*CLI,"check",src],success=False,timeout=5)
                    self.assertEqual(result.returncode,1,result.stderr)
                    self.assertIn(diagnostic,result.stderr)
                    self.assertNotIn("Traceback",result.stderr)
                    match=re.search(r":(\d+):(\d+): error:",result.stderr)
                    self.assertIsNotNone(match,result.stderr)
                    line,col=map(int,match.groups())
                    lines=src.read_text().splitlines()
                    self.assertGreaterEqual(line,2)
                    self.assertLessEqual(line,len(lines))
                    self.assertGreaterEqual(col,1)
                    self.assertLessEqual(col,len(lines[line-1])+1)
                    self.assertIn("^",result.stderr)


if __name__ == "__main__":
    unittest.main()
