"""Nominal owned record results: real source packages, LLVM ownership, and qualified mapping."""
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
FIXTURE=ROOT/'examples/record-result'

class RecordOutcomeTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0):
        run=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=45)
        self.assertEqual(run.returncode,code,run.stderr.decode(errors='replace'))
        self.assertNotIn(b'Traceback',run.stderr);return run
    def pack(self,source,name):
        archive=self.root/(name+'.morpkg')
        self.cmd(CLI,'package','pack','--project',source,'-o',archive)
        return archive
    def report(self,archive,*args):
        return json.loads(self.cmd(CLI,'package','interface',archive,*args).stdout)
    def test_real_package_nominal_interface_and_locked_consumers(self):
        archive=self.pack(FIXTURE/'bundle','bundle')
        report=self.report(archive)
        self.assertEqual(report['interface_sha256'],'a98cc2627f502bed7912cd843639cd7c62956ddea323c5330aeb79b9ebdbff78')
        api=report['interface'];funcs={f['name']:f for f in api['functions']}
        self.assertEqual(funcs['prepare']['instances'][0]['return'],
                     {'owned_outcome':{'ok':{'nominal':'.|bundle|entry|Batch'},'err':'u8'}})
        self.assertEqual(api['capabilities'],{'declared':['heap'],'required':['heap']})
        for path,digest in [('package-interface/baseline','2398c8b0adbfdab589750bfadadf0ab74d15c6db6e86dc91dce4866be2aa4cd9'),
                            ('owned-result/text','34d9ac045087cf6406dd94a094011fceaa47654cdfe048cf5773aa31b3383600'),
                            ('vector-result/series','3cd8f29aa020731802af33ad9f2713a13a47f7a91fd30063edaad56b78836d3a'),
                            ('ownership-flow/routing','d08df500de93560d696ab97b9fa4d6890f7a2f7e38b3e0c9512278fec46bc16d')]:
            self.assertEqual(self.report(self.pack(ROOT/'examples'/path,path.split('/')[-1]))['interface_sha256'],digest)
        app=self.root/'app';shutil.copytree(FIXTURE/'app',app)
        self.cmd(CLI,'package','install','--project',app,'--alias','bundle',archive)
        self.cmd(CLI,'project','lock','--project',app)
        lock=(app/'moraine.lock').read_bytes()
        self.assertEqual(self.cmd(CLI,'project','run','--locked','--project',app).stdout,'中文😀\nvalues=2\ntag=1\nerror=2\n'.encode())
        self.assertIn(b'1/1',self.cmd(CLI,'project','test','--locked','--project',app).stdout)
        changed=self.root/'changed';shutil.copytree(FIXTURE/'bundle',changed)
        cfg=json.loads((changed/'moraine.json').read_text());cfg['package_version']='2.0.0';(changed/'moraine.json').write_text(json.dumps(cfg))
        src=changed/'bundle.mor'
        src.write_text(src.read_text().replace('struct Batch { text: string_utf8, values: vec_u32, tags: map_utf8_u32 }','struct Batch { text: string_utf8, values: vec_i32, tags: map_utf8_u32 }').replace('using values = vec_u32();','using values = vec_i32();').replace('vec_push(values, 0u32)','vec_push(values, 0i32)').replace('vec_push(values, 4294967295u32)','vec_push(values, 2147483647i32)'))
        incompatible=self.pack(changed,'changed')
        compare=json.loads(self.cmd(CLI,'package','compare',archive,incompatible,code=3).stdout)
        self.assertTrue(any(x['kind']=='changed-nominal-type' and x['id'].endswith('|Batch') for x in compare['breaking']))
        self.assertEqual((app/'moraine.lock').read_bytes(),lock)
        # Real old consumer against breaking version fails before code generation.
        upgraded=self.root/'upgraded';shutil.copytree(FIXTURE/'app',upgraded)
        cfg=json.loads((upgraded/'moraine.json').read_text());cfg['dependencies']['bundle']['version']='2.0.0'
        (upgraded/'moraine.json').write_text(json.dumps(cfg))
        self.cmd(CLI,'package','install','--project',upgraded,'--alias','bundle',incompatible)
        self.assertIn(b'expected i32',self.cmd(CLI,'project','lock','--project',upgraded,code=1).stderr)
        self.assertFalse((upgraded/'moraine.lock').exists())
        cfg=json.loads((app/'moraine.json').read_text());cfg['capabilities'].remove('heap');(app/'moraine.json').write_text(json.dumps(cfg))
        self.assertIn(b'"missing": ["heap"]',self.cmd(CLI,'project','capabilities','--project',app).stdout)
        self.cmd(CLI,'project','check','--project',app,code=1)
    def test_foreign_nominal_result_interface_identity(self):
        base=self.pack(FIXTURE/'bundle','bundle')
        wrapper=self.root/'wrapper';wrapper.mkdir()
        cfg={'version':1,'name':'adapter','package_version':'1.0.0','entry':'api.mor','capabilities':['heap'],
             'dependencies':{'dep':{'path':'vendor/bundle','version':'1.0.0'}}}
        (wrapper/'moraine.json').write_text(json.dumps(cfg))
        api=wrapper/'api.mor'
        api.write_text('import producer "pkg:dep";pub fn produce()->outcome<producer.Batch,u8>{using p=producer.prepare(true);return move p;}')
        self.cmd(CLI,'package','install','--project',wrapper,'--alias','dep',base)
        self.cmd(CLI,'project','lock','--project',wrapper)
        first=self.pack(wrapper,'wrapper')
        report=self.report(first,'--dependency',base)
        ret=report['interface']['functions'][0]['instances'][0]['return']
        identity=ret['owned_outcome']['ok']['nominal']
        self.assertTrue(identity.endswith('|bundle|entry|Batch'),identity)
        self.assertTrue(any(t['id']==identity and not t['entry_public'] for t in report['interface']['types']))
        self.assertNotIn('m1.',json.dumps(report['interface']))
        cfg['package_version']='1.1.0';(wrapper/'moraine.json').write_text(json.dumps(cfg))
        api.write_text(api.read_text().replace('producer','renamed'))
        self.cmd(CLI,'project','lock','--project',wrapper)
        second=self.pack(wrapper,'wrapper-renamed')
        self.assertEqual(self.report(second,'--dependency',base)['interface_sha256'],report['interface_sha256'])
    def test_nominal_rejections_boundaries(self):
        shutil.copyfile(FIXTURE/'bundle/bundle.mor',self.root/'a.mor')
        shutil.copyfile(FIXTURE/'bundle/bundle.mor',self.root/'b.mor')
        source=self.root/'main.mor'
        prefix='import a "a.mor";import b "b.mor";'
        cases=[
          ('using r:outcome<a.Other,u8> = a.prepare(true);','expected outcome'),
          ('using r:outcome<b.Batch,u8> = a.prepare(true);','expected outcome'),
          ('using r=a.prepare(true);let n:u32=b.count(move r);','expected owned outcome'),
          ('using r=a.prepare(true);let n:u32=a.reject(move r);','expected owned outcome'),
          ('using r=a.prepare(true);using s:outcome<b.Batch,u8> = move r;','expected outcome'),
          ('using r=a.prepare(true);match move r{ok(batch){using s=ok::<b.Batch,u8>(move batch);}err(code){}}','requires'),
          ('using r=a.prepare(true);match move r{ok(batch){using s=ok::<a.Batch,u8>(batch);}err(code){}}','explicit move'),
          ('using r=a.prepare(true);match move r{ok(batch){}}','expected'),
          ('using r=a.prepare(true);match move r{ok(batch){}err(code){}}free r;','moved'),
          ('using r=a.prepare(true);if true{free r;}','inconsistent ownership'),
          ('using r=a.prepare(true);while a.count(move r)==ok::<u32,u8>(1u32){}','repeated loop condition'),
          ('using r=a.prepare(true);using s=move r;free r;','moved'),
          ('using r=a.prepare(true);let s:outcome<a.Batch,u8> = r;','requires using'),
          ('using r=a.prepare(true);match move r{ok(batch){using s=move batch.text;}err(code){}}','expected'),
        ]
        for body,msg in cases:
            with self.subTest(body=body):
                source.write_text(prefix+'export fn main()->i32{'+body+'return 0;}')
                self.assertIn(msg,self.cmd(CLI,'check',source,code=1).stderr.decode())
        declarations=[
          ('owned struct Private{v:vec_u8} pub fn f()->outcome<Private,u8>{return err::<Private,u8>(1u8);}','private struct'),
          ('struct Plain{v:u32} fn f()->outcome<Plain,u8>{return err::<Plain,u8>(1u8);}','owned struct'),
          ('enum E{A} fn f()->outcome<E,u8>{return err::<E,u8>(1u8);}','owned struct'),
          ('owned struct P{v:vec_u8} fn f()->outcome<P,u32>{return err::<P,u32>(1u32);}','scalar'),
          ('owned struct P{v:vec_u8} export fn f()->outcome<P,u8>{return err::<P,u8>(1u8);}','C ABI'),
          ('owned struct P{v:vec_u8} struct V{field:outcome<P,u8>}','struct fields'),
          ('owned struct P{v:vec_u8} owned struct N{field:N}','recursive owned'),
          ('owned struct P{v:vec_u8} fn f<T>(x:T)->outcome<P,u8>{return err::<P,u8>(1u8);}','generic signatures'),
          ('owned struct P{v:vec_u8} fn f(x:outcome<P,u8>,b:borrow[u8])->unit{}','borrowed parameters'),
          ('fn f()->outcome<Missing,u8>{return err::<Missing,u8>(1u8);}','owned struct'),
        ]
        for text,msg in declarations:
            with self.subTest(text=text):
                source.write_text(text);self.assertIn(msg,self.cmd(CLI,'check',source,code=1).stderr.decode())
        (self.root/'private.mor').write_text('owned struct Hidden{v:vec_u8} fn x()->unit{}')
        source.write_text('import h "private.mor";fn x()->outcome<h.Hidden,u8>{return err::<h.Hidden,u8>(1u8);}')
        self.assertIn(b'private or missing',self.cmd(CLI,'check',source,code=1).stderr)
        pure_error=self.root/'error-package';pure_error.mkdir()
        (pure_error/'moraine.json').write_text(json.dumps({'version':1,'name':'errorpkg','package_version':'1.0.0','entry':'api.mor','capabilities':[]}))
        (pure_error/'api.mor').write_text('pub owned struct P{v:vec_u8} pub fn error()->outcome<P,u8>{return err::<P,u8>(0u8);}')
        error_archive=self.pack(pure_error,'errorpkg')
        self.assertIn(b'missing capabilities',self.cmd(CLI,'package','interface',error_archive,code=1).stderr)
        source.write_text('owned struct P{v:vec_u8} fn error()->outcome<P,u8>{return err::<P,u8>(0u8);}')
        self.assertIn(b'forbids heap',self.cmd(CLI,'check',source,'--profile','core',code=1).stderr)
    def test_chinese_qualified_locked_project_and_lsp(self):
        archive=self.pack(FIXTURE/'bundle','bundle');app=self.root/'zh';shutil.copytree(FIXTURE/'zh-app',app)
        zh=app/'main.zh';entry=app/'main.mor'
        entry.write_bytes(self.cmd(CLI,'zh','lower','--project',app,zh).stdout)
        self.cmd(CLI,'package','install','--project',app,'--alias','bundle',archive)
        self.cmd(CLI,'project','lock','--project',app)
        lock=(app/'moraine.lock').read_bytes()
        expected='批次包含两个元素\n失败结果已清理\n'.encode()
        self.assertEqual(self.cmd(CLI,'zh','run','--project',app,'--locked',zh).stdout,expected)
        self.assertEqual(self.cmd(CLI,'project','run','--project',app,'--locked').stdout,expected)
        original=zh.read_text()
        zh.write_text(original.replace('设 原始: 结果<组.Batch, 字节>','设 原始: 结果<组.Other, 字节>'))
        err=self.cmd(CLI,'zh','diagnose','--project',app,'--locked',zh,code=1).stderr.decode()
        self.assertIn('main.zh:9:',err);self.assertIn('expected outcome',err)
        self.assertEqual((app/'moraine.lock').read_bytes(),lock)
        # Tolerant LSP field completion on explicitly typed nominal success binder.
        lib=self.root/'bundle.mor';shutil.copyfile(FIXTURE/'bundle/bundle.mor',lib)
        native=self.root/'edit.mor'
        text=(FIXTURE/'app/main.mor').read_text().replace('"pkg:bundle"','"bundle.mor"')
        native.write_text(text)
        self.cmd(CLI,'fmt',native);before=native.read_bytes();self.cmd(CLI,'fmt',native);self.assertEqual(native.read_bytes(),before)
        self.cmd(CLI,'check',native)
        client=Client(self.root);self.addCleanup(client.stop);client.init(self.root)
        client.open(native,text);self.assertEqual(client.diag(native,1),[])
        completion=client.ask('completion',native,p(text,'batch.values',len('batch.')))['result']
        self.assertIn('values',{item['label'] for item in completion})
        hover=client.ask('hover',native,p(text,'batch.values',len('batch.v')))['result'];self.assertIn('vec_u32',json.dumps(hover))
        definition=client.ask('definition',native,p(text,'batch.values',len('batch.v')))['result']
        self.assertIn('bundle.mor',json.dumps(definition))
        changed=text.replace('using first: outcome<bundle.Batch, u8>','using first: outcome<bundle.Other, u8>')
        client.change(native,2,{'text':changed})
        self.assertTrue(any('expected outcome' in d['message'] for d in client.diag(native,2)))
        self.assertFalse(client.marker.exists())
    def test_real_record_result_allocator_cleanup_and_inactive_tag(self):
        source=self.root/'all.mor'
        source.write_text('''owned struct All { a:alloc_u8,b:vec_u8,c:vec_i32,d:vec_u32,e:string_utf8,f:map_u32_u32,g:map_utf8_u32 }
fn make(mode:i32)->outcome<All,u8>{
 if mode==6{return err::<All,u8>(0u8);}
 if mode==7 {
  using a=alloc_u8(0u32);using b=vec_u8();using c=vec_i32();using d=vec_u32();using e=string_utf8();using f=map_u32_u32();using g=map_utf8_u32();
  using empty=All(move a,move b,move c,move d,move e,move f,move g);
  return ok::<All,u8>(move empty);
 }
 using a=alloc_u8(8u32);if !buffer_ok(a){return err::<All,u8>(3u8);}
 using b=vec_u8();if !vec_push(b,1u8){return err::<All,u8>(3u8);}
 using c=vec_i32();if !vec_push(c,-1i32){return err::<All,u8>(3u8);}
 using d=vec_u32();if !vec_push(d,4294967295u32){return err::<All,u8>(3u8);}
 using e=string_utf8();if !str_append(e,"text"){return err::<All,u8>(3u8);}
 using f=map_u32_u32();if !map_put(f,1u32,2u32){return err::<All,u8>(3u8);}
 using g=map_utf8_u32();if !map_put(g,"key",3u32){return err::<All,u8>(3u8);}
 using all=All(move a,move b,move c,move d,move e,move f,move g);
 if mode==2{return err::<All,u8>(2u8);}
 return ok::<All,u8>(move all);
}
fn relay(r:outcome<All,u8>)->outcome<All,u8>{
 match move r{ok(all){return ok::<All,u8>(move all);}err(e){return err::<All,u8>(e);}}
}
export fn scenario(mode:i32)->i32{
 using r=make(mode);
 using q=relay(move r);
 if mode==1{return 1;}
 if mode==5{free q;return 5;}
 if mode==6{free q;return 6;}
 if mode==7{return 7;}
 match move q{ok(all){
  if all.d[0u32]!=4294967295u32{return 90;}
  match map_get(all.g,"key"){ok(n){if n!=3u32{return 91;}}err(e){return 92;}}
  return 0;
 }err(e){return widen_i32(e);}}
}
export fn repeat()->i32{
 var i:i32=0;
 while i<4 {
  using r=make(0);
  if i%2==0{free r;}else{using q=move r;}
  i=i+1;
 }
 return 0;
}
''')
        ir=self.cmd(CLI,'ir',source).stdout.decode()
        for name in ('calloc','free','moraine_textmap_drop'):ir=ir.replace('@'+name+'(','@fixture_'+name+'(')
        llvm=self.root/'code.ll';llvm.write_text(ir);obj=self.root/'code.o'
        if os.environ.get('MORAINE_LLVM_LIBRARY'):
            sys.path.insert(0,str(ROOT));from moraine_llvm import emit_object
            emit_object(os.environ['MORAINE_LLVM_LIBRARY'],llvm,obj,re.search(r'target triple = "([^"]+)"',ir)[1],pic=True)
        else:self.cmd('clang','-c',llvm,'-o',obj)
        runtimes=[]
        for name in ('vector.c','map.c','textmap.c'):
            target=self.root/(name+'.o')
            self.cmd('cc','-Dmalloc=fixture_malloc','-Dcalloc=fixture_calloc','-Drealloc=fixture_realloc','-Dfree=fixture_free','-Dmoraine_textmap_drop=real_textmap_drop','-c',ROOT/'stdlib'/name,'-o',target);runtimes.append(target)
        harness=self.root/'harness.c';harness.write_text('''#include <stdlib.h>
static void *live[128];static int attempts,allocated,freed,fail,bad,order[128],drops;
static void*track(void*p){if(p)live[++allocated]=p;return p;}
void *fixture_malloc(size_t n){if(++attempts==fail)return NULL;return track(malloc(n));}
void *fixture_calloc(size_t n,size_t s){if(++attempts==fail)return NULL;return track(calloc(n,s));}
void *fixture_realloc(void*p,size_t n){if(++attempts==fail)return NULL;if(p){bad=1;return NULL;}return track(malloc(n));}
void fixture_free(void*p){if(!p)return;int i;for(i=1;i<=allocated;i++)if(live[i]==p)break;
 if(i>allocated){bad=1;return;}live[i]=NULL;order[freed++]=i;free(p);}
int real_textmap_drop(void*);
int fixture_moraine_textmap_drop(void*p){drops++;return real_textmap_drop(p);}
int scenario(int);int repeat(void);
static void reset(int f){attempts=allocated=freed=bad=drops=0;fail=f;}
static int empty(void){return !bad&&allocated==freed;}
static int reverse(void){int wanted[]={7,8,6,5,4,3,2,1};for(int i=0;i<8;i++)if(order[i]!=wanted[i])return 0;return 1;}
int main(void){
 int modes[]={0,1,2,5};for(int i=0;i<4;i++){
  reset(0);if(scenario(modes[i])!=modes[i]||allocated!=8||drops!=1||!empty()||!reverse())return 1+i;}
 for(int i=1;i<=8;i++){reset(i);if(scenario(0)!=3||!empty()||allocated!=i-1)return 10+i;}
 reset(0);if(scenario(6)!=6||allocated||freed||drops||bad)return 20;
 reset(0);if(scenario(7)!=7||allocated||freed||drops!=1||bad)return 21;
 reset(0);if(repeat()!=0||allocated!=32||drops!=4||!empty())return 22;
 return 0;
}''')
        binary=self.root/'harness';self.cmd('cc',harness,obj,*runtimes,'-o',binary);self.cmd(binary)
