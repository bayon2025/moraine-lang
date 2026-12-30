"""Native clock and bounded lexical path/text operations."""
import json
import pathlib
import random
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'

class TimePathTextTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=pathlib.Path(tmp.name)
    def cmd(self,*args,code=0):
        r=subprocess.run([x if isinstance(x,bytes) else str(x) for x in args],capture_output=True,timeout=30,cwd=self.root)
        self.assertEqual(r.returncode,code,r.stderr)
        self.assertNotIn(b'Traceback',r.stderr)
        return r.stdout if code==0 else r.stderr
    def tool(self):
        p=self.root/'morinspect';shutil.copytree(ROOT/'examples/morinspect',p)
        self.cmd(CLI,'project','lock','--project',p)
        self.cmd(CLI,'project','test','--locked','--project',p)
        binary=pathlib.Path(self.cmd(CLI,'project','build','--locked','--project',p).decode().strip())
        return p,binary
    def test_unicode_paths_and_seeded_native_reference(self):
        _,exe=self.tool()
        rng=random.Random(51)
        for i in range(60):
            left=rng.choice(['/', 'a', '/a//b//','中/','//','a/..'])
            right=rng.choice(['x','😀/a','b/../c/','中文😀.txt','e\u0301','😀//a//'])
            needle=rng.choice(['a','中','😀','z','e\u0301'])
            joined=left.rstrip('/')+'/'+right if left.rstrip('/') else '/'+right
            end=joined.rstrip('/') or '/'
            base=end.rsplit('/',1)[-1] or '/'
            parent=end[:-len(base)].rstrip('/') or ('/' if end.startswith('/') else '')
            expected=f'joined={joined}\nbasename={base}\ndirname={parent}\ncontains={"yes" if needle in base else "no"}\n'.encode()
            self.assertEqual(self.cmd(exe,left,right,needle),expected)
        self.cmd(exe,'a','/outside','a',code=4)
        self.cmd(exe,'','b','a',code=3)
        self.cmd(exe,'a','b','',code=3)
        self.cmd(exe,'a','x'*4097,'a',code=3)
        self.cmd(exe,'a','b\nnot-a-label','a',code=3)
        self.cmd(exe,'a',b'\xff','a',code=3)
        output=self.cmd(exe,'a','b','b','--time')
        self.assertRegex(output,rb'elapsed_ms=[0-9]+\n$')
    def test_clock_native_and_capabilities(self):
        p,exe=self.tool()
        config=json.loads((p/'moraine.json').read_text())
        report=json.loads(self.cmd(CLI,'project','capabilities','--project',p))
        self.assertIn('clock.read',report['required']);self.assertNotIn('ffi',report['required'])
        config['capabilities'].remove('clock.read');(p/'moraine.json').write_text(json.dumps(config))
        self.assertIn(b'missing capabilities: clock.read',self.cmd(CLI,'project','check','--project',p,code=1))
        source=self.root/'clock.mor'
        source.write_text('''import t "std:time";
import io "std:io";
export fn moraine_main(argc: i32) -> i32 {
    match t.unix_ms() { ok(n) { if io.write_u64(1,n) != 0 { return 3; } } err(e) { return 1; } }
    match t.monotonic_ms() { ok(n) {
        match t.monotonic_ms() { ok(m) {
            match t.elapsed_ms(n,m) { ok(ms) {} err(e) { return 2; } }
        } err(e) { return 1; } }
    } err(e) { return 1; } }
    if t.utc_weekday(0u64)!=4u64 || t.utc_weekday(345600000u64)!=1u64 || t.utc_ms_of_day(86400001u64)!=1u64 { return 8; }
    match t.elapsed_ms(2u64,1u64) { ok(ms) { return 4; } err(e) {} }
    return io.println("");
}
''')
        binary=self.root/'clock'
        self.cmd(CLI,'build',source,'-o',binary)
        before=int(time.time()*1000);actual=int(self.cmd(binary));after=int(time.time()*1000)
        self.assertLessEqual(before,actual);self.assertLessEqual(actual,after)
        self.assertIn(b'profile core forbids hosted std:time',self.cmd(CLI,'check',source,'--profile','core',code=1))
    def test_pure_text_path_bounds_and_transaction(self):
        source=self.root/'probe.mor'
        source.write_text('''import p "std:path";
import t "std:text";
export fn main() -> i32 {
    using a = alloc_u8(3u32);
    using b = alloc_u8(2u32);
    using c = alloc_u8(3u32);
    if !buffer_ok(a) { return 1; }
    if !buffer_ok(b) { return 1; }
    if !buffer_ok(c) { return 1; }
    a[0u32]=65u8; a[1u32]=66u8; a[2u32]=67u8;
    b[0u32]=66u8; b[1u32]=67u8;
    c[0u32]=88u8;
    if !t.ends_with(borrow a,3u32,borrow b,2u32) { return 2; }
    if t.starts_with(borrow a,3u32,borrow b,2u32) { return 3; }
    if t.find(borrow a,0u32,3u32,borrow b,2u32)!=1u32 { return 4; }
    if t.find(borrow a,0u32,4u32,borrow b,2u32)!=4u32 { return 4; }
    match p.join(borrow a,3u32,borrow b,2u32,borrow mut c) {
        ok(n) { return 5; } err(e) { if e!=2u8 { return 6; } }
    }
    if c[0u32]!=88u8 { return 7; }
    b[0u32]=0u8;
    if p.valid(borrow b,2u32) { return 8; }
    b[0u32]=255u8;
    if p.valid(borrow b,2u32) { return 9; }
    if p.basename_start(borrow b,2u32)!=4294967295u32 { return 10; }
    return 0;
}
''')
        binary=self.root/'probe';self.cmd(CLI,'build',source,'-o',binary);self.cmd(binary)
        source.write_text('import p "std:path"; import t "std:text"; export fn main()->i32 { return 0; }')
        ir=self.cmd(CLI,'ir',source,'--profile','core')
        for forbidden in (b'@moraine_clock_',b'@moraine_os_',b'@calloc',b'@free'):
            self.assertNotIn(forbidden,ir)
        self.cmd(CLI,'check',source,'--profile','kernel')
