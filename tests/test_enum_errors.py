"""Non-owning named unit-enum error payloads: actual native code and package contracts."""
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
FIXTURE=ROOT/'examples/typed-error'

class EnumErrorTests(unittest.TestCase):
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
    def test_package_named_error_contract_and_real_exhaustiveness_break(self):
        archive=self.pack(FIXTURE/'provider','provider')
        report=self.report(archive)
        self.assertEqual(report['interface_sha256'],'36c03906e65c5eedeeed5b0a702a5b4fecd8d8a71182df40ac6d135125be56c5')
        api=report['interface'];funcs={f['name']:f for f in api['functions']}
        error={'nominal':'.|checkeddata|entry|Fault'}
        self.assertEqual(funcs['count']['instances'][0]['return'],{'outcome':{'ok':'u32','err':error}})
        self.assertEqual(funcs['vec']['instances'][0]['return'],{'owned_outcome':{'ok':'vec_u8','err':error}})
        self.assertEqual(funcs['prepare']['instances'][0]['return'],{'owned_outcome':{'ok':{'nominal':'.|checkeddata|entry|Batch'},'err':error}})
        self.assertEqual(api['capabilities'],{'declared':['heap'],'required':['heap']})
        for path,digest in [('package-interface/baseline','2398c8b0adbfdab589750bfadadf0ab74d15c6db6e86dc91dce4866be2aa4cd9'),
                            ('owned-result/text','34d9ac045087cf6406dd94a094011fceaa47654cdfe048cf5773aa31b3383600'),
                            ('vector-result/series','3cd8f29aa020731802af33ad9f2713a13a47f7a91fd30063edaad56b78836d3a'),
                            ('ownership-flow/routing','d08df500de93560d696ab97b9fa4d6890f7a2f7e38b3e0c9512278fec46bc16d'),
                            ('record-result/bundle','a98cc2627f502bed7912cd843639cd7c62956ddea323c5330aeb79b9ebdbff78')]:
            self.assertEqual(self.report(self.pack(ROOT/'examples'/path,path.split('/')[-1]))['interface_sha256'],digest)
        app=self.root/'app';shutil.copytree(FIXTURE/'app',app)
        self.cmd(CLI,'package','install','--project',app,'--alias','data',archive)
        self.cmd(CLI,'project','lock','--project',app)
        lock=(app/'moraine.lock').read_bytes()
        self.assertEqual(self.cmd(CLI,'project','run','--locked','--project',app).stdout,b'count=2\nDisabled\nInvalid\nbyte=255\n')
        self.assertIn(b'1/1',self.cmd(CLI,'project','test','--locked','--project',app).stdout)
        changed=self.root/'changed';shutil.copytree(FIXTURE/'provider',changed)
        config=json.loads((changed/'moraine.json').read_text());config['package_version']='2.0.0';(changed/'moraine.json').write_text(json.dumps(config))
        src=changed/'data.mor';src.write_text(src.read_text().replace('enum Fault { Disabled, Invalid, Exhausted }','enum Fault { Disabled, Invalid, Exhausted, Timeout }'))
        incompatible=self.pack(changed,'new')
        result=json.loads(self.cmd(CLI,'package','compare',archive,incompatible,code=3).stdout)
        self.assertTrue(any(x['kind']=='changed-nominal-type' and x['id'].endswith('|Fault') for x in result['breaking']))
        self.assertEqual((app/'moraine.lock').read_bytes(),lock)
        upgraded=self.root/'upgraded';shutil.copytree(FIXTURE/'app',upgraded)
        cfg=json.loads((upgraded/'moraine.json').read_text());cfg['dependencies']['data']['version']='2.0.0';(upgraded/'moraine.json').write_text(json.dumps(cfg))
        self.cmd(CLI,'package','install','--project',upgraded,'--alias','data',incompatible)
        err=self.cmd(CLI,'project','lock','--project',upgraded,code=1).stderr
        self.assertIn(b'non-exhaustive enum match',err);self.assertIn(b'Timeout',err)
        self.assertFalse((upgraded/'moraine.lock').exists())
        cfg=json.loads((app/'moraine.json').read_text());cfg['capabilities'].remove('heap');(app/'moraine.json').write_text(json.dumps(cfg))
        self.assertIn(b'"missing": ["heap"]',self.cmd(CLI,'project','capabilities','--project',app).stdout)
        self.cmd(CLI,'project','check','--project',app,code=1)
    def test_foreign_nominal_error_stable_alias(self):
        base=self.pack(FIXTURE/'provider','base')
        w=self.root/'wrapper';w.mkdir()
        cfg={'version':1,'name':'adapter','package_version':'1.0.0','entry':'main.mor','capabilities':['heap'],
             'dependencies':{'dep':{'path':'vendor/checkeddata','version':'1.0.0'}}}
        (w/'moraine.json').write_text(json.dumps(cfg))
        src=w/'main.mor';src.write_text('import x "pkg:dep";pub fn value()->outcome<vec_u8,x.Fault>{using v=x.vec(1);return move v;}')
        self.cmd(CLI,'package','install','--project',w,'--alias','dep',base)
        self.cmd(CLI,'project','lock','--project',w)
        first=self.report(self.pack(w,'wrapper'),'--dependency',base)
        result=first['interface']['functions'][0]['instances'][0]['return']
        identity=result['owned_outcome']['err']['nominal']
        self.assertTrue(identity.endswith('|checkeddata|entry|Fault'),identity)
        self.assertTrue(any(t['id']==identity and not t['entry_public'] for t in first['interface']['types']))
        cfg['package_version']='1.1.0';(w/'moraine.json').write_text(json.dumps(cfg))
        src.write_text(src.read_text().replace('import x ','import alias ').replace('x.Fault','alias.Fault').replace('x.vec','alias.vec'))
        self.cmd(CLI,'project','lock','--project',w)
        second=self.report(self.pack(w,'wrapper-new'),'--dependency',base)
        self.assertEqual(first['interface_sha256'],second['interface_sha256'])
    def test_nominal_type_rejections_and_scalar_core(self):
        shutil.copyfile(FIXTURE/'provider/data.mor',self.root/'data.mor')
        shutil.copyfile(FIXTURE/'provider/data.mor',self.root/'other.mor')
        f=self.root/'bad.mor'
        prefix='import data "data.mor";import twin "other.mor";'
        bodies=[
          ('using r:outcome<data.Batch,data.OtherFault> = data.prepare(1);','expected outcome'),
          ('using r:outcome<data.Batch,twin.Fault> = data.prepare(1);','expected outcome'),
          ('using r=data.prepare(1);using s:outcome<data.Batch,data.OtherFault> = move r;','expected outcome'),
          ('using r=err::<vec_u8,data.Fault>(data.OtherFault::Invalid);','expected'),
          ('using r=err::<vec_u8,data.Fault>(1u8);','expected'),
          ('let r:outcome<u32,data.Fault> = err::<u32,data.Fault>(twin.Fault::Disabled);','expected'),
          ('using r=data.prepare(1);match move r{ok(batch){}err(e){match e{data.Fault::Invalid{}data.Fault::Disabled{}}}}','non-exhaustive'),
          ('using r=data.prepare(1);match move r{ok(batch){}err(e){match e{twin.Fault::Invalid{}}}}','expected'),
          ('using r=data.prepare(1);match move r{ok(batch){}err(e){match e{data.Fault::Invalid{}data.Fault::Invalid{}}}}','duplicate enum'),
          ('using r=data.prepare(1);match move r{ok(batch){}err(e){}}free r;','moved'),
          ('using r=data.prepare(1);if true{free r;}','inconsistent ownership'),
          ('using r=data.prepare(1);while data.count(move r)==ok::<u32,data.Fault>(1u32){}','repeated loop condition'),
        ]
        for body,err in bodies:
            with self.subTest(body=body):
                f.write_text(prefix+'export fn main()->i32{'+body+'return 0;}')
                self.assertIn(err,self.cmd(CLI,'check',f,code=1).stderr.decode())
        for text,msg in [
            ('enum E{A(u32)} fn f()->outcome<vec_u8,E>{return err::<vec_u8,E>(E::A(true));}','expected'),
            ('owned struct E{v:vec_u8} fn f()->outcome<vec_u8,E>{return err::<vec_u8,E>(1u8);}','non-owning enum'),
            ('struct E{v:u32} fn f()->outcome<u32,E>{return err::<u32,E>(1u8);}','non-owning enum'),
            ('enum E{A} pub fn f()->outcome<vec_u8,E>{return err::<vec_u8,E>(E::A);}','private'),
            ('pub enum E{A} export fn f()->outcome<u32,E>{return err::<u32,E>(E::A);}','C ABI'),
            ('enum E{A} fn f<T>(x:T)->outcome<T,E>{return err::<T,E>(E::A);}','generic signatures'),
            ('enum E{A} struct R{x:outcome<u32,E>}','struct fields'),
            ('enum E{A} enum V{B} fn f()->outcome<V,E>{return err::<V,E>(E::A);}','owned struct'),
        ]:
            f.write_text(text);self.assertIn(msg,self.cmd(CLI,'check',f,code=1).stderr.decode())
        private=self.root/'secret.mor';private.write_text('enum Secret{A} fn hidden()->unit{}')
        f.write_text('import s "secret.mor";fn f()->outcome<u32,s.Secret>{return err::<u32,s.Secret>(s.Secret::A);}')
        self.assertIn(b'private or missing',self.cmd(CLI,'check',f,code=1).stderr)
        # Real scalar result with nominal error has no heap requirement.
        f.write_text('''enum E{Absent,Invalid}
fn read(flag:bool)->outcome<u32,E>{if flag{return ok::<u32,E>(42u32);}return err::<u32,E>(E::Absent);}
export fn main()->i32 {
 let a:outcome<u32,E> = read(false);
 match a{ok(n){return 1;}err(e){match e{E::Absent{}E::Invalid{return 2;}}}}
 let b:outcome<u32,E> = read(true);
 match b{ok(n){if n==42u32{return 0;}return 3;}err(e){return 4;}}
}
''')
        self.cmd(CLI,'check',f,'--profile','core')
        binary=self.root/'scalar';self.cmd(CLI,'build',f,'-o',binary);self.cmd(binary)
    def test_locked_chinese_enum_source_map_and_lsp(self):
        archive=self.pack(FIXTURE/'provider','provider')
        app=self.root/'zh';shutil.copytree(FIXTURE/'zh-app',app)
        zh=app/'main.zh';entry=app/'main.mor'
        entry.write_bytes(self.cmd(CLI,'zh','lower','--project',app,zh).stdout)
        self.cmd(CLI,'package','install','--project',app,'--alias','data',archive)
        self.cmd(CLI,'project','lock','--project',app);lock=(app/'moraine.lock').read_bytes()
        self.assertEqual(self.cmd(CLI,'zh','run','--project',app,'--locked',zh).stdout,b'0\n1\n2\n')
        self.assertEqual(self.cmd(CLI,'project','run','--project',app,'--locked').stdout,b'0\n1\n2\n')
        original=zh.read_text();zh.write_text(original.replace('                情形 组.Fault::Exhausted\n                    返回 3\n',''))
        err=self.cmd(CLI,'zh','diagnose','--project',app,'--locked',zh,code=1).stderr.decode()
        self.assertIn('main.zh:12:',err);self.assertIn('non-exhaustive enum match',err)
        self.assertEqual((app/'moraine.lock').read_bytes(),lock)
        # Native LSP field/nominal enum completion and diagnostics in explicit annotations.
        shutil.copyfile(FIXTURE/'provider/data.mor',self.root/'data.mor')
        f=self.root/'test.mor'
        text='''import data "data.mor";
export fn main()->i32 {
 using r:outcome<data.Batch,data.Fault> = data.prepare(1);
 match move r{ok(batch){if len(batch.values)==2u32{return 0;}return 1;}
 err(reason){match reason{data.Fault::Disabled{return 2;}data.Fault::Invalid{return 3;}data.Fault::Exhausted{return 4;}}}}
}'''
        f.write_text(text);self.cmd(CLI,'fmt',f);before=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(f.read_bytes(),before);self.cmd(CLI,'check',f)
        client=Client(self.root);self.addCleanup(client.stop);client.init(self.root)
        client.open(f,text);self.assertEqual(client.diag(f,1),[])
        comp=client.ask('completion',f,p(text,'batch.values',len('batch.')))['result']
        self.assertIn('values',{item['label'] for item in comp})
        hover=client.ask('hover',f,p(text,'match reason',len('match r')))['result'];self.assertIn('data.Fault',json.dumps(hover))
        variants=client.ask('completion',f,p(text,'data.Fault::Disabled',len('data.Fault::')))['result']
        self.assertEqual({'Disabled','Invalid','Exhausted'},{item['label'] for item in variants})
        changed=text.replace('data.Fault::Exhausted{return 4;}','')
        client.change(f,2,{'text':changed})
        self.assertTrue(any('non-exhaustive enum match' in d['message'] for d in client.diag(f,2)))
        self.assertFalse(client.marker.exists())
    def test_native_allocator_faults_and_error_tags(self):
        self.allocator_faults(False)
    def test_payload_allocator_faults_and_error_tags(self):
        self.allocator_faults(True)
    def allocator_faults(self,structured):
        f=self.root/'native.mor'
        f.write_text('''enum Fault{Disabled,Invalid,Exhausted}
owned struct Batch { label:string_utf8,values:vec_u32,tags:map_utf8_u32 }
fn make(mode:i32)->outcome<Batch,Fault>{
 if mode==0{return err::<Batch,Fault>(Fault::Disabled);}
 if mode<0{return err::<Batch,Fault>(Fault::Invalid);}
 using label=string_utf8();if !str_append(label,"text"){return err::<Batch,Fault>(Fault::Exhausted);}
 using values=vec_u32();if !vec_push(values,7u32){return err::<Batch,Fault>(Fault::Exhausted);}
 using tags=map_utf8_u32();if !map_put(tags,"ok",1u32){return err::<Batch,Fault>(Fault::Exhausted);}
 using batch=Batch(move label,move values,move tags);
 if mode==2{return err::<Batch,Fault>(Fault::Invalid);}
 return ok::<Batch,Fault>(move batch);
}
fn relay(r:outcome<Batch,Fault>)->outcome<Batch,Fault>{
 match move r {ok(batch){return ok::<Batch,Fault>(move batch);}err(e){return err::<Batch,Fault>(e);}}
}
fn code(e:Fault)->i32{match e{Fault::Disabled{return 1;}Fault::Invalid{return 2;}Fault::Exhausted{return 3;}}}
export fn scenario(mode:i32)->i32 {
 using r=make(mode);using q=relay(move r);
 if mode==3{free q;return 0;}
 if mode==4{return 0;}
 match move q{ok(batch){if batch.values[0u32]!=7u32{return 99;}return 0;}err(e){return code(e);}}
}
fn leaf(mode:i32)->outcome<vec_u8,Fault>{
 using data=vec_u8();if !vec_push(data,255u8){return err::<vec_u8,Fault>(Fault::Exhausted);}
 if mode==0{return err::<vec_u8,Fault>(Fault::Disabled);}
 return ok::<vec_u8,Fault>(move data);
}
export fn leaf_case(mode:i32)->i32{
 using r=leaf(mode);
 if mode==2{free r;return 0;}
 match move r{ok(v){if v[0u32]==255u8{return 0;}return 9;}err(e){return code(e);}}
}
export fn pure_error()->i32{
 using r=err::<Batch,Fault>(Fault::Disabled);free r;return 0;
}
''')
        if structured:
            text=f.read_text().replace('Disabled,Invalid,Exhausted','Disabled,Invalid(i32),Exhausted(u64)')
            text=text.replace('Fault::Invalid);','Fault::Invalid(-2147483648));').replace('Fault::Exhausted);','Fault::Exhausted(18446744073709551615u64));')
            text=text.replace('Fault::Invalid{return 2;}','Fault::Invalid(n){if n==-2147483648{return 2;}return 98;}').replace('Fault::Exhausted{return 3;}','Fault::Exhausted(n){if n==18446744073709551615u64{return 3;}return 97;}')
            f.write_text(text)
        ir=self.cmd(CLI,'ir',f).stdout.decode()
        for name in ('calloc','free','moraine_textmap_drop'):ir=ir.replace('@'+name+'(','@fixture_'+name+'(')
        llvm=self.root/'code.ll';llvm.write_text(ir);obj=self.root/'code.o'
        if os.environ.get('MORAINE_LLVM_LIBRARY'):
            sys.path.insert(0,str(ROOT));from moraine_llvm import emit_object
            emit_object(os.environ['MORAINE_LLVM_LIBRARY'],llvm,obj,re.search(r'target triple = "([^"]+)"',ir)[1],pic=True)
        else:self.cmd('clang','-c',llvm,'-o',obj)
        runtimes=[]
        for name in ('vector.c','textmap.c'):
            target=self.root/(name+'.o')
            self.cmd('cc','-Dmalloc=fixture_malloc','-Dcalloc=fixture_calloc','-Drealloc=fixture_realloc','-Dfree=fixture_free','-Dmoraine_textmap_drop=real_textmap_drop','-c',ROOT/'stdlib'/name,'-o',target);runtimes.append(target)
        harness=self.root/'harness.c';harness.write_text('''#include <stdlib.h>
static void*live[64];static int attempts,allocated,freed,bad,fail,drops,order[64];
static void*track(void*p){if(p)live[++allocated]=p;return p;}
void *fixture_malloc(size_t n){if(++attempts==fail)return NULL;return track(malloc(n));}
void *fixture_calloc(size_t n,size_t s){if(++attempts==fail)return NULL;return track(calloc(n,s));}
void *fixture_realloc(void*p,size_t n){if(++attempts==fail)return NULL;if(p){bad=1;return NULL;}return track(malloc(n));}
void fixture_free(void*p){if(!p)return;int i;for(i=1;i<=allocated;i++)if(live[i]==p)break;
 if(i>allocated){bad=1;return;}live[i]=NULL;order[freed++]=i;free(p);}
int real_textmap_drop(void*);int fixture_moraine_textmap_drop(void*p){drops++;return real_textmap_drop(p);}
int scenario(int);int leaf_case(int);int pure_error(void);
static void reset(int f){attempts=allocated=freed=bad=drops=0;fail=f;}
static int empty(void){return !bad&&allocated==freed;}
int main(void){
 for(int i=1;i<=4;i++){reset(0);if(scenario(i)!=(i==2?2:0)||allocated!=4||drops!=1||!empty())return i;
 if(order[0]!=3||order[1]!=4||order[2]!=2||order[3]!=1)return 9;}
 reset(0);if(scenario(0)!=1||allocated||drops||!empty())return 10;
 reset(0);if(scenario(-1)!=2||allocated||drops||!empty())return 11;
 reset(0);if(pure_error()||allocated||drops||!empty())return 12;
 for(int i=1;i<=4;i++){reset(i);if(scenario(1)!=3||allocated!=i-1||!empty())return 20+i;}
 for(int i=0;i<=2;i++){reset(0);if(leaf_case(i)!=(i==0?1:0)||allocated!=1||drops||!empty())return 30+i;}
 reset(1);if(leaf_case(1)!=3||allocated||drops||!empty())return 40;
 return 0;
}''')
        binary=self.root/'run';self.cmd('cc',harness,obj,*runtimes,'-o',binary);self.cmd(binary)

    def test_payload_package_and_chinese(self):
        fixture=ROOT/'examples/payload-error'
        base=self.pack(fixture/'provider','payload')
        original=self.report(base)
        self.assertNotEqual(original['interface_sha256'],'36c03906e65c5eedeeed5b0a702a5b4fecd8d8a71182df40ac6d135125be56c5')
        self.assertTrue(any(t['id'].endswith('|Fault') and any(v['payload']=='i32' for v in t['variants']) for t in original['interface']['types']))
        for name in ('app','zh-app'):
            app=self.root/name;shutil.copytree(fixture/name,app)
            zh=app/'main.zh'
            if zh.exists(): (app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,zh).stdout)
            self.cmd(CLI,'package','install','--project',app,'--alias','data',base)
            self.cmd(CLI,'project','lock','--project',app)
            expected=b'0\n1\n2\n' if zh.exists() else b'count=2\nDisabled\nInvalid(-1)\nbyte=255\n'
            self.assertEqual(self.cmd(CLI,'project','run','--locked','--project',app).stdout,expected)
            if zh.exists(): self.assertEqual(self.cmd(CLI,'zh','run','--project',app,'--locked',zh).stdout,expected)
        changed=self.root/'changed';shutil.copytree(fixture/'provider',changed)
        p=changed/'data.mor';p.write_text(p.read_text().replace('Exhausted(u64)','Exhausted(u32)').replace('4294967297u64','4294967295u32'))
        cfg=json.loads((changed/'moraine.json').read_text());cfg['package_version']='2.0.0';(changed/'moraine.json').write_text(json.dumps(cfg))
        result=json.loads(self.cmd(CLI,'package','compare',base,self.pack(changed,'changed'),code=3).stdout)
        self.assertTrue(any(x['kind']=='changed-nominal-type' for x in result['breaking']))
        f=self.root/'bad.mor'
        for body in ('let r=err::<u32,E>(T::Bad(1u32));','let r=err::<u32,E>(E::Bad(true));','let r=err::<u32,E>(E::Bad(1u32));match r{ok(n){}err(e){match e{E::Bad{}E::Empty{}}}}','let r=err::<u32,E>(E::Bad(1u32));match r{ok(n){}err(e){match e{E::Bad(n){}}}}'):
            f.write_text('enum E{Bad(u32),Empty} enum T{Bad(u32),Empty} export fn main()->i32{'+body+'return 0;}')
            self.cmd(CLI,'check',f,code=1)
