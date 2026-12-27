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

class MapTests(unittest.TestCase):
    def command(self,*args,code=0):
        r=subprocess.run([str(x) for x in args],capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'))
        return r.stdout

    def test_native_map_operations_and_ownership(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/'check.mor'
            f.write_text('''export fn main()->i32 {
    using m=map_u32_u32();
    if len(m)!=0u32 { return 1; }
    if !map_put(m,0u32,0u32) { return 2; }
    if !map_put(m,4294967295u32,4294967295u32) { return 3; }
    if !map_put(m,0u32,7u32) { return 4; }
    if len(m)!=2u32 { return 5; }
    match map_get(m,0u32) { ok(value) { if value!=7u32 { return 6; } } err(reason) { return 7; } }
    match map_get(m,4294967295u32) { ok(value) { if value!=4294967295u32 { return 8; } } err(reason) { return 9; } }
    match map_remove(m,0u32) { ok(value) { if value!=7u32 { return 10; } } err(reason) { return 11; } }
    match map_get(m,0u32) { ok(value) { return 12; } err(reason) { if reason!=1u8 { return 13; } } }
    if !map_put(m,0u32,0u32) { return 14; }
    using moved=move m;
    match map_get(moved,0u32) { ok(value) { if value!=0u32 { return 15; } } err(reason) { return 16; } }
    map_clear(moved);
    if len(moved)!=0u32 { return 17; }
    match map_remove(moved,4294967295u32) { ok(value) { return 18; } err(reason) { if reason!=1u8 { return 19; } } }
    if !map_put(moved,0u32,4294967295u32) { return 20; }
    free moved;
    return 0;
}''')
            self.command(CLI,'build',f,'-o',p/'run');self.command(p/'run')

    def test_map_rejects_wrong_type_and_access(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/'check.mor'
            cases=['using m=map_u32_u32(); let added:bool=map_put(m,1,2u32);',
                   'using m=map_u32_u32(); let added:bool=map_put(m,1u32,2);',
                   'using m=map_u32_u32(); let x:u32=m[0u32];',
                   'using m=map_u32_u32(); m[0u32]=1u8;',
                   'using m=map_u32_u32(); read(borrow m);',
                   'using m=map_u32_u32(); write(borrow mut m);',
                   'using m=map_u32_u32(); let x:bool=vec_push(m,1u8);',
                   'using m=map_u32_u32(); let x:bool=str_append(m,"x");',
                   'using v=vec_u32(); let x:bool=map_put(v,1u32,2u32);',
                   'using m=map_u32_u32(); using n=move m; let x:u32=len(m);',
                   'using m=map_u32_u32(); free m; map_clear(m);']
            prefix='fn read(b:borrow [u8])->unit {} fn write(b:borrow mut [u8])->unit {} '
            for body in cases:
                f.write_text(prefix+'export fn main()->i32 {'+body+' return 0;}');self.command(CLI,'check',f,code=1)
            f.write_text('export fn main()->i32 { using m=map_u32_u32(); return 0; }')
            self.command(CLI,'check',f,'--profile','core',code=1)
            self.command(CLI,'obj',f,'-o',p/'out.o',code=2)

    def test_runtime_random_reference_collision_and_limit(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);lib=p/'runtime.so'
            self.command('cc','-dynamiclib' if sys.platform=='darwin' else '-shared','-fPIC',ROOT/'stdlib/map.c','-o',lib)
            native=ctypes.CDLL(str(lib))
            class Map(ctypes.Structure):_fields_=[('data',ctypes.c_void_p),('length',ctypes.c_uint32),('cap',ctypes.c_uint32),('used',ctypes.c_uint32)]
            P=ctypes.POINTER(Map);U=ctypes.c_uint32;O=ctypes.POINTER(U)
            put=native.moraine_map_put;put.argtypes=[P,U,U];put.restype=ctypes.c_int32
            get=native.moraine_map_get;get.argtypes=[P,U,O];get.restype=ctypes.c_int32
            remove=native.moraine_map_remove;remove.argtypes=[P,U,O];remove.restype=ctypes.c_int32
            clear=native.moraine_map_clear;clear.argtypes=[P];clear.restype=ctypes.c_int32
            libc=ctypes.CDLL(None);libc.free.argtypes=[ctypes.c_void_p];libc.free.restype=None
            rng=random.Random(36);m=Map();model={};out=U()
            def verify(key):
                out.value=123
                self.assertEqual(get(ctypes.byref(m),key,ctypes.byref(out)),int(key in model))
                self.assertEqual(out.value,model.get(key,123))
            def hash32(k):
                k=(k^(k>>16))*0x7feb352d & 0xffffffff
                k=(k^(k>>15))*0x846ca68b & 0xffffffff
                return k^(k>>16)
            try:
                collision=[k for k in range(2000) if hash32(k)&7==3][:4]
                for i,k in enumerate(collision):self.assertEqual(put(ctypes.byref(m),k,i),1);model[k]=i
                key=collision[0];self.assertEqual(remove(ctypes.byref(m),key,ctypes.byref(out)),1);self.assertEqual(out.value,model.pop(key))
                for k in collision:verify(k)
                for key in (0,0xffffffff):self.assertEqual(put(ctypes.byref(m),key,key),1);model[key]=key
                for _ in range(15000):
                    key=rng.choice([0,0xffffffff,rng.randrange(2000),rng.randrange(2**32)])
                    action=rng.randrange(10)
                    if action<5:
                        val=rng.randrange(2**32);self.assertEqual(put(ctypes.byref(m),key,val),1);model[key]=val
                    elif action<8:
                        out.value=123;self.assertEqual(remove(ctypes.byref(m),key,ctypes.byref(out)),int(key in model));self.assertEqual(out.value,model.pop(key,123))
                    else:verify(key)
                    self.assertEqual(m.length,len(model))
                    self.assertLessEqual(m.length,m.cap//2);self.assertLessEqual(m.used,m.cap*3//4)
                for key in model:verify(key)
                clear(ctypes.byref(m));model.clear()
                for key in range(32768):self.assertEqual(put(ctypes.byref(m),key,key),1)
                self.assertEqual((m.length,m.cap),(32768,65536))
                before=(m.data,m.length,m.cap,m.used)
                self.assertEqual(put(ctypes.byref(m),32768,1),0);self.assertEqual((m.data,m.length,m.cap,m.used),before)
                self.assertEqual(put(ctypes.byref(m),0,0xffffffff),1);self.assertEqual(get(ctypes.byref(m),0,ctypes.byref(out)),1);self.assertEqual(out.value,0xffffffff)
                self.assertEqual(remove(ctypes.byref(m),0,ctypes.byref(out)),1);self.assertEqual(put(ctypes.byref(m),32768,0),1)
                for key in range(1,32769):self.assertEqual(get(ctypes.byref(m),key,ctypes.byref(out)),1);self.assertEqual(out.value,0 if key==32768 else key)
            finally:libc.free(m.data)

    def test_growth_and_tombstone_rebuild_allocation_failure(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);source=p/'probe.c'
            source.write_text('''#include <stdint.h>
#include <stdlib.h>
#include <string.h>
struct e {uint32_t key,value,state;};struct m {struct e *data;uint32_t len,cap,used;};
static int fail,allocations,frees;
void *fixture_calloc(size_t n,size_t s){if(fail)return NULL;void *p=calloc(n,s);if(p)allocations++;return p;}
void fixture_free(void *p){if(p)frees++;free(p);}
int moraine_map_put(struct m*,uint32_t,uint32_t);int moraine_map_get(struct m*,uint32_t,uint32_t*);int moraine_map_remove(struct m*,uint32_t,uint32_t*);int moraine_map_clear(struct m*);
static uint32_t hash(uint32_t k){k^=k>>16;k*=0x7feb352dU;k^=k>>15;k*=0x846ca68bU;return k^(k>>16);}
int main(void){struct m m={0};uint32_t out;
 fail=1;if(moraine_map_put(&m,0,0)||m.data||m.len||m.cap||m.used)return 1;
 fail=0;uint32_t keys[8];for(uint32_t i=0;i<8;i++){for(uint32_t k=0;;k++)if((hash(k)&7)==i){keys[i]=k;break;}}
 for(int i=0;i<4;i++)if(!moraine_map_put(&m,keys[i],i))return 2;
 struct e *old=m.data;struct e copy[8];memcpy(copy,old,sizeof copy);fail=1;
 if(moraine_map_put(&m,keys[4],4)||m.data!=old||m.len!=4||m.cap!=8||m.used!=4||memcmp(old,copy,sizeof copy))return 3;
 if(!moraine_map_put(&m,keys[0],99)||!moraine_map_get(&m,keys[0],&out)||out!=99)return 4;
 fail=0;if(!moraine_map_remove(&m,keys[1],&out)||!moraine_map_put(&m,keys[4],4))return 5;
 if(!moraine_map_remove(&m,keys[2],&out)||!moraine_map_put(&m,keys[5],5))return 6;
 if(!moraine_map_remove(&m,keys[3],&out)||m.used!=6||m.len!=3)return 7;
 memcpy(copy,old,sizeof copy);fail=1;
 if(moraine_map_put(&m,keys[6],6)||m.data!=old||m.len!=3||m.cap!=8||m.used!=6||memcmp(old,copy,sizeof copy))return 8;
 fail=0;if(!moraine_map_put(&m,keys[6],6)||m.cap!=8||m.used!=4||m.len!=4||allocations!=2||frees!=1)return 9;
 if(!moraine_map_get(&m,keys[0],&out)||out!=99)return 10;
 fixture_free(m.data);return allocations!=frees;}
''')
            self.command('cc','-Dcalloc=fixture_calloc','-Dfree=fixture_free','-c',ROOT/'stdlib/map.c','-o',p/'runtime.o')
            self.command('cc',source,p/'runtime.o','-o',p/'fixture');self.command(p/'fixture')

    def test_count_project_reference_and_capability(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)/'demo';shutil.copytree(ROOT/'examples/morcount',p)
            self.command(CLI,'project','lock','--project',p)
            self.assertIn(b'3/3',self.command(CLI,'project','test','--locked','--project',p))
            rng=random.Random(361);values=[rng.randrange(100) for _ in range(1500)]+[0xffffffff,0xffffffff,0]
            expected={}
            for k in values:expected[k]=expected.get(k,0)+1
            self.assertEqual(self.command(p/'.moraine/morcount',*values),''.join(f'{k}:{n}\n' for k,n in expected.items()).encode())
            config=json.loads((p/'moraine.json').read_text());config['capabilities'].remove('heap');(p/'moraine.json').write_text(json.dumps(config))
            self.assertIn(b'"missing": ["heap"]',self.command(CLI,'project','capabilities','--project',p));self.command(CLI,'project','check','--project',p,code=1)
