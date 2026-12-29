"""Non-escaping shared record views: native repeated views and exact leaf loans."""
import json,os,pathlib,re,shutil,subprocess,sys,tempfile,unittest
from test_lsp import Client,p
ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'
FIX=ROOT/'examples/borrow-record'
class RecordBorrowTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0):
        run=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=45)
        self.assertEqual(run.returncode,code,run.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',run.stderr);return run
    def pack(self,source,name):
        archive=self.root/(name+'.morpkg');self.cmd(CLI,'package','pack','--project',source,'-o',archive);return archive
    def test_native_locked_and_chinese(self):
        archive=self.pack(FIX/'provider','original')
        report=json.loads(self.cmd(CLI,'package','interface',archive).stdout)
        self.assertEqual(report['interface_sha256'],'987b60437439336686c3ce84fdf50af9cc345788ac98232a1687bcb80d04645a')
        api=report['interface'];fn=next(f for f in api['functions'] if f['name']=='inspect')
        self.assertEqual(fn['instances'][0]['parameters'],[{'borrow':'shared','type':{'nominal':'.|borrowdata|entry|Batch'}}])
        old=self.pack(ROOT/'examples/mixed-record/provider','old')
        self.assertEqual(json.loads(self.cmd(CLI,'package','interface',old).stdout)['interface_sha256'],'27aefed800189293c010a4820dbb579a40711ed034c1ed9971b90e84ad298bdc')
        for name in ('app','zh-app'):
            app=self.root/name;shutil.copytree(FIX/name,app)
            zh=app/'main.zh'
            if zh.exists():(app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,zh).stdout)
            self.cmd(CLI,'package','install','--project',app,'--alias','data',archive)
            self.cmd(CLI,'project','lock','--project',app)
            expect=b'30\n3\n' if zh.exists() else '中文😀\n31\n3\n'.encode()
            self.assertEqual(self.cmd(CLI,'project','run','--project',app,'--locked').stdout,expect)
            if zh.exists():
                self.assertEqual(self.cmd(CLI,'zh','run','--project',app,'--locked',zh).stdout,expect)
                lock=(app/'moraine.lock').read_bytes()
                explicit=zh.read_text()
                native=self.cmd(CLI,'zh','lower','--project',app,zh).stdout
                implicit=explicit.replace('返回 数据.inspect(借用 批次)','返回 数据.inspect(批次)')
                self.assertNotEqual(explicit,implicit)
                zh.write_text(implicit)
                # A known shared-borrow signature accepts a same-type variable
                # without an explicit Chinese borrow (CHINESE.md, batch 11).
                # Lowering may not silently move/copy the owned record.
                self.cmd(CLI,'zh','diagnose','--project',app,'--locked',zh)
                self.assertEqual(self.cmd(CLI,'zh','lower','--project',app,zh).stdout,native)
                self.assertEqual(self.cmd(CLI,'zh','run','--project',app,'--locked',zh).stdout,expect)
                self.assertEqual((app/'moraine.lock').read_bytes(),lock)
                self.cmd(CLI,'zh','prepare','--project',app,'--locked',zh)
                self.assertEqual((app/'main.mor').read_bytes(),native)
                self.assertEqual(self.cmd(CLI,'project','run','--project',app,'--locked').stdout,expect)
                lock=(app/'moraine.lock').read_bytes()
                # Mutable reborrows and mismatched argument types still fail.
                for argument,diagnostic in [('借用 可变 批次','可变借用仅支持'),('1u32','borrow')]:
                    zh.write_text(explicit.replace('返回 数据.inspect(借用 批次)',f'返回 数据.inspect({argument})'))
                    diag=self.cmd(CLI,'zh','diagnose','--project',app,'--locked',zh,code=1).stderr.decode()
                    self.assertIn('main.zh:',diag)
                    self.assertIn(diagnostic,diag)
                    self.assertEqual((app/'moraine.lock').read_bytes(),lock)
                    self.assertEqual((app/'main.mor').read_bytes(),native)
        changed=self.root/'changed';shutil.copytree(FIX/'provider',changed)
        cfg=json.loads((changed/'moraine.json').read_text());cfg['package_version']='2.0.0';(changed/'moraine.json').write_text(json.dumps(cfg))
        src=changed/'data.mor';src.write_text(src.read_text().replace('inspect(batch:borrow Batch)','inspect(batch:Batch)').replace('inspect(borrow a)+inspect(borrow b)','a.sequence+b.sequence'))
        result=json.loads(self.cmd(CLI,'package','compare',archive,self.pack(changed,'changed'),code=3).stdout)
        self.assertTrue(result['breaking'])
    def test_rejection_and_loan_order(self):
        f=self.root/'bad.mor'
        prefix='''owned struct Leaf{x:alloc_u8,tag:bool} owned struct Tree{leaf:Leaf,y:alloc_u8,seq:u32}
owned struct Twin{leaf:Leaf,y:alloc_u8,seq:u32}
fn read(t:borrow Tree)->u32{return t.seq;}
fn a(t:borrow Tree,b:borrow mut [u8])->unit{}
fn b(t:borrow mut [u8],b:borrow Tree)->unit{}
fn pair(t:borrow Tree,b:borrow Leaf)->unit{}
fn child_mut(a:borrow Leaf,b:borrow mut [u8])->unit{b[0u32]=5u8;}
fn mutleaf(t:borrow mut[u8])->unit{}
fn bump(t:borrow mut[u8])->u32{t[0u32]=1u8;return 0u32;}
fn check(t:borrow Tree,x:u32)->unit{}
'''
        init='using x=alloc_u8(1u32);using l=Leaf(move x,true);using y=alloc_u8(1u32);using tree=Tree(move l,move y,1u32);'
        for body,msg in [
            (init+'a(borrow tree,borrow mut tree.leaf.x);','conflicting borrow'),
            (init+'b(borrow mut tree.y,borrow tree);','conflicting borrow'),
            (init+'check(borrow tree,bump(borrow mut tree.leaf.x));','conflicting borrow'),
            (init+'free tree;let n:u32=read(borrow tree);','was freed'),
            (init+'using q=move tree;let n:u32=read(borrow tree);','was moved'),
            (init+'let n:u32=read(tree);','explicit borrow'),
            (init+'let n:u32=read(borrow mut tree);','mutable owned record'),
            (init+'let x:u32=read(borrow tree.leaf);','type mismatch'),
            (init+'defer pair(borrow tree,borrow tree.leaf);','defer cannot retain'),
            (init+'free tree.leaf;','expected'),
            ('using x=alloc_u8(1u32);using l=Leaf(move x,true);using y=alloc_u8(1u32);using twin=Twin(move l,move y,0u32);let n:u32=read(borrow twin);','type mismatch')]:
            f.write_text(prefix+'export fn main()->i32{'+body+'return 0;}')
            self.assertIn(msg,self.cmd(CLI,'check',f,code=1).stderr.decode())
        for text,msg in [
            ('fn f(t:borrow Tree)->unit{t.seq=9u32;}','read-only record borrow'),
            ('fn f(t:borrow Tree)->unit{t.leaf.x[0u32]=1u8;}','read-only borrow'),
            ('fn f(t:borrow Tree)->unit{mutleaf(borrow mut t.leaf.x);}','cannot mutably reborrow'),
            ('fn f(t:borrow Tree)->unit{free t;}','expected an owned buffer'),
            ('fn f(t:borrow Tree)->unit{using r=move t;}','expected an owned buffer'),
            ('fn f(t:borrow Tree)->borrow Tree{return borrow t;}','cannot be returned'),
            ('fn f(t:borrow Tree)->unit{let r:borrow Tree=borrow t;}','cannot be stored'),
            ('fn f(t:borrow Tree)->unit{let r:u32=t;}','cannot be copied'),
            ('fn f(t:borrow mut Tree)->unit{}','mutable owned record'),
            ('pub fn f(t:borrow Tree)->unit{}','private struct'),
            ('export fn f(t:borrow Tree)->i32{return 0;}','C ABI'),
            ('owned struct M{x:map_utf8_u32} fn f(t:borrow M)->unit{}','map fields'),
            ('fn f(t:borrow Tree,x:Tree)->unit{}','mixed with borrowed')]:
            f.write_text(prefix+text);self.assertIn(msg,self.cmd(CLI,'check',f,code=1).stderr.decode())
        # Parent and child may be shared simultaneously. Distinct mutable data
        # can be used by another parameter; data becomes writable after return.
        f.write_text(prefix+'export fn main()->i32{'+init+'pair(borrow tree,borrow tree.leaf);child_mut(borrow tree.leaf,borrow mut tree.y);if tree.y[0u32]!=5u8{return 2;}using other=alloc_u8(1u32);a(borrow tree,borrow mut other);tree.leaf.x[0u32]=7u8;tree.seq=9u32;if read(borrow tree)!=9u32{return 1;}return 0;}')
        binary=self.root/'good';self.cmd(CLI,'build',f,'-o',binary);self.cmd(binary)
        f.write_text(prefix+'fn only_read(t:borrow Tree)->u32{return read(borrow t);}')
        self.cmd(CLI,'check',f,'--profile','core')
    def test_native_no_extra_allocation_and_cleanup(self):
        f=self.root/'native.mor'
        f.write_text("""owned struct Leaf{x:alloc_u8,y:alloc_u8,tag:bool}
owned struct Tree{leaf:Leaf,z:alloc_u8,seq:u32}
fn leaf()->outcome<Leaf,u8>{
 using x=alloc_u8(1u32);if !buffer_ok(x){return err::<Leaf,u8>(1u8);}
 using y=alloc_u8(1u32);if !buffer_ok(y){return err::<Leaf,u8>(2u8);}
 using a=Leaf(move x,move y,true);return ok::<Leaf,u8>(move a);
}
fn make()->outcome<Tree,u8>{
 using l=try leaf();using z=alloc_u8(1u32);if !buffer_ok(z){return err::<Tree,u8>(3u8);}
 using t=Tree(move l,move z,8u32);return ok::<Tree,u8>(move t);
}
fn inner(l:borrow Leaf)->u8{if l.tag{return l.x[0u32]+l.y[0u32];}return 0u8;}
fn inspect(t:borrow Tree)->u32{return widen_u32(inner(borrow t.leaf))+t.seq;}
fn pair(a:borrow Tree,b:borrow Tree)->u32{return inspect(borrow a)+inspect(borrow b);}
fn validate(t:borrow Tree,mode:i32)->outcome<u32,u8>{if mode==1{return err::<u32,u8>(4u8);}return ok::<u32,u8>(inspect(borrow t));}
fn run(mode:i32)->outcome<u32,u8>{
 using t=try make();t.leaf.x[0u32]=3u8;t.leaf.y[0u32]=4u8;
 let first:u32=inspect(borrow t);if first!=15u32{return err::<u32,u8>(9u8);}
 if pair(borrow t,borrow t)!=30u32{return err::<u32,u8>(9u8);}
 t.seq=9u32;let n:u32=try validate(borrow t,mode);
 if n!=16u32{return err::<u32,u8>(9u8);}return ok::<u32,u8>(n);
}
export fn scenario(mode:i32)->i32{
 let result:outcome<u32,u8> = run(mode);
 match result{ok(n){if n==16u32{return 0;}return 99;}err(e){if e==1u8{return 1;}if e==2u8{return 2;}if e==3u8{return 3;}if e==4u8{return 4;}return 9;}}
}
""")
        ir=self.cmd(CLI,'ir',f).stdout.decode()
        self.assertNotIn('memcpy',ir);self.assertNotIn('memmove',ir)
        ir=ir.replace('@calloc(','@fixture_calloc(').replace('@free(','@fixture_free(')
        llvm=self.root/'code.ll';llvm.write_text(ir);obj=self.root/'code.o'
        if os.environ.get('MORAINE_LLVM_LIBRARY'):
            sys.path.insert(0,str(ROOT));from moraine_llvm import emit_object
            emit_object(os.environ['MORAINE_LLVM_LIBRARY'],llvm,obj,re.search(r'target triple = "([^"]+)"',ir)[1],pic=True)
        else:self.cmd('clang','-c',llvm,'-o',obj)
        c=self.root/'harness.c';c.write_text("""#include <stdlib.h>
static void*ptr[8];static int attempts,n,drops,order[8],bad,fail;
void*fixture_calloc(size_t a,size_t b){if(++attempts==fail)return NULL;void*p=calloc(a,b);ptr[++n]=p;return p;}
void fixture_free(void*p){int i;for(i=1;i<=n;i++)if(ptr[i]==p)break;if(i>n){bad=1;return;}ptr[i]=NULL;order[drops++]=i;free(p);}
int scenario(int);
static int check(int mode,int f,int expected,int allocated,int calls){
 attempts=n=drops=bad=0;fail=f;if(scenario(mode)!=expected||bad||n!=allocated||drops!=n||attempts!=calls)return 1;
 for(int i=0;i<n;i++)if(order[i]!=n-i)return 1;return 0;
}
int main(void){if(check(0,0,0,3,3))return 1;if(check(1,0,4,3,3))return 2;
 for(int i=1;i<=3;i++)if(check(0,i,i,i-1,i))return 10+i;return 0;}
""")
        binary=self.root/'run';self.cmd('cc',c,obj,'-o',binary);self.cmd(binary)
    def test_lsp_fmt_shared_nested(self):
        shutil.copyfile(FIX/'provider/data.mor',self.root/'data.mor');shutil.copyfile(FIX/'provider/metrics.mor',self.root/'metrics.mor')
        f=self.root/'main.mor';source='''import data "data.mor";
fn run(r:borrow data.Batch)->u32 {
 return r.metrics.values[0u32]+r.sequence;
}
'''
        f.write_text(source);self.cmd(CLI,'fmt',f);before=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(before,f.read_bytes());self.cmd(CLI,'check',f)
        c=Client(self.root);self.addCleanup(c.stop);c.init(self.root);c.open(f,source);self.assertEqual(c.diag(f,1),[])
        result=c.ask('completion',f,p(source,'r.metrics.values',len('r.metrics.')))['result'];self.assertEqual({x['label'] for x in result},{'values','label','bias','active'})
        h=c.ask('hover',f,p(source,'r.metrics.values',len('r.metrics.v')))['result'];self.assertIn('vec_u32',json.dumps(h))
        d=c.ask('definition',f,p(source,'r.metrics.values',len('r.metrics.v')))['result'];self.assertIn('metrics.mor',json.dumps(d))
        changed=source.replace(' return r.metrics.values',' r.sequence=1u32;\n return r.metrics.values')
        c.change(f,2,{'text':changed});self.assertTrue(any('read-only record borrow' in x['message'] for x in c.diag(f,2)))
