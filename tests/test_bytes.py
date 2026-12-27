"""Pure native binary codecs compared with Python integer/hex reference."""
import pathlib
import random
import shutil
import subprocess
import tempfile
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/'moraine'
class BytesTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name)
    def cmd(self,*args,code=0):
        r=subprocess.run([a if isinstance(a,bytes) else str(a) for a in args],cwd=self.root,capture_output=True,timeout=40)
        self.assertEqual(r.returncode,code,r.stderr);self.assertNotIn(b'Traceback',r.stderr);return r.stdout
    def test_native_packet_reference(self):
        p=self.root/'packet';shutil.copytree(ROOT/'examples/morpacket',p)
        self.cmd(CLI,'project','lock','--project',p);self.cmd(CLI,'project','test','--locked','--project',p)
        exe=pathlib.Path(self.cmd(CLI,'project','build','--locked','--project',p).decode().strip())
        rng=random.Random(55)
        for _ in range(80):
            seq=rng.randrange(1<<32);flags=rng.randrange(4)
            payload=bytes(rng.randrange(256) for _ in range(rng.randrange(100)))
            record=bytes([1,flags])+seq.to_bytes(4,'little')+len(payload).to_bytes(2,'big')+payload
            self.assertEqual(self.cmd(exe,record.hex().upper()),f'sequence={seq} flags={flags} payload={len(payload)}\n{record.hex()}\n'.encode())
        for invalid in ('','01','0000000000000000','0104000000000000','0100000000000001','010000000000000000'):
            self.cmd(exe,invalid,code=4)
        for invalid in ('0','0g','00 0','0x','００'):
            self.cmd(exe,invalid,code=3)
        self.cmd(exe,'00'*4105,code=2)
        record=b'\x01\x03'+b'\xff'*4+(4096).to_bytes(2,'big')+bytes(range(256))*16
        self.assertEqual(self.cmd(exe,record.hex()),f'sequence=4294967295 flags=3 payload=4096\n{record.hex()}\n'.encode())
    def test_integer_and_hex_reference_transactional(self):
        rng=random.Random(5501)
        # Reuse a native generated probe, with randomized compile-time expected vectors.
        code=['import b "std:bytes";','export fn main()->i32 {','using data=alloc_u8(16u32);','using input=alloc_u8(16u32);','using hex=alloc_u8(32u32);','if !buffer_ok(data) { return 1; }','if !buffer_ok(input) { return 1; }','if !buffer_ok(hex) { return 1; }']
        for width in (1,2,4,8):
            for value in [0,(1<<(width*8))-1]+[rng.randrange(1<<(width*8)) for _ in range(6)]:
                for order in ('le','be'):
                    code.append(f'match b.write_{order}(borrow mut data,3u32,{width}u32,{value}u64) {{ ok(n) {{ if n!={width}u32 {{ return 2; }} }} err(e) {{ return 2; }} }}')
                    for i,v in enumerate(value.to_bytes(width,'little' if order=='le' else 'big')):
                        code.append(f'if data[{3+i}u32]!={v}u8 {{ return 3; }}')
                    code.append(f'match b.read_{order}(borrow data,3u32,{width}u32) {{ ok(n) {{ if n!={value}u64 {{ return 4; }} }} err(e) {{ return 4; }} }}')
        code+=['data[0u32]=170u8;',
               'match b.write_le(borrow mut data,0u32,1u32,256u64) { ok(n) { return 5; } err(e) { if e!=2u8 { return 6; } } }',
               'match b.write_be(borrow mut data,4294967295u32,8u32,1u64) { ok(n) { return 5; } err(e) {} }',
               'match b.write_le(borrow mut data,0u32,3u32,1u64) { ok(n) { return 5; } err(e) {} }',
               'if data[0u32]!=170u8 { return 7; }',
               'match b.read_be(borrow data,15u32,2u32) { ok(n) { return 8; } err(e) {} }']
        for size in (0,1,8,16):
            payload=bytes(rng.randrange(256) for _ in range(size))
            for i,v in enumerate(payload):code.append(f'input[{i}u32]={v}u8;')
            code.append(f'match b.hex_encode(borrow input,{size}u32,borrow mut hex) {{ ok(n) {{ if n!={size*2}u32 {{ return 9; }} }} err(e) {{ return 9; }} }}')
            for i,v in enumerate(payload.hex().encode()):code.append(f'if hex[{i}u32]!={v}u8 {{ return 10; }}')
            code.append(f'match b.hex_decode(borrow hex,{size*2}u32,borrow mut data) {{ ok(n) {{ if n!={size}u32 {{ return 11; }} }} err(e) {{ return 11; }} }}')
            for i,v in enumerate(payload):code.append(f'if data[{i}u32]!={v}u8 {{ return 12; }}')
        code+=['data[0u32]=170u8; hex[0u32]=48u8; hex[1u32]=49u8; hex[2u32]=48u8; hex[3u32]=122u8;',
               'match b.hex_decode(borrow hex,4u32,borrow mut data) { ok(n) { return 13; } err(e) {} }',
               'if data[0u32]!=170u8 { return 14; }',
               'match b.hex_decode(borrow hex,4294967295u32,borrow mut data) { ok(n) { return 15; } err(e) {} }',
               'using tiny=alloc_u8(1u32); if !buffer_ok(tiny) { return 16; } tiny[0u32]=99u8;',
               'match b.hex_encode(borrow data,1u32,borrow mut tiny) { ok(n) { return 17; } err(e) { if e!=2u8 { return 18; } } }',
               'match b.hex_decode(borrow hex,4u32,borrow mut tiny) { ok(n) { return 17; } err(e) { if e!=2u8 { return 18; } } }',
               'if tiny[0u32]!=99u8 { return 19; } return 0; }']
        src=self.root/'probe.mor';src.write_text('\n'.join(code));exe=self.root/'probe'
        self.cmd(CLI,'build',src,'-o',exe);self.cmd(exe)
        src.write_text('import b "std:bytes"; export fn main()->i32 { return 0; }')
        ir=self.cmd(CLI,'ir',src,'--profile','core')
        for forbidden in (b'@moraine_os_',b'@calloc',b'@free'):self.assertNotIn(forbidden,ir)
        self.cmd(CLI,'check',src,'--profile','kernel')
