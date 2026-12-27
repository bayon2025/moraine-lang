"""Native bounded record scan and chunk API contract."""
import json
import pathlib
import random
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLI = ROOT / "moraine"

class RecordTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name)

    def cmd(self, *args, code=0):
        r = subprocess.run(list(map(str,args)), cwd=self.root, capture_output=True, timeout=45)
        self.assertEqual(r.returncode, code, r.stderr)
        return r.stdout

    def test_native_records_and_capabilities(self):
        project = self.root / "records"
        shutil.copytree(ROOT / "examples/morrecords", project)
        self.cmd(CLI,"project","lock","--project",project)
        self.cmd(CLI,"project","test","--locked","--project",project)
        exe = pathlib.Path(self.cmd(CLI,"project","build","--locked","--project",project).decode().strip())
        f = self.root / "文本 😀.bin"
        rng = random.Random(58)
        samples = [b"", b"\n", b"\n\n", b"a", b"a\n", b"\x00\xff\r\n", b"x"*4095+b"\n\n", b"x"*4096+b"\ny", b"x"*4097, b"x"*16384] + [bytes(rng.randrange(256) for _ in range(rng.randrange(20000))) for _ in range(40)]
        for raw in samples:
            f.write_bytes(raw)
            records = raw.split(b"\n")
            if records[-1] == b"": records.pop()
            expected = f"bytes={len(raw)} records={len(records)} empty={records.count(b'')} longest={max(map(len, records),default=0)}\n".encode()
            self.assertEqual(self.cmd(exe,f), expected)
            self.assertEqual(f.read_bytes(),raw)
        with f.open("wb") as out: out.truncate(16777216)
        self.assertEqual(self.cmd(exe,f),b"bytes=16777216 records=1 empty=0 longest=16777216\n")
        with f.open("ab") as out: out.write(b"x")
        self.assertEqual(self.cmd(exe,f,code=4),b"")
        self.assertEqual(self.cmd(exe,self.root,code=3),b"")
        self.assertEqual(self.cmd(exe,self.root/"missing",code=3),b"")
        self.cmd(exe,code=2)
        config=json.loads((project/"moraine.json").read_text())
        config["capabilities"].remove("file.read")
        (project/"moraine.json").write_text(json.dumps(config))
        self.assertEqual(json.loads(self.cmd(CLI,"project","capabilities","--project",project))["missing"],["file.read"])
        self.cmd(CLI,"project","check","--project",project,code=1)

    def test_chunk_contract_and_stale_handle(self):
        src=self.root/"probe.mor"
        src.write_text('''import io "std:io";
export fn moraine_main(argc:i32)->i32 {
    using buf=alloc_u8(3u32);
    if !buffer_ok(buf) { return 1; }
    using empty=alloc_u8(0u32);
    let f:i32=io.open_file_arg(1);
    if f<0 { return 2; }
    match io.read_chunk(f,borrow mut empty) { ok(n) {return 10;} err(e) {if e!=1u8 {return 10;}} }
    match io.read_chunk(f,borrow mut buf) { ok(n) { if n!=3u32 {return 3;} } err(e) {return 3;} }
    if buf[0u32]!=65u8 {return 4;}
    if buf[1u32]!=0u8 {return 4;}
    if buf[2u32]!=255u8 {return 4;}
    match io.read_chunk(f,borrow mut buf) { ok(n) {if n!=1u32 {return 5;}} err(e) {return 5;} }
    if buf[0u32]!=66u8 {return 6;}
    if buf[2u32]!=255u8 {return 6;}
    match io.read_chunk(f,borrow mut buf) {ok(n) {if n!=0u32 {return 7;}} err(e) {return 7;} }
    if io.close(f)!=0 {return 8;}
    match io.read_chunk(f,borrow mut buf) {ok(n) {return 9;} err(e) {if e!=2u8 {return 9;}}}
    return 0;
}
''')
        exe=self.root/"probe"
        self.cmd(CLI,"build",src,"-o",exe)
        f=self.root/"data"; f.write_bytes(b"A\0\xffB")
        self.cmd(exe,f)
        # Hosted API is not available in core/kernel.
        self.cmd(CLI,"check",src,"--profile","core",code=1)
