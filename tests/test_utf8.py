import pathlib
import random
import shutil
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/"moraine"

class UTF8Tests(unittest.TestCase):
    def run_cmd(self,*args,code=0):
        p=subprocess.run([str(x) for x in args],capture_output=True,timeout=30)
        self.assertEqual(p.returncode,code,p.stderr.decode(errors="replace"))
        return p.stdout

    def test_scalar_roundtrip_reference(self):
        rng=random.Random(27)
        scalars=[0,65,127,128,2047,2048,55295,57344,65535,65536,1114111,0x4e2d,0x1f600,0x301]
        scalars += [x for x in (rng.randrange(0x110000) for _ in range(80)) if not 0xd800<=x<=0xdfff]
        source=['import u "std:utf8"; export fn main() -> i32 { using b = alloc_u8(4u32); if !buffer_ok(b) { return 1; }']
        for scalar in scalars:
            data=chr(scalar).encode()
            source.append(f'if u.encode({scalar}u32, borrow mut b, 0u32) != {len(data)}u32 {{ return 2; }}')
            for i,byte in enumerate(data):
                source.append(f'if b[{i}u32] != {byte}u8 {{ return 3; }}')
            source.append(f'match u.decode(borrow b, 0u32, {len(data)}u32) {{ ok(value) {{ if value != {scalar} {{ return 4; }} }} err(reason) {{ return 5; }} }}')
        source.append('b[0u32] = 42u8; if u.encode(55296u32, borrow mut b, 0u32) != 0u32 { return 6; } if b[0u32] != 42u8 { return 7; } if u.encode(1114112u32, borrow mut b, 0u32) != 0u32 { return 8; } if u.encode(128u32, borrow mut b, 3u32) != 0u32 { return 9; } return 0; }')
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td); f=p/"probe.mor";f.write_text("\n".join(source))
            self.run_cmd(CLI,"build",f,"-o",p/"probe")
            self.run_cmd(p/"probe")

    def test_native_reference_and_invalid_input(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td); project=p/"project";shutil.copytree(ROOT/"examples/morutf8",project)
            self.run_cmd(CLI,"project","lock","--project",project)
            tool=pathlib.Path(self.run_cmd(CLI,"project","build","--locked","--project",project).decode().strip())
            f=p/"text"
            for text in ("","A\0中😀e\u0301\n","\U0010ffff\u0800\u007f","x"*65536):
                raw=text.encode();f.write_bytes(raw)
                self.assertEqual(self.run_cmd(tool,f),f"bytes={len(raw)} scalars={len(text)}\n".encode())
                self.assertEqual(self.run_cmd(tool,f,"0",str(min(3,len(text)))),text[:3].encode())
            for raw in (b"\x80",b"\xc0\x80",b"\xed\xa0\x80",b"\xf4\x90\x80\x80",b"\xf0\x9f\x98",b"\xe2A\x80",b"\xe0\x80\x80",b"\xf5\x80\x80\x80"):
                f.write_bytes(raw)
                with self.assertRaises(UnicodeDecodeError): raw.decode()
                self.run_cmd(tool,f,code=4)
            f.write_bytes(b"x"*65537);self.run_cmd(tool,f,code=5)
            f.write_bytes("中".encode());self.run_cmd(tool,f,"1","1",code=2)
            self.assertEqual(self.run_cmd(tool,f,"1","0"),b"")

    def test_pure_profile(self):
        with tempfile.TemporaryDirectory() as td:
            f=pathlib.Path(td)/"probe.mor";f.write_text('import u "std:utf8"; export fn main() -> i32 { return 0; }')
            ir=self.run_cmd(CLI,"ir",f,"--profile","core")
            self.assertNotIn(b"@moraine_os_",ir)
            self.assertNotIn(b"@calloc",ir)
