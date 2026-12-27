import ctypes
import json
import pathlib
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'

class StringTests(unittest.TestCase):
    def command(self,*args,code=0):
        r=subprocess.run([str(x) for x in args],capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'))
        return r.stdout

    def test_owned_text_literals_nul_slice_and_transaction(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/'check.mor'
            f.write_text(r'''fn verify(s: borrow [u8])->i32 { if s[3u32]!=0u8 { return 1; } return 0; }
export fn main()->i32 {
    using s=string_utf8();
    if !str_append(s,"中\u0000😀é") { return 1; }
    if len(s)!=11u32 { return 2; }
    if str_scalars(s)!=5u32 { return 3; }
    if verify(borrow s)!=0 { return 4; }
    using t=string_utf8();
    if !str_append(t,"prefix") { return 5; }
    if !str_append_slice(t,borrow s,1u32,2u32) { return 6; }
    if len(t)!=11u32 { return 7; }
    if t[6u32]!=0u8 { return 8; }
    if str_append_slice(t,borrow s,4294967295u32,2u32) { return 9; }
    if str_append_slice(t,borrow s,6u32,0u32) { return 10; }
    using invalid=vec_u8();
    if !vec_push(invalid,65u8) { return 11; }
    if !vec_push(invalid,192u8) { return 12; }
    if str_append(t,borrow invalid,2u32) { return 13; }
    if str_append(t,borrow invalid,3u32) { return 14; }
    if str_append_slice(t,borrow invalid,0u32,1u32) { return 15; }
    if len(t)!=11u32 { return 16; }
    if str_scalars(t)!=8u32 { return 17; }
    if !str_append(t,borrow s,len(s)) { return 18; }
    if len(t)!=22u32 { return 19; }
    using moved=move t;
    str_clear(moved);
    if len(moved)!=0u32 { return 20; }
    if !str_append_slice(moved,borrow s,5u32,0u32) { return 21; }
    if !str_append(moved,"\u0000") { return 22; }
    if str_scalars(moved)!=1u32 { return 23; }
    free moved;
    return 0;
}''');self.command(CLI,'build',f,'-o',p/'run');self.command(p/'run')

    def test_string_rejects_mutable_alias_and_escape(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/'check.mor'
            prefix='fn set(b:borrow mut [u8])->unit{} fn twin(a:borrow [u8], b:bool)->unit{} '
            cases=['using s=string_utf8(); s[0u32]=1u8;',
                   'using s=string_utf8(); set(borrow mut s);',
                   'using s=string_utf8(); let b:bool=vec_push(s,1u8);',
                   'using s=string_utf8(); vec_clear(s);',
                   'using s=string_utf8(); let b:bool=str_append(s,borrow s,len(s));',
                   'using s=string_utf8(); twin(borrow s,str_append(s,"x"));',
                   'using s=string_utf8(); using moved=move s; let n:u32=str_scalars(s);',
                   'using s=string_utf8(); free s; str_clear(s);',
                   'using s=string_utf8(); using v=vec_u32(); let b:bool=str_append(s,borrow v,0u32);',
                   'using s=vec_u8(); let b:bool=str_append(s,"x");']
            for body in cases:
                f.write_text(prefix+'export fn main()->i32 {'+body+' return 0;}');self.command(CLI,'check',f,code=1)
            f.write_text('export fn main()->i32 { using s=string_utf8(); return 0; }')
            self.command(CLI,'check',f,'--profile','core',code=1)

    def test_runtime_strict_utf8_reference_and_capacity(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);lib=p/'runtime.so'
            self.command('cc','-dynamiclib' if sys.platform=='darwin' else '-shared','-fPIC',ROOT/'stdlib/vector.c','-o',lib)
            native=ctypes.CDLL(str(lib)); count=native.moraine_str_scalars
            count.argtypes=[ctypes.c_char_p,ctypes.c_uint32];count.restype=ctypes.c_uint32
            rng=random.Random(35)
            inputs=[b'',b'\x00',b'\xc0\x80',b'\xed\xa0\x80',b'\xf4\x90\x80\x80',b'\xf0\x9f',b'\xe0\x80\x80',b'\x80',b'\xf5\x80\x80\x80']
            inputs += [rng.randbytes(rng.randrange(1,25)) for _ in range(1000)]
            inputs += [''.join(chr(cp) for cp in [rng.randrange(0x110000) for _ in range(10)] if not 0xd800<=cp<=0xdfff).encode() for _ in range(500)]
            for data in inputs:
                try:expected=len(data.decode('utf-8'))
                except UnicodeDecodeError:expected=0xffffffff
                self.assertEqual(count(data,len(data)),expected,repr(data))
            class Descriptor(ctypes.Structure):_fields_=[('data',ctypes.c_void_p),('length',ctypes.c_uint32),('cap',ctypes.c_uint32)]
            append=native.moraine_str_append;append.argtypes=[ctypes.POINTER(Descriptor),ctypes.c_char_p,ctypes.c_uint32];append.restype=ctypes.c_int32
            v=Descriptor()
            # Release through the same allocator, without exposing any pointer to Moraine.
            libc=ctypes.CDLL(None);libc.free.argtypes=[ctypes.c_void_p];libc.free.restype=None
            try:
                for data in inputs:
                    old=ctypes.string_at(v.data,v.length) if v.length else b''
                    try:data.decode('utf-8');expected=1
                    except UnicodeDecodeError:expected=0
                    self.assertEqual(append(ctypes.byref(v),data,len(data)),expected)
                    self.assertEqual(ctypes.string_at(v.data,v.length) if v.length else b'',old+(data if expected else b''))
                rest=b'x'*(1048576-v.length)
                self.assertEqual(append(ctypes.byref(v),rest,len(rest)),1)
                self.assertEqual(v.length,1048576)
                before=(v.data,v.length,v.cap)
                self.assertEqual(append(ctypes.byref(v),b'x',1),0)
                self.assertEqual((v.data,v.length,v.cap),before)
            finally:libc.free(v.data)

    def test_forced_allocation_failure(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/'fixture.c'
            f.write_text('''#include <stdint.h>
#include <stdlib.h>
#include <string.h>
struct v {unsigned char *data; uint32_t len,cap;};
static int fail;
void *fixture_realloc(void *p,size_t n){return fail?NULL:realloc(p,n);}
int moraine_str_append(struct v*,const unsigned char*,uint32_t);
int moraine_str_append_slice(struct v*,const unsigned char*,uint32_t,uint32_t,uint32_t);
int main(void){struct v v={0};
 unsigned char x[]={0xe4,0xb8,0xad,0,0xf0,0x9f,0x98,0x80};
 if(!moraine_str_append(&v,x,8))return 1;
 unsigned char *old=v.data; fail=1;
 if(moraine_str_append(&v,x,8)||moraine_str_append_slice(&v,x,8,1,1))return 2;
 if(v.data!=old||v.len!=8||v.cap!=8||memcmp(v.data,x,8))return 3;
 free(v.data);return 0;}
''');self.command('cc','-Drealloc=fixture_realloc','-c',ROOT/'stdlib/vector.c','-o',p/'runtime.o');self.command('cc',f,p/'runtime.o','-o',p/'run');self.command(p/'run')

    def test_unicode_cli_reference_and_capability(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)/'demo';shutil.copytree(ROOT/'examples/morstring',p)
            self.command(CLI,'project','lock','--project',p)
            self.assertIn(b'4/4',self.command(CLI,'project','test','--locked','--project',p))
            binary=p/'.moraine/morstring';rng=random.Random(351);alphabet='中😀é🇨🇳abc𝄞'
            for _ in range(80):
                a=''.join(rng.choices(alphabet,k=rng.randrange(20)));b=''.join(rng.choices(alphabet,k=rng.randrange(20)));combined=a+b
                start=rng.randrange(len(combined)+1);n=rng.randrange(len(combined)-start+1)
                expected=f'{combined}\n{combined[start:start+n]}\nbytes={len(combined.encode())} scalars={len(combined)}\n'.encode()
                self.assertEqual(self.command(binary,a,b,start,n),expected)
            bad=subprocess.run([bytes(binary),b'\xc0\x80',b'',b'0',b'0'],capture_output=True,timeout=5)
            self.assertEqual((bad.returncode,bad.stdout),(3,b''))
            config=json.loads((p/'moraine.json').read_text());config['capabilities'].remove('heap');(p/'moraine.json').write_text(json.dumps(config))
            self.assertIn(b'"missing": ["heap"]',self.command(CLI,'project','capabilities','--project',p));self.command(CLI,'project','check','--project',p,code=1)
