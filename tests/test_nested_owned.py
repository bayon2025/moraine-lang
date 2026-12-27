"""Bounded owned trees: actual nested transfer, aliases, package shape and cleanup."""
import json,os,pathlib,re,shutil,subprocess,sys,tempfile,unittest
from test_lsp import Client,p
ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'
FIX=ROOT/'examples/nested-record'
class NestedOwnedTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=45)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',r.stderr);return r
    def pack(self,source,name):
        archive=self.root/(name+'.morpkg');self.cmd(CLI,'package','pack','--project',source,'-o',archive);return archive
    def test_native_cross_package_and_shape(self):
        archive=self.pack(FIX/'provider','original')
        report=json.loads(self.cmd(CLI,'package','interface',archive).stdout)
        api=report['interface'];shape={t['name']:t for t in api['types']}
        self.assertEqual(shape['Batch']['fields'][0]['owner'],{'nominal':shape['Metrics']['id']})
        self.assertEqual(report['interface_sha256'],'79c5c677897eacde2b39376e52da16d3d46cf3bfe04d2bf2116f2d9ddb22210a')
        app=self.root/'app';shutil.copytree(FIX/'app',app)
        self.cmd(CLI,'package','install','--project',app,'--alias','data',archive)
        self.cmd(CLI,'project','lock','--project',app);lock=(app/'moraine.lock').read_bytes()
        self.assertEqual(self.cmd(CLI,'project','run','--project',app,'--locked').stdout,'中文😀\n19\n3\n'.encode())
        self.assertIn(b'1/1',self.cmd(CLI,'project','test','--project',app,'--locked').stdout)
        zh=self.root/'zh';shutil.copytree(FIX/'zh-app',zh)
        (zh/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',zh,zh/'main.zh').stdout)
        self.cmd(CLI,'package','install','--project',zh,'--alias','data',archive);self.cmd(CLI,'project','lock','--project',zh)
        self.assertEqual(self.cmd(CLI,'zh','run','--project',zh,'--locked',zh/'main.zh').stdout,b'19\n3\n')

        changed=self.root/'changed';shutil.copytree(FIX/'provider',changed)
        src=changed/'metrics.mor';src.write_text(src.read_text().replace('values:vec_u32, label:string_utf8','label:string_utf8, values:vec_u32').replace('Metrics(move values,move label)','Metrics(move label,move values)'))
        cfg=json.loads((changed/'moraine.json').read_text());cfg['package_version']='2.0.0';(changed/'moraine.json').write_text(json.dumps(cfg))
        result=json.loads(self.cmd(CLI,'package','compare',archive,self.pack(changed,'changed'),code=3).stdout)
        self.assertTrue(any(x['kind']=='changed-nominal-type' and x['id'].endswith('|Metrics') for x in result['breaking']))
        self.assertEqual((app/'moraine.lock').read_bytes(),lock)
        # Old leaf shape remains byte-for-byte the same interface.
        old=self.pack(ROOT/'examples/record-result/bundle','old')
        self.assertEqual(json.loads(self.cmd(CLI,'package','interface',old).stdout)['interface_sha256'],'a98cc2627f502bed7912cd843639cd7c62956ddea323c5330aeb79b9ebdbff78')
    def test_reject_cycles_alias_and_partial_moves(self):
        f=self.root/'bad.mor'
        prefix='owned struct Leaf{x:alloc_u8} owned struct Other{x:alloc_u8} owned struct Tree{leaf:Leaf,y:alloc_u8} fn edit(a:borrow mut [u8],b:borrow [u8])->unit{} '
        init='using x=alloc_u8(2u32);using leaf=Leaf(move x);using y=alloc_u8(1u32);using tree=Tree(move leaf,move y);'
        for body,msg in [
            (init+'free tree.leaf;','expected'),(init+'using moved=move tree.leaf;','expected'),
            (init+'using new=move tree;let n:u32=len(tree.leaf.x);','was moved'),
            (init+'edit(borrow mut tree.leaf.x,borrow tree.leaf.x);','conflicting borrow'),
            (init+'let n:u32=len(tree.leaf.missing);','unknown owned struct field'),
            (init+'let n:u32=len(tree.leaf);','not a buffer'),
            ('using x=alloc_u8(2u32);using leaf=Other(move x);using y=alloc_u8(1u32);using tree=Tree(move leaf,move y);','expects Leaf'),
            (init+'if true{free tree;}','inconsistent ownership')]:
            f.write_text(prefix+'export fn main()->i32{'+body+'return 0;}')
            self.assertIn(msg,self.cmd(CLI,'check',f,code=1).stderr.decode())
        declarations=[
            ('owned struct A{a:A}','recursive owned'),
            ('owned struct A{b:B} owned struct B{a:A}','recursive owned'),
            ('struct Value{x:u32} owned struct A{v:Value}','named owned struct'),
            ('owned struct Private{x:vec_u8} pub owned struct Public{data:Private}','private owned struct'),
            ('owned struct A{x:vec_u8} '+''.join('owned struct T'+str(i)+'{a:'+('A' if i==0 else 'T'+str(i-1))+'}' for i in range(8)),'nesting exceeds'),
            ('owned struct A{'+','.join('f'+str(i)+':vec_u8' for i in range(16))+'} owned struct B{'+','.join('f'+str(i)+':A' for i in range(5))+'}','64 leaf'),
        ]
        for source,msg in declarations:
            f.write_text(source+' export fn main()->i32{return 0;}')
            self.assertIn(msg,self.cmd(CLI,'check',f,code=1).stderr.decode())
    def test_alloc_fault_cleanup_and_branch(self):
        f=self.root/'native.mor'
        f.write_text("""owned struct Leaf{x:alloc_u8,y:alloc_u8}
owned struct Tree{leaf:Leaf,z:alloc_u8}
fn leaf()->outcome<Leaf,u8>{
 using x=alloc_u8(1u32);if !buffer_ok(x){return err::<Leaf,u8>(1u8);}
 using y=alloc_u8(1u32);if !buffer_ok(y){return err::<Leaf,u8>(2u8);}
 using a=Leaf(move x,move y);return ok::<Leaf,u8>(move a);
}
fn tree(mode:i32)->outcome<Tree,u8>{
 using a=try leaf();using z=alloc_u8(1u32);if !buffer_ok(z){return err::<Tree,u8>(3u8);}
 using result=Tree(move a,move z);
 if mode==2{return err::<Tree,u8>(4u8);}
 return ok::<Tree,u8>(move result);
}
fn relay(t:Tree)->Tree{return move t;}
fn alter(a:borrow mut [u8],b:borrow [u8])->unit{a[0u32]=b[0u32];}
export fn scenario(mode:i32)->i32{
 using r=tree(mode);
 if mode==3{free r;return 0;}
 if mode==4{return 0;}
 match move r{ok(t){using q=relay(move t);q.leaf.y[0u32]=7u8;alter(borrow mut q.leaf.x,borrow q.leaf.y);
 if q.leaf.x[0u32]!=7u8{return 99;}return 0;}err(e){return widen_i32(widen_u32(e));}}
}
""".replace('widen_i32(widen_u32(e))','widen_i32(e)'))
        # Use match error mapping without conversion, to keep test independent of casts.
        f.write_text(f.read_text().replace('return widen_i32(e);','if e==1u8{return 1;}if e==2u8{return 2;}if e==3u8{return 3;}return 4;'))
        ir=self.cmd(CLI,'ir',f).stdout.decode().replace('@calloc(','@fixture_calloc(').replace('@free(','@fixture_free(')
        llvm=self.root/'code.ll';llvm.write_text(ir);obj=self.root/'code.o'
        if os.environ.get('MORAINE_LLVM_LIBRARY'):
            sys.path.insert(0,str(ROOT));from moraine_llvm import emit_object
            emit_object(os.environ['MORAINE_LLVM_LIBRARY'],llvm,obj,re.search(r'target triple = "([^"]+)"',ir)[1],pic=True)
        else:self.cmd('clang','-c',llvm,'-o',obj)
        c=self.root/'harness.c';c.write_text("""#include <stdlib.h>
static void*ptr[8];static int calls,n,drops,order[8],bad,fail;
void*fixture_calloc(size_t a,size_t b){if(++calls==fail)return NULL;void*p=calloc(a,b);ptr[++n]=p;return p;}
void fixture_free(void*p){int i;for(i=1;i<=n;i++)if(ptr[i]==p)break;if(i>n){bad=1;return;}ptr[i]=NULL;order[drops++]=i;free(p);}
int scenario(int);
static int check(int mode,int f,int expected,int allocated){
 calls=n=drops=bad=0;fail=f;if(scenario(mode)!=expected||bad||n!=allocated||drops!=n)return 1;
 for(int i=0;i<n;i++)if(order[i]!=n-i)return 1;return 0;
}
int main(void){for(int i=1;i<=4;i++)if(check(i,0,i==2?4:0,3))return i;
 for(int i=1;i<=3;i++)if(check(1,i,i,i-1))return 10+i;return 0;}
""")
        binary=self.root/'run';self.cmd('cc',c,obj,'-o',binary);self.cmd(binary)
    def test_lsp_nested_path_and_fmt(self):
        shutil.copyfile(FIX/'provider/data.mor',self.root/'data.mor');shutil.copyfile(FIX/'provider/metrics.mor',self.root/'metrics.mor')
        f=self.root/'main.mor';source="""import data "data.mor";
fn run()->outcome<u32,u8>{
 using batch:data.Batch=try data.load(true);
 let n:u32=len(batch.metrics.values);
 return ok::<u32,u8>(n);
}
"""
        f.write_text(source);self.cmd(CLI,'fmt',f);before=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(f.read_bytes(),before);self.cmd(CLI,'check',f)
        c=Client(self.root);self.addCleanup(c.stop);c.init(self.root);c.open(f,source);self.assertEqual(c.diag(f,1),[])
        result=c.ask('completion',f,p(source,'batch.metrics.values',len('batch.metrics.')))['result']
        self.assertEqual({item['label'] for item in result},{'values','label'})
        hover=c.ask('hover',f,p(source,'batch.metrics.values',len('batch.metrics.v')))['result'];self.assertIn('vec_u32',json.dumps(hover))
        definition=c.ask('definition',f,p(source,'batch.metrics.values',len('batch.metrics.v')))['result'];self.assertIn('metrics.mor',json.dumps(definition))
        c.change(f,2,{'text':source.replace('batch.metrics.values','batch.metrics.missing')})
        self.assertTrue(any('unknown owned struct field' in d['message'] for d in c.diag(f,2)))
