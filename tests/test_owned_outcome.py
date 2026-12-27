"""Native affine UTF-8 result transfers, cleanup, diagnostics, package contracts."""
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from test_lsp import Client,p
ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'
FIXTURE=ROOT/'examples/owned-result'

class OwnedOutcomeTests(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory();self.addCleanup(work.cleanup)
        self.root=pathlib.Path(work.name).resolve()
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=45)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'))
        self.assertNotIn(b'Traceback',r.stderr)
        return r
    def test_real_package_native_interface_and_capabilities(self):
        archive=self.root/'text.morpkg'
        self.cmd(CLI,'package','pack','--project',FIXTURE/'text','-o',archive)
        report=json.loads(self.cmd(CLI,'package','interface',archive).stdout)
        self.assertEqual(report['interface_sha256'],'34d9ac045087cf6406dd94a094011fceaa47654cdfe048cf5773aa31b3383600')
        self.assertEqual(report['interface']['capabilities'],{'declared':['heap'],'required':['heap']})
        self.assertEqual(report['interface']['functions'][0]['instances'][0]['return'],'outcome<string_utf8,u8>')
        # Previous scalar package interface hash must remain stable.
        old=self.root/'old.morpkg'
        self.cmd(CLI,'package','pack','--project',ROOT/'examples/package-interface/baseline','-o',old)
        self.assertEqual(json.loads(self.cmd(CLI,'package','interface',old).stdout)['interface_sha256'],
                         '2398c8b0adbfdab589750bfadadf0ab74d15c6db6e86dc91dce4866be2aa4cd9')
        app=self.root/'app';shutil.copytree(FIXTURE/'app',app)
        self.cmd(CLI,'package','install','--project',app,'--alias','text',archive)
        self.cmd(CLI,'project','lock','--project',app)
        self.assertIn(b'1/1',self.cmd(CLI,'project','test','--locked','--project',app).stdout)
        self.assertEqual(self.cmd(CLI,'project','run','--locked','--project',app).stdout,'中文😀é\nscalars=5\nerror=1\n'.encode())
        manifest=app/'moraine.json';cfg=json.loads(manifest.read_text());cfg['capabilities'].remove('heap');manifest.write_text(json.dumps(cfg))
        self.assertIn(b'"missing": ["heap"]',self.cmd(CLI,'project','capabilities','--project',app).stdout)
        self.cmd(CLI,'project','check','--project',app,code=1)
    def test_static_rejections(self):
        f=self.root/'bad.mor'
        prefix='fn make()->outcome<string_utf8,u8>{using s=string_utf8();return ok::<string_utf8,u8>(move s);}\n'
        invalid=[
          ('using r=make(); let q:outcome<string_utf8,u8> = r;','requires using'),
          ('using r=make(); using q=move r; free r;','moved'),
          ('using r=make(); free r; free r;','freed'),
          ('using r=make(); match r{ok(s){}err(e){}}','cannot be copied'),
          ('using r=make(); match move r{ok(s){}}','expected'),
          ('using r=make(); match move r{ok(s){}err(e){}} free r;','moved'),
          ('using r=make(); if true{free r;}','inconsistent ownership'),
          ('using r=make(); let n:u32=len(r);','not a buffer'),
          ('using r=make(); consume(r);','explicit move'),
          ('using r=make(); consume(move r); consume(move r);','moved'),
          ('using r=make(); while score(move r)>0u32{}','repeated loop condition'),
          ('using r=make(); while combine(0u32,score(move r))>0u32{}','repeated loop condition'),
          ('using r=make(); let v:u32=combine(score(move r),score(move r));','moved'),
          ('using r=make(); if score(move r)>0u32{} free r;','moved'),
          ('using r=make(); if true{let v:u32=score(move r);}','inconsistent ownership'),
          ('using s=string_utf8(); using r=ok::<string_utf8,u8>(s);','explicit move'),
          ('using a=vec_u8(); using r=ok::<string_utf8,u8>(move a);','requires string_utf8'),
          ('using r=err::<string_utf8,u8>(1u32);','expected u8'),
          ('using r:outcome<string_utf8,u8> = string_utf8();','expected outcome'),
          ('using r=make(); bad(borrow r);','borrow requires'),
          ('using r=make(); defer consume(move r);','defer cannot consume'),
          ('make();','require using'),
        ]
        prefix+='fn consume(r:outcome<string_utf8,u8>)->unit{} fn bad(s:borrow [u8])->unit{} fn score(r:outcome<string_utf8,u8>)->u32{return 1u32;} fn combine(a:u32,b:u32)->u32{return a+b;} '
        for body,msg in invalid:
            with self.subTest(body=body):
                f.write_text(prefix+'export fn main()->i32{'+body+'return 0;}')
                self.assertIn(msg,self.cmd(CLI,'check',f,code=1).stderr.decode())
        for text,msg in [
            ('export fn make()->outcome<string_utf8,u8>{return err::<string_utf8,u8>(1u8);}','C ABI'),
            ('struct X {v:outcome<string_utf8,u8>}','struct fields'),
            ('fn f(r:outcome<string_utf8,u32>)->unit{}','scalar'),
            ('fn f(r:outcome<string_utf8,u8>,x:borrow [u8])->unit{}','borrowed parameters'),
        ]:
            f.write_text(text);self.assertIn(msg,self.cmd(CLI,'check',f,code=1).stderr.decode())
        f.write_text(prefix+'export fn main()->i32{return 0;}')
        self.assertIn(b'forbids heap',self.cmd(CLI,'check',f,'--profile','core',code=1).stderr)
    def test_chinese_and_formatter_lsp(self):
        zh=self.root/'flow.zh';shutil.copyfile(FIXTURE/'flow.zh',zh)
        self.assertEqual(self.cmd(CLI,'zh','run',zh).stdout,'中文😀é\n'.encode())
        lowered=self.cmd(CLI,'zh','transpile',zh).stdout
        f=self.root/'actual.mor';f.write_bytes(lowered)
        self.cmd(CLI,'fmt',f);before=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(f.read_bytes(),before)
        self.cmd(CLI,'check',f)
        zh.write_text(zh.read_text().replace('匹配 移动 下一项','匹配 移动 结果值'))
        diag=self.cmd(CLI,'zh','check',zh,code=1).stderr.decode()
        self.assertIn('flow.zh:7:',diag);self.assertIn('moved',diag)
        client=Client(self.root);self.addCleanup(client.stop);client.init(self.root)
        code='fn make()->outcome<string_utf8,u8>{return err::<string_utf8,u8>(1u8);} export fn main()->i32{using r=make(); using q=move r;free r;return 0;}'
        client.open(f,code)
        self.assertTrue(any('moved' in d['message'] for d in client.diag(f,1)))
        hover=client.ask('hover',f,p(code,'outcome',1))['result']
        self.assertIn('affine',json.dumps(hover))
        self.assertFalse(client.marker.exists())
    def test_allocator_fault_cleanup_and_native_transfer(self):
        f=self.root/'alloc.mor'
        f.write_text('''fn make(mode:i32)->outcome<string_utf8,u8>{
 using text=string_utf8();
 if !str_append(text,"中文😀"){return err::<string_utf8,u8>(3u8);}
 if mode==1{return err::<string_utf8,u8>(2u8);}
 return ok::<string_utf8,u8>(move text);
}
fn relay(r:outcome<string_utf8,u8>)->outcome<string_utf8,u8>{return move r;}
fn rewrap(r:outcome<string_utf8,u8>)->outcome<string_utf8,u8>{
 match move r {ok(s){return ok::<string_utf8,u8>(move s);}err(e){return err::<string_utf8,u8>(e);}}
}
fn consume(r:outcome<string_utf8,u8>)->i32{match move r{ok(t){if len(t)==10u32{return 0;}return 9;}err(e){return widen_i32(e);}}}
export fn scenario(mode:i32)->i32{
 using r=make(mode);
 using q=relay(move r);
 using result=rewrap(move q);
 if mode==4{return 0;}
 if mode==5{using local=make(0);free local;return 0;}
 return consume(move result);
}
export fn repeated()->i32{
 var i:i32=0;
 while i<9{
 using r=make(0);match move r{ok(t){}err(e){return 3;}}
 i=i+1;
 }
 return 0;
}
''')
        ir=self.cmd(CLI,'ir',f).stdout.decode().replace('@free(', '@fixture_free(')
        llvm=self.root/'module.ll';llvm.write_text(ir);obj=self.root/'module.o'
        if os.environ.get('MORAINE_LLVM_LIBRARY'):
            sys.path.insert(0,str(ROOT))
            from moraine_llvm import emit_object
            emit_object(os.environ['MORAINE_LLVM_LIBRARY'],llvm,obj,re.search(r'target triple = "([^"]+)"',ir)[1],pic=True)
        else:self.cmd('clang','-c',llvm,'-o',obj)
        runtime=self.root/'vector.o'
        self.cmd('cc','-Drealloc=fixture_realloc','-Dfree=fixture_free','-c',ROOT/'stdlib/vector.c','-o',runtime)
        harness=self.root/'harness.c'
        harness.write_text('''#include <stdlib.h>
static void *live[64]; static int n,freed,bad,fail;
void *fixture_realloc(void*p,size_t size){
 if(fail){return NULL;} if(p){bad=1;return NULL;}
 void*q=malloc(size);if(q)live[n++]=q;return q;
}
void fixture_free(void*p){
 if(!p){bad=1;return;}int i;for(i=0;i<n;i++)if(live[i]==p)break;
 if(i==n){bad=1;return;}live[i]=NULL;freed++;free(p);
}
int scenario(int);int repeated(void);
int main(void){
 if(scenario(0)!=0||n!=1||freed!=1||bad)return 1;
 if(scenario(1)!=2||n!=2||freed!=2||bad)return 2;
 if(scenario(4)!=0||n!=3||freed!=3||bad)return 3;
 if(scenario(5)!=0||n!=5||freed!=5||bad)return 4;
 if(repeated()!=0||n!=14||freed!=14||bad)return 5;
 fail=1;if(scenario(0)!=3||n!=14||freed!=14||bad)return 6;
 return 0;
}
''')
        binary=self.root/'harness';self.cmd('cc',harness,obj,runtime,'-o',binary);self.cmd(binary)
