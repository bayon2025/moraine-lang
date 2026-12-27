"""RFC 4648 canonical Base64 and CRC-32 reference checks."""
import base64
import binascii
import pathlib
import random
import shutil
import subprocess
import tempfile
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/'moraine'
class CodecTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name)
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr);self.assertNotIn(b'Traceback',r.stderr);return r.stdout
    def test_native_vectors_and_reference(self):
        p=self.root/'codec';shutil.copytree(ROOT/'examples/morcodec',p)
        self.cmd(CLI,'project','lock','--project',p);self.cmd(CLI,'project','test','--locked','--project',p)
        exe=pathlib.Path(self.cmd(CLI,'project','build','--locked','--project',p).decode().strip())
        rng=random.Random(56)
        vectors=[b'',b'f',b'fo',b'foo',b'foob',b'fooba',b'foobar',b'123456789',bytes(range(256))]
        vectors += [bytes(rng.randrange(256) for _ in range(n)) for n in [1,2,3,4,5,7,15,16,17,63,64,65,255,256,257,1023,1024,1025,4095,4096]+[rng.randrange(600) for _ in range(50)]]
        for raw in vectors:
            encoded=base64.b64encode(raw)
            self.assertEqual(self.cmd(exe,'encode',raw.hex()),encoded+b'\n')
            self.assertEqual(self.cmd(exe,'decode',encoded.decode()),raw.hex().encode()+b'\n')
            self.assertEqual(self.cmd(exe,'crc32',raw.hex()),f'{binascii.crc32(raw):08x}\n'.encode())
        for invalid in ('Z','Zg','Zg=','Zg===','Zg==\n','Zg==AAAA','AAAA=AAA','=AAA','A===','====','Zg=A','Zh==','Zm9=','AA-A','AA_A','ＡAAA','AAAA AAAA','Z g='):
            self.cmd(exe,'decode',invalid,code=3)
        self.cmd(exe,'encode','0',code=3)
        self.cmd(exe,'encode','00'*4097,code=2)
        self.cmd(exe,'decode',base64.b64encode(b'x'*4097).decode(),code=3)
    def test_failure_no_mutation_and_streaming(self):
        src=self.root/'probe.mor';src.write_text('''import b "std:bytes";
import c "std:checksum";
export fn main()->i32 {
    using input=alloc_u8(8u32);
    using output=alloc_u8(4u32);
    using tiny=alloc_u8(1u32);
    if !buffer_ok(input) { return 1; }
    if !buffer_ok(output) { return 1; }
    if !buffer_ok(tiny) { return 1; }
    input[0u32]=90u8; input[1u32]=109u8; input[2u32]=57u8; input[3u32]=118u8;
    input[4u32]=90u8; input[5u32]=104u8; input[6u32]=61u8; input[7u32]=61u8;
    output[0u32]=170u8; output[1u32]=187u8;
    match b.base64_decode(borrow input,8u32,borrow mut output) { ok(n) { return 2; } err(e) {} }
    if output[0u32]!=170u8 { return 3; } if output[1u32]!=187u8 { return 3; }
    tiny[0u32]=99u8;
    match b.base64_decode(borrow input,4u32,borrow mut tiny) { ok(n) { return 4; } err(e) { if e!=2u8 { return 5; } } }
    match b.base64_encode(borrow input,1u32,borrow mut tiny) { ok(n) { return 4; } err(e) { if e!=2u8 { return 5; } } }
    match b.base64_encode(borrow input,4294967295u32,borrow mut tiny) { ok(n) { return 4; } err(e) {} }
    if tiny[0u32]!=99u8 { return 6; }
    match c.crc32(borrow input,9u32) { ok(n) { return 7; } err(e) {} }
    // Streaming ASCII 123456789, split into 4 and 5 bytes.
    var state:u32=c.crc32_init();
    input[0u32]=49u8; input[1u32]=50u8; input[2u32]=51u8; input[3u32]=52u8;
    match c.crc32_update(state,borrow input,4u32) { ok(v) { state=v; } err(e) { return 8; } }
    input[0u32]=53u8; input[1u32]=54u8; input[2u32]=55u8; input[3u32]=56u8; input[4u32]=57u8;
    match c.crc32_update(state,borrow input,5u32) { ok(v) { state=v; } err(e) { return 8; } }
    if c.crc32_finish(state)!=3421780262u32 { return 9; }
    return 0;
}
''')
        exe=self.root/'probe';self.cmd(CLI,'build',src,'-o',exe);self.cmd(exe)
        src.write_text('import b "std:bytes"; import c "std:checksum"; export fn main()->i32 { return 0; }')
        ir=self.cmd(CLI,'ir',src,'--profile','core')
        for forbidden in (b'@moraine_os_',b'@calloc',b'@free'):self.assertNotIn(forbidden,ir)
        self.cmd(CLI,'check',src,'--profile','kernel')
