"""Shared vector affine result lowering with nominal types and real allocator checks."""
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
FIXTURE=ROOT/'examples/vector-result'
OWNERS=[('vec_u8','255u8',1048576),('vec_i32','-2147483648i32',262144),('vec_u32','4294967295u32',262144)]

class VectorOutcomeTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup)
        self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=45)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'))
        self.assertNotIn(b'Traceback',r.stderr);return r
    def test_real_package_abi_types_and_compatibility(self):
        archive=self.root/'series.morpkg'
        self.cmd(CLI,'package','pack','--project',FIXTURE/'series','-o',archive)
        report=json.loads(self.cmd(CLI,'package','interface',archive).stdout)
        self.assertEqual(report['interface_sha256'],'3cd8f29aa020731802af33ad9f2713a13a47f7a91fd30063edaad56b78836d3a')
        self.assertEqual(report['interface']['capabilities'],{'declared':['heap'],'required':['heap']})
        app=self.root/'consumer';shutil.copytree(FIXTURE/'app',app)
        self.cmd(CLI,'package','install','--project',app,'--alias','series',archive)
        self.cmd(CLI,'project','lock','--project',app)
        lock=(app/'moraine.lock').read_bytes()
        self.assertEqual(self.cmd(CLI,'project','run','--locked','--project',app).stdout,
            b'bytes=3\nsigned=-2147483648,2147483647\nunsigned=0,4294967295\nerror=1\n')
        self.assertIn(b'1/1',self.cmd(CLI,'project','test','--locked','--project',app).stdout)
        # Same descriptor size is not identical source contract.
        changed=self.root/'changed';shutil.copytree(FIXTURE/'series',changed)
        cfg=json.loads((changed/'moraine.json').read_text());cfg['package_version']='2.0.0'
        (changed/'moraine.json').write_text(json.dumps(cfg))
        source=changed/'series.mor'
        source.write_text(source.read_text().replace('pub fn relay(value: outcome<vec_u8, u8>) -> outcome<vec_u8, u8>',
                                                   'pub fn relay(value: outcome<vec_u32, u8>) -> outcome<vec_u32, u8>'))
        bad=self.root/'changed.morpkg';self.cmd(CLI,'package','pack','--project',changed,'-o',bad)
        diff=json.loads(self.cmd(CLI,'package','compare',archive,bad,code=3).stdout)
        self.assertIn('changed-signature',{x['kind'] for x in diff['breaking']})
        self.assertEqual((app/'moraine.lock').read_bytes(),lock)
        cfg=json.loads((app/'moraine.json').read_text());cfg['capabilities'].remove('heap');(app/'moraine.json').write_text(json.dumps(cfg))
        self.assertIn(b'"missing": ["heap"]',self.cmd(CLI,'project','capabilities','--project',app).stdout)
        self.cmd(CLI,'project','check','--project',app,code=1)
    def test_exact_nominal_and_control_flow_rejections(self):
        source=self.root/'bad.mor'
        for owner,literal,_ in OWNERS:
            other='vec_u32' if owner!='vec_u32' else 'vec_i32'
            prefix=f"""fn create()->outcome<{owner},u8>{{using v={owner}();return ok::<{owner},u8>(move v);}}
fn consume(v:outcome<{owner},u8>)->u32{{return 1u32;}}
fn wrong(v:outcome<{other},u8>)->u32{{return 1u32;}}
fn pair(a:u32,b:u32)->u32{{return a+b;}}
"""
            cases=[
              (f'using r:outcome<{other},u8> = create();','expected outcome'),
              (f'using r=create();using x:outcome<{other},u8> = move r;','expected outcome'),
              (f'using v={other}();using r=ok::<{owner},u8>(move v);','requires '+owner),
              ('using r=create();let q:u32=wrong(move r);','expected owned outcome'),
              ('using r=create();match move r{ok(v){}err(e){}} free r;','moved'),
              ('using r=create();while consume(move r)>0u32{}','repeated loop condition'),
              ('using r=create();while pair(0u32,consume(move r))>0u32{}','repeated loop condition'),
              ('using r=create();let q:u32=pair(consume(move r),consume(move r));','moved'),
              ('using r=create();if true{let q:u32=consume(move r);}','inconsistent ownership'),
              ('using r=create();match move r{ok(v){}}','expected'),
              ('using r=create();free r;free r;','freed'),
              (f'using r=create();let q:outcome<{owner},u8> = r;','requires using'),
            ]
            for body,msg in cases:
                with self.subTest(owner=owner,body=body):
                    source.write_text(prefix+'export fn main()->i32{'+body+'return 0;}')
                    self.assertIn(msg,self.cmd(CLI,'check',source,code=1).stderr.decode())
            source.write_text(prefix+f'fn wrong_return()->outcome<{other},u8>{{using r=create();return move r;}}')
            self.assertIn(b'expected outcome',self.cmd(CLI,'check',source,code=1).stderr)
        for ty in ('outcome<alloc_u8,u8>','outcome<map_utf8_u32,u8>','outcome<vec_u8,u32>','outcome<vec_u8,vec_u8>'):
            source.write_text(f'fn no(value:{ty})->unit{{}}')
            self.assertIn(b'scalar',self.cmd(CLI,'check',source,code=1).stderr)
    def test_chinese_vector_mapping_lsp_and_formatter(self):
        zh=self.root/'flow.zh';shutil.copyfile(FIXTURE/'flow.zh',zh)
        self.assertEqual(self.cmd(CLI,'zh','run',zh).stdout,'向量包含两个元素\n'.encode())
        for cn,lit in [('整数向量','-2147483648i32'),('无符号整数向量','4294967295u32')]:
            zh.write_text((FIXTURE/'flow.zh').read_text().replace('字节向量',cn).replace('5u8',lit).replace('9u8',lit))
            self.assertEqual(self.cmd(CLI,'zh','run',zh).stdout,'向量包含两个元素\n'.encode())
        zh.write_text((FIXTURE/'flow.zh').read_text().replace('5u8','5u32'))
        err=self.cmd(CLI,'zh','check',zh,code=1).stderr.decode()
        self.assertIn('flow.zh:3:',err);self.assertIn('expected u8',err)
        zh.write_text((FIXTURE/'flow.zh').read_text().replace('元素数(数据)','字节数(数据)'))
        self.assertIn('字节数需要',self.cmd(CLI,'zh','check',zh,code=1).stderr.decode())
        zh.write_text((FIXTURE/'flow.zh').read_text())
        native=self.root/'flow.mor';native.write_bytes(self.cmd(CLI,'zh','transpile',zh).stdout)
        self.cmd(CLI,'fmt',native);before=native.read_bytes();self.cmd(CLI,'fmt',native);self.assertEqual(native.read_bytes(),before)
        self.cmd(CLI,'check',native)
        client=Client(self.root);self.addCleanup(client.stop);client.init(self.root)
        text='fn make()->outcome<vec_u32,u8>{return err::<vec_u32,u8>(0u8);} export fn main()->i32{using value:outcome<vec_i32,u8> = make();return 0;}'
        client.open(native,text)
        self.assertTrue(any('expected outcome<vec_i32,u8>' in d['message'] for d in client.diag(native,1)))
        self.assertIn('vec_u32',json.dumps(client.ask('hover',native,p(text,'outcome',1))['result']))
        self.assertFalse(client.marker.exists())
    def test_native_allocation_faults_and_capacity(self):
        source=self.root/'alloc.mor';parts=[]
        for name,value,limit in OWNERS:
            typ=f'outcome<{name},u8>'
            parts.append(f'''
fn make_{name}(mode:i32)->{typ}{{
    if mode==0{{using empty={name}();return ok::<{name},u8>(move empty);}}
    if mode==6{{return err::<{name},u8>(0u8);}}
    using v={name}();
    if mode==4{{if !vec_reserve(v,{limit+1}u32){{return err::<{name},u8>(4u8);}} return err::<{name},u8>(99u8);}}
    if mode==3{{if !vec_reserve(v,{limit}u32){{return err::<{name},u8>(3u8);}}}}
    var at:u32=0u32;
    while at<9u32{{if !vec_push(v,{value}){{return err::<{name},u8>(3u8);}} at=at+1u32;}}
    if mode==2{{return err::<{name},u8>(2u8);}}
    return ok::<{name},u8>(move v);
}}
fn rewrap_{name}(r:{typ})->{typ}{{
    match move r{{ok(v){{return ok::<{name},u8>(move v);}}err(e){{return err::<{name},u8>(e);}}}}
}}
export fn case_{name}(mode:i32)->i32{{
    using r=make_{name}(mode);
    using q=rewrap_{name}(move r);
    if mode==5{{return 0;}}
    match move q{{ok(v){{
        if mode==0{{if len(v)==0u32{{return 0;}}return 90;}}
        if len(v)!=9u32{{return 91;}}
        if mode==3{{if vec_capacity(v)!={limit}u32{{return 92;}}}}
        if v[8u32]!={value}{{return 93;}}
        if !vec_push(v,{value}){{return 94;}}
        if len(v)!=10u32{{return 95;}}
        return 0;
    }}err(e){{if mode==6{{if e==0u8{{return 8;}}return 96;}}return widen_i32(e);}}}}
}}
''')
        source.write_text(''.join(parts));ir=self.cmd(CLI,'ir',source).stdout.decode().replace('@free(','@fixture_free(')
        llvm=self.root/'code.ll';llvm.write_text(ir);obj=self.root/'code.o'
        if os.environ.get('MORAINE_LLVM_LIBRARY'):
            sys.path.insert(0,str(ROOT));from moraine_llvm import emit_object
            emit_object(os.environ['MORAINE_LLVM_LIBRARY'],llvm,obj,re.search(r'target triple = "([^"]+)"',ir)[1],pic=True)
        else:self.cmd('clang','-c',llvm,'-o',obj)
        runtime=self.root/'runtime.o';self.cmd('cc','-Drealloc=fixture_realloc','-Dfree=fixture_free','-c',ROOT/'stdlib/vector.c','-o',runtime)
        harness=self.root/'harness.c'
        harness.write_text('''#include <stdlib.h>
#include <string.h>
static void *live;static size_t size;static int attempts,allocated,freed,bad,fail;
void fixture_free(void*p){if(!p||p!=live){bad=1;return;}free(p);live=NULL;size=0;freed++;}
void *fixture_realloc(void*p,size_t n){
 if(++attempts==fail)return NULL;
 if(p!=live){bad=1;return NULL;}
 void*q=malloc(n);if(!q)return NULL;
 if(p){memcpy(q,p,size<n?size:n);fixture_free(p);}
 live=q;size=n;allocated++;return q;
}
static int run(int(*f)(int),int mode,int failure,int want,int allocations){
 attempts=allocated=freed=bad=0;fail=failure;
 int r=f(mode);return r!=want||bad||live||allocated!=allocations||freed!=allocated;
}
int case_vec_u8(int);int case_vec_i32(int);int case_vec_u32(int);
int main(void){
 int(*cases[])(int)={case_vec_u8,case_vec_i32,case_vec_u32};
 for(int i=0;i<3;i++){
  int(*f)(int)=cases[i];
  if(run(f,0,0,0,0)||run(f,1,0,0,2)||run(f,2,0,2,2)||run(f,3,0,0,1)||run(f,4,0,4,0)||run(f,5,0,0,2)||run(f,6,0,8,0))return 10+i;
  if(run(f,1,1,3,0)||run(f,1,2,3,1)||run(f,3,1,3,0))return 20+i;
 }
 return 0;
}
''')
        binary=self.root/'harness';self.cmd('cc',harness,obj,runtime,'-o',binary);self.cmd(binary)
