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

class TextMapTests(unittest.TestCase):
    def command(self,*args,code=0):
        r=subprocess.run([str(x) for x in args],capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'))
        return r.stdout

    def test_native_lifetime_exact_keys_and_invalid(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/'check.mor'
            f.write_text(r'''export fn main()->i32 {
    using m=map_utf8_u32();
    using source=string_utf8();
    if !str_append(source,"中\u0000😀") { return 1; }
    if !map_put(m,borrow source,len(source),4294967295u32) { return 2; }
    str_clear(source);
    if !str_append(source,"changed") { return 3; }
    free source;
    match map_get(m,"中\u0000😀") { ok(value) { if value!=4294967295u32 { return 4; } } err(reason) { return 5; } }
    if !map_put(m,"",0u32) { return 6; }
    if !map_put(m,"é",1u32) { return 7; }
    if !map_put(m,"é",2u32) { return 8; }
    if len(m)!=4u32 { return 9; }
    match map_get(m,"") { ok(value) { if value!=0u32 { return 10; } } err(reason) { return 11; } }
    match map_remove(m,"é") { ok(value) { if value!=1u32 { return 12; } } err(reason) { return 13; } }
    match map_get(m,"é") { ok(value) { if value!=2u32 { return 14; } } err(reason) { return 15; } }
    using bytes=vec_u8();
    if !vec_push(bytes,192u8) { return 16; }
    if map_put(m,borrow bytes,1u32,0u32) { return 17; }
    match map_get(m,borrow bytes,1u32) { ok(value) { return 18; } err(reason) { if reason!=2u8 { return 19; } } }
    match map_remove(m,borrow bytes,4294967295u32) { ok(value) { return 20; } err(reason) { if reason!=2u8 { return 21; } } }
    if len(m)!=3u32 { return 22; }
    using moved=move m;
    match map_get(moved,"é") { ok(value) { return 23; } err(reason) { if reason!=1u8 { return 24; } } }
    map_clear(moved);
    if len(moved)!=0u32 { return 25; }
    if !map_put(moved,"new",0u32) { return 26; }
    free moved;
    return 0;
}''');self.command(CLI,'build',f,'-o',p/'run');self.command(p/'run')

    def test_map_ownership_and_alias_errors(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/'check.mor'
            prefix='fn read(bytes:borrow [u8])->unit{} fn mutate(bytes:borrow mut [u8])->unit{} '
            cases=['using m=map_utf8_u32(); let added:bool=map_put(m,1u32,2u32);',
                   'using m=map_utf8_u32(); let added:bool=map_put(m,"x",2);',
                   'using m=map_utf8_u32(); read(borrow m);',
                   'using m=map_utf8_u32(); mutate(borrow mut m);',
                   'using m=map_utf8_u32(); let x:u8=m[0u32];',
                   'using m=map_utf8_u32(); using n=move m; let x:bool=map_put(m,"x",0u32);',
                   'using m=map_utf8_u32(); free m; map_clear(m);',
                   'using m=map_utf8_u32(); using key=vec_u32(); let x:bool=map_put(m,borrow key,0u32,0u32);',
                   'using m=map_utf8_u32(); using key=vec_u8(); let x:bool=map_put(m,borrow key,0u32,len(m));']
            for body in cases:
                f.write_text(prefix+'export fn main()->i32 {'+body+' return 0;}');self.command(CLI,'check',f,code=1)
            f.write_text('export fn main()->i32 { using m=map_utf8_u32(); return 0; }');self.command(CLI,'check',f,'--profile','core',code=1)

    def test_runtime_reference_collision_key_copy_and_limits(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);lib=p/'map.so'
            self.command('cc','-dynamiclib' if sys.platform=='darwin' else '-shared','-fPIC',ROOT/'stdlib/textmap.c',ROOT/'stdlib/vector.c','-o',lib)
            native=ctypes.CDLL(str(lib))
            class M(ctypes.Structure):_fields_=[('data',ctypes.c_void_p),('length',ctypes.c_uint32),('cap',ctypes.c_uint32),('used',ctypes.c_uint32),('keybytes',ctypes.c_uint32)]
            P=ctypes.POINTER(M);B=ctypes.c_char_p;U=ctypes.c_uint32;O=ctypes.POINTER(U)
            put=native.moraine_textmap_put;put.argtypes=[P,B,U,U];put.restype=ctypes.c_int32
            get=native.moraine_textmap_get;get.argtypes=[P,B,U,O];get.restype=ctypes.c_int32
            remove=native.moraine_textmap_remove;remove.argtypes=[P,B,U,O];remove.restype=ctypes.c_int32
            clear=native.moraine_textmap_clear;clear.argtypes=[P];drop=native.moraine_textmap_drop;drop.argtypes=[P]
            m=M();model={};out=U();rng=random.Random(37)
            def insert(key,value):self.assertEqual(put(ctypes.byref(m),key,len(key),value),1);model[key]=value
            def verify(key):
                out.value=123;self.assertEqual(get(ctypes.byref(m),key,len(key),ctypes.byref(out)),int(key in model));self.assertEqual(out.value,model.get(key,123))
            try:
                # Known distinct full FNV-1a collision; equality must compare bytes.
                insert(b'costarring',1);insert(b'liquid',2);verify(b'costarring');verify(b'liquid')
                buf=ctypes.create_string_buffer('中😀'.encode());n=len('中😀'.encode())
                self.assertEqual(put(ctypes.byref(m),ctypes.cast(buf,B),n,77),1);buf[0]=b'x';model['中😀'.encode()]=77;verify('中😀'.encode())
                alphabet='中😀éé🇨🇳aZ0';keys=[b'',b'\x00',b'a\x00',b'a',b'A']+[''.join(rng.choices(alphabet,k=rng.randrange(1,10))).encode() for _ in range(2000)]
                for _ in range(15000):
                    key=rng.choice(keys);act=rng.randrange(10)
                    if act<5:insert(key,rng.randrange(2**32))
                    elif act<8:
                        out.value=123;self.assertEqual(remove(ctypes.byref(m),key,len(key),ctypes.byref(out)),int(key in model));self.assertEqual(out.value,model.pop(key,123))
                    else:verify(key)
                    self.assertEqual(m.length,len(model));self.assertLessEqual(m.length,m.cap//2)
                self.assertEqual(m.keybytes,sum(map(len,model)))
                for key in model:verify(key)
                for key in [b'\xc0\x80',b'\xed\xa0\x80',b'\xf4\x90\x80\x80',b'\xe2\x82',b'x'*4097]:
                    before=(m.data,m.length,m.cap,m.used,m.keybytes)
                    self.assertEqual(put(ctypes.byref(m),key,len(key),0),-1);self.assertEqual(get(ctypes.byref(m),key,len(key),ctypes.byref(out)),-1);self.assertEqual(remove(ctypes.byref(m),key,len(key),ctypes.byref(out)),-1);self.assertEqual((m.data,m.length,m.cap,m.used,m.keybytes),before)
                clear(ctypes.byref(m));model.clear()
                for i in range(256):insert(f'{i:04d}'.encode()+b'x'*4092,i)
                self.assertEqual(m.keybytes,1048576)
                self.assertEqual(put(ctypes.byref(m),b'extra',5,1),0)
                key=b'0000'+b'x'*4092;insert(key,0xffffffff);verify(key)
                self.assertEqual(remove(ctypes.byref(m),key,len(key),ctypes.byref(out)),1);self.assertEqual(out.value,0xffffffff)
                self.assertEqual(put(ctypes.byref(m),b'extra',5,1),1)
                clear(ctypes.byref(m));model.clear()
                for i in range(8192):insert(str(i).encode(),i)
                self.assertEqual((m.length,m.cap),(8192,16384));self.assertEqual(put(ctypes.byref(m),b'extra',5,1),0)
                for key in model:verify(key)
            finally:drop(ctypes.byref(m))
            self.assertEqual((m.data,m.length,m.cap,m.used,m.keybytes),(None,0,0,0,0))

    def test_allocation_failure_and_release(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/'probe.c'
            f.write_text('''#include <stdint.h>
#include <stdlib.h>
#include <string.h>
struct e {unsigned char *key;uint32_t size,hash,value,state;};struct m{struct e *data;uint32_t len,cap,used,keybytes;};
static int failkey,failtable,allocations,frees;
void *fixture_malloc(size_t n){if(failkey)return NULL;void*p=malloc(n);if(p)allocations++;return p;}
void *fixture_calloc(size_t n,size_t s){if(failtable)return NULL;void*p=calloc(n,s);if(p)allocations++;return p;}
void fixture_free(void*p){if(p)frees++;free(p);}
int moraine_textmap_put(struct m*,const unsigned char*,uint32_t,uint32_t);int moraine_textmap_get(struct m*,const unsigned char*,uint32_t,uint32_t*);int moraine_textmap_remove(struct m*,const unsigned char*,uint32_t,uint32_t*);int moraine_textmap_drop(struct m*);
static uint32_t hash(unsigned char x){uint32_t h=(2166136261U^x)*16777619U;return h^(h>>16);}
int main(void){struct m m={0};uint32_t out;unsigned char keys[8];
 for(int i=0;i<8;i++){for(int c=33;c<127;c++)if((hash(c)&7)==(uint32_t)i){keys[i]=c;break;}}
 failkey=1;if(moraine_textmap_put(&m,keys,1,0)||m.data||allocations)return 1;
 failkey=0;failtable=1;if(moraine_textmap_put(&m,keys,1,0)||m.data||allocations!=frees)return 2;
 failtable=0;for(int i=0;i<4;i++)if(!moraine_textmap_put(&m,keys+i,1,i))return 3;
 struct e*old=m.data;struct e copy[8];memcpy(copy,old,sizeof copy);int live=allocations-frees;failtable=1;
 if(moraine_textmap_put(&m,keys+4,1,4)||m.data!=old||m.len!=4||m.keybytes!=4||memcmp(old,copy,sizeof copy)||allocations-frees!=live)return 4;
 failkey=1;if(!moraine_textmap_put(&m,keys,1,99)||!moraine_textmap_get(&m,keys,1,&out)||out!=99)return 5;
 failkey=failtable=0;
 if(!moraine_textmap_remove(&m,keys+1,1,&out)||!moraine_textmap_put(&m,keys+4,1,4))return 6;
 if(!moraine_textmap_remove(&m,keys+2,1,&out)||!moraine_textmap_put(&m,keys+5,1,5)||!moraine_textmap_remove(&m,keys+3,1,&out)||m.used!=6)return 7;
 memcpy(copy,old,sizeof copy);live=allocations-frees;failtable=1;
 if(moraine_textmap_put(&m,keys+6,1,6)||m.data!=old||m.len!=3||m.keybytes!=3||memcmp(old,copy,sizeof copy)||allocations-frees!=live)return 8;
 failtable=0;if(!moraine_textmap_put(&m,keys+6,1,6)||m.used!=4||m.cap!=8||m.len!=4)return 9;
 if(!moraine_textmap_get(&m,keys,1,&out)||out!=99)return 10;
 moraine_textmap_drop(&m);return allocations!=frees||m.data||m.keybytes||m.len;}
''')
            self.command('cc','-Dmalloc=fixture_malloc','-Dcalloc=fixture_calloc','-Dfree=fixture_free','-c',ROOT/'stdlib/textmap.c','-o',p/'map.o')
            self.command('cc',f,p/'map.o',ROOT/'stdlib/vector.c','-o',p/'fixture');self.command(p/'fixture')

    def test_native_tag_frequency_reference(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)/'demo';shutil.copytree(ROOT/'examples/mortags',p)
            self.command(CLI,'project','lock','--project',p)
            self.assertIn(b'3/3',self.command(CLI,'project','test','--locked','--project',p))
            binary=p/'.moraine/mortags';rng=random.Random(371);alphabet='中😀ééaZ\n:'
            args=[''.join(rng.choices(alphabet,k=rng.randrange(9))) for _ in range(1000)];expected={}
            for key in args:expected[key]=expected.get(key,0)+1
            self.assertEqual(self.command(binary,*args),''.join(f'{len(k.encode())}:{k}={n}\n' for k,n in expected.items()).encode())
            r=subprocess.run([bytes(binary),b'\xc0\x80'],capture_output=True,timeout=5);self.assertEqual((r.returncode,r.stdout),(3,b''))
            self.command(binary,'a'*4097,code=3)
            config=json.loads((p/'moraine.json').read_text());config['capabilities'].remove('heap');(p/'moraine.json').write_text(json.dumps(config))
            self.assertIn(b'"missing": ["heap"]',self.command(CLI,'project','capabilities','--project',p));self.command(CLI,'project','check','--project',p,code=1)
