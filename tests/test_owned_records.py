import json
import os
import pathlib
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'

class OwnedRecordTests(unittest.TestCase):
    def command(self,*args,code=0):
        r=subprocess.run([str(x) for x in args],capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'))
        return r.stdout

    def test_members_borrows_and_move_native(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/'check.mor'
            f.write_text('''owned struct Pair { first:alloc_u8, second:vec_u32 }
fn edit(a:borrow mut [u8],b:borrow mut [u32])->unit {a[0u32]=7u8;b[0u32]=4294967295u32;}
fn read(a:borrow [u8],b:borrow [u8])->i32 {if a[0u32]==b[0u32]{return 0;}return 1;}
export fn main()->i32 {
    using a=alloc_u8(2u32);using b=vec_u32();
    if !vec_push(b,0u32){return 1;}
    using pair=Pair(move a,move b);
    if !buffer_ok(pair.first){return 2;}
    edit(borrow mut pair.first,borrow mut pair.second);
    if pair.first[0u32]!=7u8{return 3;}
    if pair.second[0u32]!=4294967295u32{return 4;}
    if read(borrow pair.first,borrow pair.first)!=0{return 5;}
    pair.first[1u32]=9u8;
    pair.second[0u32]=42u32;
    if !vec_push(pair.second,99u32){return 6;}
    using moved=move pair;
    if len(moved.second)!=2u32{return 7;}
    if moved.first[1u32]!=9u8{return 8;}
    match vec_pop(moved.second){ok(v){if v!=99u32{return 9;}}err(e){return 10;}}
    free moved;
    return 0;
}''');self.command(CLI,'build',f,'-o',p/'run');self.command(p/'run')

    def test_illegal_partial_move_alias_scope_copy_and_declarations(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/'check.mor';prefix='owned struct Pair { a:alloc_u8,b:vec_u32 } fn edit(a:borrow mut [u8],b:borrow [u8])->unit{} '
            init='using a=alloc_u8(1u32);using b=vec_u32();using p=Pair(move a,move b);'
            cases=[('using a=alloc_u8(1u32);using b=vec_u32();using p=Pair(move b,move a);','expects alloc_u8'),
                   ('using a=alloc_u8(1u32);using p=Pair(move a);','one move'),
                   ('using a=alloc_u8(1u32);using p=Pair(move a,move a);','same owner twice'),
                   ('using a=alloc_u8(1u32);using b=vec_u32();if true{using p=Pair(move a,move b);}','inconsistent ownership'),
                   (init+'let n:u32=len(a);','was moved'),
                   (init+'using q=move p; let n:u32=len(p.a);','was moved'),
                   (init+'free p; let n:u32=len(p.a);','was freed'),
                   (init+'free p; free p;','was freed'),
                   (init+'free p.a;','expected'),
                   (init+'using q=move p.a;','expected'),
                   (init+'let v:Pair=p;','requires using'),
                   (init+'let n:u32=len(p);','not a buffer'),
                   (init+'let n:u32=len(p.missing);','unknown owned struct field'),
                   (init+'edit(borrow mut p.a,borrow p.a);','conflicting borrow'),
                   (init+'if true{free p;}','inconsistent ownership'),
                   (init+'let n:u32=len(p.b); using q=Pair(move p,move a);','expects alloc_u8'),
                   (init+'using q=move p; using r=move p;','was moved')]
            for body,expected in cases:
                f.write_text(prefix+'export fn main()->i32 {'+body+' return 0;}');r=subprocess.run([str(CLI),'check',str(f)],capture_output=True,text=True,timeout=5)
                self.assertEqual(r.returncode,1,(body,r.stderr));self.assertIn(expected,r.stderr,(body,r.stderr));self.assertNotIn('Traceback',r.stderr)
            for declaration in ['owned struct Empty {}','owned struct Bad{a:alloc_u8,a:vec_u32}','owned struct Nested{x:Nested}','owned struct Bad{x:ptr}']:
                f.write_text(prefix+declaration+' export fn main()->i32{return 0;}');self.command(CLI,'check',f,code=1)
            f.write_text(prefix+'export fn f(p:Pair)->unit{}');self.command(CLI,'check',f,code=1)
            f.write_text(prefix+'export fn main()->i32 {'+init+' return 0;}');self.command(CLI,'check',f,'--profile','core',code=1)

    def test_cross_module_record_transfer_and_nominal_rejections(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/'main.mor'
            library="""pub owned struct Pair { a:alloc_u8,b:vec_u32 }
pub owned struct Other { a:alloc_u8,b:vec_u32 }
pub fn make()->Pair {using a=alloc_u8(2u32);using b=vec_u32();using pair=Pair(move a,move b);return move pair;}
pub fn update(pair:Pair,early:bool)->Pair {
 if early{return move pair;}
 pair.a[1u32]=9u8;
 return move pair;
}
pub fn drop(pair:Pair)->unit {}
fn private(pair:Pair)->unit {}
"""
            (p/'resource.mor').write_text(library)
            prefix='import res "resource.mor"; export fn main()->i32 {'
            success='using a=res.make();using b=res.update(move a,false);if b.a[1u32]!=9u8{return 1;}using c=res.update(move b,true);res.drop(move c);return 0;}'
            f.write_text(prefix+success);self.command(CLI,'build',f,'-o',p/'run');self.command(p/'run')
            cases=[
                ('using a=res.make();using b=res.update(a,false);','explicit move'),
                ('using a=res.make();using b=res.update(move a,false);let n:u32=len(a.a);','was moved'),
                ('using a=res.make();if true{using b=res.update(move a,false);}','inconsistent ownership'),
                ('using a=res.make();res.drop(move a);res.drop(move a);','was moved'),
                ('using a=alloc_u8(2u32);using b=vec_u32();using o=res.Other(move a,move b);res.drop(move o);','expects'),
                ('using a=res.make();res.private(move a);','private or missing'),
                ('using a=res.make();defer res.drop(move a);','require using'),
                ('using a=res.make();let x:res.Pair=a;','requires using'),
                ('res.make();','require using'),
            ]
            for body,wanted in cases:
                f.write_text(prefix+body+'return 0;}')
                result=subprocess.run([str(CLI),'check',str(f)],capture_output=True,text=True,timeout=5)
                self.assertEqual(result.returncode,1,(body,result.stderr));self.assertIn(wanted,result.stderr)
            for suffix in ['export fn bad(p:res.Pair)->unit{}','fn bad(p:res.Pair)->res.Pair{return p;}','fn bad(p:res.Pair,b:borrow [u8])->unit{}']:
                f.write_text('import res "resource.mor"; '+suffix)
                self.command(CLI,'check',f,code=1)

    def test_real_generated_cleanup_with_fault_injection(self):
        # The real CLI's generated native IR is used. Redirect only allocator symbols
        # to a fixture, and build the existing collection runtimes with the same wrappers.
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/'check.mor';f.write_text('''owned struct All { a:alloc_u8, b:vec_u8, c:string_utf8, d:map_utf8_u32 }
fn relay(all:All,early:bool)->All {
    if early{return move all;} return move all;
}
fn consume(all:All)->unit {}
export fn scenario(mode:i32)->i32 {
    using a=alloc_u8(8u32);using b=vec_u8();using c=string_utf8();using d=map_utf8_u32();
    let vb:bool=vec_push(b,1u8);let vc:bool=str_append(c,"x");let vd:bool=map_put(d,"key",1u32);
    using all=All(move a,move b,move c,move d);
    using relayed=relay(move all,mode==1);
    if !buffer_ok(relayed.a){return 11;}
    if !vb{return 12;} if !vc{return 13;} if !vd{return 14;}
    using moved=relay(move relayed,false);
    if mode==1{return 0;}
    consume(move moved);
    return 0;
}
export fn repeated()->i32 {
    var i:i32=0;
    while i<3 {
        using a=alloc_u8(8u32);using b=vec_u8();using c=string_utf8();using d=map_utf8_u32();
        using all=All(move a,move b,move c,move d);
        if !buffer_ok(all.a){return 1;} i=i+1;
    }
    return 0;
}''')
            ir=self.command(CLI,'ir',f).decode();self.assertIn('moraine_textmap_drop',ir)
            # Preserve every compiler-emitted instruction, replacement is only allocator symbols.
            for symbol in ['calloc','free']:ir=ir.replace('@'+symbol+'(', '@fixture_'+symbol+'(')
            llvm=p/'module.ll';llvm.write_text(ir);obj=p/'module.o'
            if os.environ.get('MORAINE_LLVM_LIBRARY'):
                sys.path.insert(0,str(ROOT))
                try:
                    from moraine_llvm import emit_object
                    triple=re.search(r'target triple = "([^"]+)"',ir)[1]
                    emit_object(os.environ['MORAINE_LLVM_LIBRARY'],llvm,obj,triple,pic=True)
                finally:sys.path.pop(0)
            else:self.command('clang','-c',llvm,'-o',obj)
            runtime=[]
            for file in ['vector.c','textmap.c']:
                out=p/(file+'.o');self.command('cc','-Dmalloc=fixture_malloc','-Dcalloc=fixture_calloc','-Drealloc=fixture_realloc','-Dfree=fixture_free','-c',ROOT/'stdlib'/file,'-o',out);runtime.append(out)
            harness=p/'harness.c';harness.write_text('''#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
static void *live[64];static int attempts,allocated,released,fail_at,order[64],bad;
static void* track(void*p){if(p)live[++allocated]=p;return p;}
void *fixture_malloc(size_t n){if(++attempts==fail_at)return NULL;return track(malloc(n));}
void *fixture_calloc(size_t n,size_t s){if(++attempts==fail_at)return NULL;return track(calloc(n,s));}
void *fixture_realloc(void*p,size_t n){if(++attempts==fail_at)return NULL;if(p){bad=1;return NULL;}return track(malloc(n));}
void fixture_free(void*p){if(!p)return;int i;for(i=1;i<=allocated;i++)if(live[i]==p)break;if(i>allocated){bad=1;return;}live[i]=NULL;order[released++]=i;free(p);}
int scenario(int);int repeated(void);
static void reset(int f){attempts=allocated=released=bad=0;fail_at=f;}
static int empty(void){return !bad && allocated==released;}
int main(void){
 for(int mode=0;mode<2;mode++){reset(0);if(scenario(mode)||!empty()||allocated!=5)return 1;
 if(order[0]!=4||order[1]!=5||order[2]!=3||order[3]!=2||order[4]!=1)return 2;}
 for(int i=1;i<=5;i++){reset(i);int r=scenario(1);if(r<11||r>14||!empty())return 3;}
 reset(0);if(repeated()||!empty()||allocated!=3)return 4;
 return 0;}
''')
            self.command('cc',harness,obj,*runtime,'-o',p/'fixture');self.command(p/'fixture')

    def test_actual_batch_cli_capability_and_reference(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)/'demo';shutil.copytree(ROOT/'examples/morbatch',p);self.command(CLI,'project','lock','--project',p)
            self.assertIn(b'3/3',self.command(CLI,'project','test','--locked','--project',p));binary=p/'.moraine/morbatch'
            rng=random.Random(40);alphabet='中😀éa';args=[''.join(rng.choices(alphabet,k=rng.randrange(7))) for _ in range(100)]
            joined='|'.join(args);self.assertEqual(self.command(binary,*args),f'joined={joined}\nunique={len(set(args))} scalars={len(joined)}\n'.encode())
            r=subprocess.run([bytes(binary),b'\xc0\x80'],capture_output=True,timeout=5);self.assertEqual((r.returncode,r.stdout),(3,b''))
            c=json.loads((p/'moraine.json').read_text());c['capabilities'].remove('heap');(p/'moraine.json').write_text(json.dumps(c))
            self.assertIn(b'"missing": ["heap"]',self.command(CLI,'project','capabilities','--project',p));self.command(CLI,'project','check','--project',p,code=1)

    def test_actual_layered_pipeline_and_capabilities(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)/'pipe';shutil.copytree(ROOT/'examples/morpipe',p)
            self.command(CLI,'project','lock','--project',p)
            self.assertIn(b'3/3',self.command(CLI,'project','test','--locked','--project',p))
            binary=p/'.moraine/morpipe';rng=random.Random(41)
            args=[''.join(rng.choices('中😀éabc',k=rng.randrange(8))) for _ in range(100)]
            expected='|'.join(args)
            self.assertEqual(self.command(binary,*args),f'text={expected} scalars={len(expected)}\n'.encode())
            broken=subprocess.run([bytes(binary),b'\xed\xa0\x80'],capture_output=True,timeout=5)
            self.assertEqual((broken.returncode,broken.stdout),(3,b''))
            manifest=json.loads((p/'moraine.json').read_text());manifest['capabilities'].remove('heap')
            (p/'moraine.json').write_text(json.dumps(manifest))
            self.assertIn(b'"missing": ["heap"]',self.command(CLI,'project','capabilities','--project',p))
            self.command(CLI,'project','check','--project',p,code=1)
