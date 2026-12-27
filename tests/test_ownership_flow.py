"""Conservative continuing-branch ownership joins, native resource accounting and Chinese mapping."""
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
FIXTURE=ROOT/'examples/ownership-flow'

class OwnershipFlowTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0):
        run=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=45)
        self.assertEqual(run.returncode,code,run.stderr.decode(errors='replace'))
        self.assertNotIn(b'Traceback',run.stderr);return run
    def test_package_native_consumer_and_stable_contracts(self):
        archive=self.root/'routing.morpkg'
        self.cmd(CLI,'package','pack','--project',FIXTURE/'routing','-o',archive)
        report=json.loads(self.cmd(CLI,'package','interface',archive).stdout)
        self.assertEqual(report['interface_sha256'],'d08df500de93560d696ab97b9fa4d6890f7a2f7e38b3e0c9512278fec46bc16d')
        self.assertEqual(report['interface']['capabilities'],{'declared':['heap'],'required':['heap']})
        # All previous scalar, string and vector public signatures stay identical.
        for source,digest in [('package-interface/baseline','2398c8b0adbfdab589750bfadadf0ab74d15c6db6e86dc91dce4866be2aa4cd9'),
                ('owned-result/text','34d9ac045087cf6406dd94a094011fceaa47654cdfe048cf5773aa31b3383600'),
                ('vector-result/series','3cd8f29aa020731802af33ad9f2713a13a47f7a91fd30063edaad56b78836d3a')]:
            old=self.root/(source.split('/')[-1]+'.morpkg')
            self.cmd(CLI,'package','pack','--project',ROOT/'examples'/source,'-o',old)
            self.assertEqual(json.loads(self.cmd(CLI,'package','interface',old).stdout)['interface_sha256'],digest)
        app=self.root/'app';shutil.copytree(FIXTURE/'app',app)
        self.cmd(CLI,'package','install','--project',app,'--alias','routing',archive)
        self.cmd(CLI,'project','lock','--project',app)
        self.assertEqual(self.cmd(CLI,'project','run','--locked','--project',app).stdout,b'measured=5\ndiscarded=0\nerror=2\n')
        self.assertIn(b'1/1',self.cmd(CLI,'project','test','--locked','--project',app).stdout)
        lock=(app/'moraine.lock').read_bytes()
        cfg=json.loads((app/'moraine.json').read_text());cfg['capabilities'].remove('heap')
        (app/'moraine.json').write_text(json.dumps(cfg))
        self.assertIn(b'"missing": ["heap"]',self.cmd(CLI,'project','capabilities','--project',app).stdout)
        self.cmd(CLI,'project','check','--project',app,code=1)
        self.assertEqual((app/'moraine.lock').read_bytes(),lock)
    def test_join_rejections_and_barriers(self):
        f=self.root/'bad.mor'
        prefix='''fn take(r:outcome<vec_u8,u8>)->u32{return 1u32;}
fn make()->outcome<vec_u8,u8>{using v=vec_u8();return ok::<vec_u8,u8>(move v);}
'''
        bad=[
          ('if true{free a;}','inconsistent ownership'),
          ('if true{using b=move a;}else{}','inconsistent ownership'),
          ('if true{if true{free a;}else{free a;}}','inconsistent ownership'),
          ('if true{free a;}else{using b=move a;}free a;','consumed'),
          ('if true{free a;}else{free a;}let n:u32=len(a);','freed'),
          ('if true{using b=move a;free a;}else{free a;}','moved'),
          ('if true{while true{free a;}}else{free a;}','block that declared'),
          ('while true{if true{free a;}else{free a;}}','block that declared'),
          ('unsafe{if true{free a;}else{free a;}}','block that declared'),
          ('match ok(1){ok(n){if true{free a;}else{free a;}}err(e){}}','block that declared'),
          ('using r=make();if true{match move r{ok(v){}err(e){}}}else{}','inconsistent ownership'),
          ('using r=make();while take(move r)>0u32{}','repeated loop condition'),
          ('using r=make();if true{let x:u32=take(move r);}else{}','inconsistent ownership'),
          ('using r=make();if true{let x:u32=take(move r);}else{free r;}free r;','consumed'),
        ]
        for body,message in bad:
            with self.subTest(body=body):
                f.write_text(prefix+'export fn main()->i32{using a=alloc_u8(4u32);'+body+'return 0;}')
                self.assertIn(message,self.cmd(CLI,'check',f,code=1).stderr.decode())
    def test_chinese_source_map_formatter_and_lsp(self):
        zh=self.root/'flow.zh';shutil.copyfile(FIXTURE/'flow.zh',zh)
        self.assertEqual(self.cmd(CLI,'zh','run',zh).stdout,'成功路径保留资源\n失败路径释放资源\n'.encode())
        native=self.root/'flow.mor';native.write_bytes(self.cmd(CLI,'zh','transpile',zh).stdout)
        self.cmd(CLI,'fmt',native);before=native.read_bytes();self.cmd(CLI,'fmt',native);self.assertEqual(native.read_bytes(),before)
        self.cmd(CLI,'check',native)
        zh.write_text('''函数 主() 返回 整数
    设 数据: 字节向量 = 字节向量()
    若 真
        设 值: 结果<字节向量, 字节> = 成功<字节向量, 字节>(移动 数据)
    返回 0
''')
        error=self.cmd(CLI,'zh','check',zh,code=1).stderr.decode()
        self.assertIn('flow.zh:3:',error);self.assertIn('inconsistent ownership',error);self.assertIn('数据',error)
        client=Client(self.root);self.addCleanup(client.stop);client.init(self.root)
        code='export fn main()->i32{using a=vec_u8();if true{free a;}return 0;}'
        client.open(native,code)
        self.assertTrue(any('inconsistent ownership' in d['message'] for d in client.diag(native,1)))
        self.assertIn('continuing paths',json.dumps(client.ask('hover',native,p(code,'free',1))['result']))
        self.assertFalse(client.marker.exists())
    def test_actual_allocator_failure_and_branch_lifetimes(self):
        source=self.root/'check.mor'
        source.write_text('''owned struct All { a:alloc_u8, b:vec_u8, c:vec_i32, d:vec_u32, e:string_utf8, f:map_u32_u32, g:map_utf8_u32 }
export fn record_case(flag:i32)->i32 {
    using a=alloc_u8(8u32); if !buffer_ok(a){return 10;}
    using b=vec_u8(); if !vec_push(b,1u8){return 10;}
    using c=vec_i32(); if !vec_push(c,-1i32){return 10;}
    using d=vec_u32(); if !vec_push(d,1u32){return 10;}
    using e=string_utf8(); if !str_append(e,"text"){return 10;}
    using f=map_u32_u32(); if !map_put(f,1u32,2u32){return 10;}
    using g=map_utf8_u32(); if !map_put(g,"key",3u32){return 10;}
    using all=All(move a,move b,move c,move d,move e,move f,move g);
    if flag==0 {free all;}
    else {
        if flag==1 {using moved=move all;}
        else {free all;}
    }
    return 0;
}
export fn terminal(flag:i32)->i32 {
    using a=alloc_u8(4u32); if !buffer_ok(a){return 10;}
    if flag==1 {free a;return 1;}
    a[0u32]=2u8;
    return widen_i32(a[0u32]);
}
fn make(flag:bool)->outcome<vec_u8,u8> {
    using v=vec_u8();
    if !vec_push(v,8u8){return err::<vec_u8,u8>(3u8);}
    if flag{return ok::<vec_u8,u8>(move v);}
    return err::<vec_u8,u8>(2u8);
}
export fn result_case(flag:i32)->i32 {
    using value=make(flag!=2);
    var result:i32=0;
    if flag==1 {free value;}
    else {match move value {ok(v){result=widen_i32(v[0u32]);}err(e){result=widen_i32(e);}}}
    return result;
}
export fn preserve(flag:i32)->i32 {
    using v=vec_i32();
    if flag==0 {if !vec_push(v,5){return 10;}}
    else {if !vec_push(v,7){return 10;}}
    return v[0u32];
}
export fn loop_case()->i32 {
    var i:i32=0;
    while i<4 {
        using v=vec_u32();if !vec_push(v,1u32){return 10;}
        if i%2==0 {free v;}else{using other=move v;}
        i=i+1;
    }
    return 0;
}
export fn continuing_consumed(flag:i32)->i32 {
    using a=alloc_u8(1u32);if !buffer_ok(a){return 10;}
    if flag==0 {free a;}else{return 2;}
    return 1;
}
fn count_and_drop(r:outcome<vec_u8,u8>)->u32 {
    match move r{ok(v){return len(v);}err(e){return 0u32;}}
}
export fn condition_once()->i32 {
    using value=make(true);
    if count_and_drop(move value)==1u32{return 0;}
    return 1;
}
export fn both_terminal(flag:i32)->i32 {
    using a=alloc_u8(1u32);if !buffer_ok(a){return 10;}
    if flag==0 {free a;return 1;}else{return 2;}
}
''')
        ir=self.cmd(CLI,'ir',source).stdout.decode()
        for name in ('calloc','free'):ir=ir.replace('@'+name+'(','@fixture_'+name+'(')
        llvm=self.root/'module.ll';llvm.write_text(ir);obj=self.root/'module.o'
        if os.environ.get('MORAINE_LLVM_LIBRARY'):
            sys.path.insert(0,str(ROOT));from moraine_llvm import emit_object
            emit_object(os.environ['MORAINE_LLVM_LIBRARY'],llvm,obj,re.search(r'target triple = "([^"]+)"',ir)[1],pic=True)
        else:self.cmd('clang','-c',llvm,'-o',obj)
        runtimes=[]
        for name in ('vector.c','map.c','textmap.c'):
            obj_path=self.root/(name+'.o');self.cmd('cc','-Dmalloc=fixture_malloc','-Dcalloc=fixture_calloc','-Drealloc=fixture_realloc','-Dfree=fixture_free','-c',ROOT/'stdlib'/name,'-o',obj_path);runtimes.append(obj_path)
        harness=self.root/'harness.c';harness.write_text('''#include <stdlib.h>
#include <string.h>
static void*live[128];static size_t sizes[128];static int attempts,allocated,freed,bad,fail;
static void*track(void*p,size_t n){if(p){live[allocated]=p;sizes[allocated++]=n;}return p;}
void *fixture_malloc(size_t n){if(++attempts==fail)return NULL;return track(malloc(n),n);}
void *fixture_calloc(size_t n,size_t s){if(++attempts==fail)return NULL;return track(calloc(n,s),n*s);}
void fixture_free(void*p){if(!p)return;int i;for(i=0;i<allocated;i++)if(live[i]==p)break;
 if(i==allocated){bad=1;return;}live[i]=NULL;freed++;free(p);}
void *fixture_realloc(void*p,size_t n){if(++attempts==fail)return NULL;size_t size=0;
 if(p){int i;for(i=0;i<allocated;i++)if(live[i]==p)break;if(i==allocated){bad=1;return NULL;}size=sizes[i];}
 void*q=malloc(n);if(!q)return NULL;if(p){memcpy(q,p,size<n?size:n);fixture_free(p);}return track(q,n);}
static int empty(void){return !bad&&allocated==freed;}
static void reset(int at){attempts=allocated=freed=bad=0;fail=at;}
int record_case(int);int terminal(int);int result_case(int);int preserve(int);int loop_case(void);int both_terminal(int);int continuing_consumed(int);int condition_once(void);
int main(void){
 reset(0);if(record_case(0)||!empty()||allocated<7)return 1;int count=attempts;
 for(int mode=1;mode<=2;mode++){reset(0);if(record_case(mode)||!empty()||attempts!=count)return 2;}
 for(int i=1;i<=count;i++){reset(i);if(record_case(i%3)!=10||!empty())return 3;}
 for(int i=0;i<=1;i++){
  reset(0);if(terminal(i)!=(i?1:2)||allocated!=1||!empty())return 4;
  reset(0);if(preserve(i)!=(i?7:5)||allocated!=1||!empty())return 5;
  reset(0);if(both_terminal(i)!=(i?2:1)||allocated!=1||!empty())return 6;
  reset(0);if(continuing_consumed(i)!=(i?2:1)||allocated!=1||!empty())return 11;
 }
 for(int i=0;i<=2;i++){reset(0);if(result_case(i)!=(i==0?8:i==1?0:2)||allocated!=1||!empty())return 7;}
 reset(1);if(result_case(0)!=3||allocated||!empty())return 8;
 reset(0);if(loop_case()!=0||allocated!=4||!empty())return 9;
 reset(3);if(loop_case()!=10||allocated!=2||!empty())return 10;
 reset(0);if(condition_once()||allocated!=1||!empty())return 12;
 return 0;
}''')
        binary=self.root/'harness';self.cmd('cc',harness,obj,*runtimes,'-o',binary);self.cmd(binary)
