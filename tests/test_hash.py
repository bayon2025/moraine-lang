"""FIPS SHA-256 vectors, independent hashlib reference and failure atomicity."""
import hashlib
import json
import pathlib
import random
import shutil
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'
class HashTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name)
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=45)
        self.assertEqual(r.returncode,code,r.stderr);self.assertNotIn(b'Traceback',r.stderr);return r.stdout
    def test_file_vectors_and_independent_random(self):
        p=self.root/'hash';shutil.copytree(ROOT/'examples/morhash',p)
        self.cmd(CLI,'project','lock','--project',p);self.cmd(CLI,'project','test','--locked','--project',p)
        exe=pathlib.Path(self.cmd(CLI,'project','build','--locked','--project',p).decode().strip())
        fixture=self.root/'文字 😀.bin'
        vectors=[(b'','e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'),
                 (b'abc','ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'),
                 (b'abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq','248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1'),
                 (b'a'*1000000,'cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0')]
        for raw,expected in vectors:
            fixture.write_bytes(raw)
            self.assertEqual(hashlib.sha256(raw).hexdigest(),expected)
            self.assertEqual(self.cmd(exe,fixture),expected.encode()+b'\n')
            self.assertEqual(fixture.read_bytes(),raw)
        rng=random.Random(57)
        for n in [1,2,55,56,63,64,65,119,120,127,128,129,255,256,257,4095,4096,4097]+[rng.randrange(12000) for _ in range(35)]:
            raw=bytes(rng.randrange(256) for _ in range(n));fixture.write_bytes(raw)
            self.assertEqual(self.cmd(exe,fixture),hashlib.sha256(raw).hexdigest().encode()+b'\n')
        self.cmd(exe,code=2);self.cmd(exe,self.root/'missing',code=3)
        self.cmd(exe,self.root,code=3)
        with fixture.open("wb") as oversized: oversized.truncate(16777217)
        self.assertEqual(self.cmd(exe,fixture,code=4),b"")
        self.assertEqual(fixture.stat().st_size,16777217)
        # Capability report and actual build refuse file.read, leaving prior lock untouched.
        report=json.loads(self.cmd(CLI,'project','capabilities','--project',p))
        self.assertEqual(report['required'],['args','file.read','heap','stderr','stdout'])
        lock=(p/'moraine.lock').read_bytes()
        config=json.loads((p/'moraine.json').read_text());config['capabilities'].remove('file.read')
        (p/'moraine.json').write_text(json.dumps(config))
        self.assertEqual(json.loads(self.cmd(CLI,'project','capabilities','--project',p))['missing'],['file.read'])
        self.cmd(CLI,'project','check','--project',p,code=1)
        self.cmd(CLI,'project','lock','--project',p,code=1)
        self.assertEqual((p/'moraine.lock').read_bytes(),lock)
    def test_streaming_splits_and_capacity_failure(self):
        source=(ROOT/'examples/morhash/main.mor').read_text()
        source=source.replace('if argc!=2 { return 2; }','''if argc!=3 { return 2; }
    var split:u32=0u32; var pos:u32=0u32; var digit:u64=io.arg_byte(2,0u64);
    while digit<=57u64 { if digit<48u64 { return 2; } split=split*10u32+narrow_u32(digit-48u64); pos=pos+1u32; digit=io.arg_byte(2,widen_u64(pos)); }
    if split==0u32 { return 2; } if split>4096u32 { return 2; }''')
        source=source.replace('if used==4096u32 {','if used==split {')
        src=self.root/'stream.mor';src.write_text(source);exe=self.root/'stream'
        self.cmd(CLI,'build',src,'-o',exe)
        fixture=self.root/'split.bin';rng=random.Random(570)
        for n in (0,55,56,63,64,65,127,128,129,4097):
            raw=bytes(rng.randrange(256) for _ in range(n));fixture.write_bytes(raw)
            for split in (1,2,7,31,55,56,63,64,65,127,4096):
                self.assertEqual(self.cmd(exe,fixture,str(split)),hashlib.sha256(raw).hexdigest().encode()+b'\n')
        src=self.root/'atomic.mor';src.write_text('''import h "std:hash";
fn equal(a:borrow [u8],b:borrow [u8])->bool {
    if len(a)!=len(b) { return false; }
    var i:u32=0u32; while i<len(a) { if a[i]!=b[i] { return false; } i=i+1u32; } return true;
}
fn copy(a:borrow [u8],b:borrow mut [u8])->unit { var i:u32=0u32; while i<len(a) { b[i]=a[i]; i=i+1u32; } }
export fn main()->i32 {
    using state=alloc_u8(109u32); using old=alloc_u8(109u32); using input=alloc_u8(3u32);
    using tiny=alloc_u8(31u32); using output=alloc_u8(33u32);
    if !buffer_ok(state) { return 1; } if !buffer_ok(old) { return 1; }
    if !buffer_ok(input) { return 1; } if !buffer_ok(tiny) { return 1; }
    if !buffer_ok(output) { return 1; }
    state[108u32]=99u8; tiny[0u32]=13u8; tiny[30u32]=71u8; output[32u32]=42u8;
    match h.sha256_init(borrow mut tiny) { ok(n) { return 2; } err(e) { if e!=2u8 { return 2; } } }
    if tiny[0u32]!=13u8 { return 2; } if tiny[30u32]!=71u8 { return 2; }
    match h.sha256_update(borrow mut state,borrow input,0u32) { ok(n) { return 3; } err(e) {} }
    match h.sha256_init(borrow mut state) { ok(n) {} err(e) { return 4; } }
    if state[108u32]!=99u8 { return 4; }
    copy(borrow state,borrow mut old);
    match h.sha256_update(borrow mut state,borrow input,4u32) { ok(n) { return 5; } err(e) { if e!=1u8 { return 5; } } }
    if !equal(borrow state,borrow old) { return 5; }
    match h.sha256_finish(borrow mut state,borrow mut tiny) { ok(n) { return 6; } err(e) { if e!=2u8 { return 6; } } }
    if !equal(borrow state,borrow old) { return 6; }
    if tiny[0u32]!=13u8 { return 6; } if tiny[30u32]!=71u8 { return 6; }
    // Inject maximum legal count (state storage is caller-owned scratch, not authenticated).
    state[4u32]=31u8;
    var i:u32=5u32; while i<12u32 { state[i]=255u8; i=i+1u32; }
    copy(borrow state,borrow mut old);
    match h.sha256_update(borrow mut state,borrow input,1u32) { ok(n) { return 7; } err(e) { if e!=3u8 { return 7; } } }
    if !equal(borrow state,borrow old) { return 7; }
    state[4u32]=255u8; copy(borrow state,borrow mut old);
    match h.sha256_finish(borrow mut state,borrow mut output) { ok(n) { return 8; } err(e) { if e!=1u8 { return 8; } } }
    if !equal(borrow state,borrow old) { return 8; }
    if output[0u32]!=0u8 { return 8; } if output[32u32]!=42u8 { return 8; }
    match h.sha256_init(borrow mut state) { ok(n) {} err(e) { return 9; } }
    input[0u32]=97u8; input[1u32]=98u8; input[2u32]=99u8;
    match h.sha256_update(borrow mut state,borrow input,3u32) { ok(n) {} err(e) { return 9; } }
    match h.sha256_finish(borrow mut state,borrow mut output) { ok(n) { if n!=32u32 { return 9; } } err(e) { return 9; } }
    if output[0u32]!=186u8 { return 9; } if output[31u32]!=173u8 { return 9; } if output[32u32]!=42u8 { return 9; }
    i=0u32; while i<108u32 { if state[i]!=0u8 { return 10; } i=i+1u32; }
    if state[108u32]!=99u8 { return 10; }
    match h.sha256_finish(borrow mut state,borrow mut output) { ok(n) { return 11; } err(e) {} }
    if output[0u32]!=186u8 { return 11; } if output[31u32]!=173u8 { return 11; }
    return 0;
}
''')
        exe=self.root/'atomic';self.cmd(CLI,'build',src,'-o',exe);self.cmd(exe)
        src.write_text('import h "std:hash"; export fn main()->i32 { return 0; }')
        ir=self.cmd(CLI,'ir',src,'--profile','core')
        for bad in (b'@moraine_os_',b'@calloc',b'@free'):self.assertNotIn(bad,ir)
        self.cmd(CLI,'check',src,'--profile','kernel')
