import json
import pathlib
import random
import shutil
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/"moraine"

class JsonTests(unittest.TestCase):
    def cmd(self,*args,code=0):
        p=subprocess.run([str(x) for x in args],capture_output=True,timeout=20)
        self.assertEqual(p.returncode,code,p.stderr.decode(errors="replace"))
        return p.stdout

    def test_native_validator_reference_and_malformed(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); project=root/"demo";shutil.copytree(ROOT/"examples/morjson",project)
            self.cmd(CLI,"project","lock","--project",project)
            exe=pathlib.Path(self.cmd(CLI,"project","build","--locked","--project",project).decode().strip())
            f=root/"data"
            rng=random.Random(30)
            atoms=[None,True,False,0,-2147483649,1.2e-30,"中😀\0\n","e\u0301",'"\\',""]
            def data(depth):
                if depth>=4 or rng.randrange(3)==0:return rng.choice(atoms)
                if rng.randrange(2):return [data(depth+1) for _ in range(rng.randrange(5))]
                return {str(i)+"😀":data(depth+1) for i in range(rng.randrange(5))}
            for i in range(60):
                f.write_text(json.dumps(data(0),ensure_ascii=bool(i%2),allow_nan=False))
                self.assertEqual(self.cmd(exe,"--validate",f),b"valid JSON\n")
            for raw in (b"",b"1 2",b"01",b"-01",b"+1",b"1.",b"1e",b"1e+",b"NaN",b"Infinity",
                        b"[1,]",b'{"a":1,}',b'{"a" 1}',b'{"a":}',b'"\x00"',b'"\xff"',b'"\\x41"',
                        b'"\\uD800"',b'"\\uDC00"',b'"\\uD800\\u0041"',b'"\\u12"',b'\x0btrue',b'{}junk',
                        b"["*40+b"0"+b"]"*40):
                f.write_bytes(raw);self.cmd(exe,"--validate",f,code=4)
            f.write_bytes(b" "*65537);self.cmd(exe,"--validate",f,code=5)
            f.write_text('{"app":{"name":"a","port":1,"enabled":false,"features":[],"\\u0070ort":2}}')
            self.cmd(exe,f,code=7)
            f.write_text('{"app":{"name":"a","port":2147483648,"enabled":false,"features":[]}}')
            self.cmd(exe,f,code=7)
            f.write_text('{"app":{"name":"a","port":1e0,"enabled":false,"features":[]}}')
            self.cmd(exe,f,code=7)
            f.write_text('{"app":{"name":"a","\\u0070ort":-2147483648,"enabled":false,"features":[null,{},[true]]}}')
            self.assertEqual(self.cmd(exe,f),b'name="a"\nport=-2147483648\nenabled=false\nfeatures=3\n')

    def test_decode_escape_and_bounded_output(self):
        raw=b'"\\uD83D\\uDE00\\u0000\\n'+ "中".encode()+b'"'
        expected=json.loads(raw).encode()
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/"probe.mor"
            lines=['import j "std:json"; export fn main()->i32 { using input=alloc_u8(64u32); using out=alloc_u8(64u32); using tiny=alloc_u8(1u32); if !buffer_ok(input) { return 1; } if !buffer_ok(out) { return 1; } if !buffer_ok(tiny) { return 1; }']
            lines += [f'input[{i}u32]={b}u8;' for i,b in enumerate(raw)]
            lines += [f'if j.decode_string(borrow input,0u32,{len(raw)}u32,borrow mut out)!={len(expected)}u32 {{ return 2; }}',
                      f'if j.decode_string(borrow input,0u32,{len(raw)}u32,borrow mut tiny)!=j.invalid() {{ return 3; }}']
            lines += [f'if out[{i}u32]!={b}u8 {{ return 4; }}' for i,b in enumerate(expected)]
            lines.append('return 0; }');f.write_text("\n".join(lines))
            self.cmd(CLI,"build",f,"-o",p/"probe");self.cmd(p/"probe")
            f.write_text('import j "std:json"; export fn main()->i32 { return 0; }')
            ir=self.cmd(CLI,"ir",f,"--profile","core")
            self.assertNotIn(b"@moraine_os_",ir);self.assertNotIn(b"@calloc",ir)
