"""Typed propagation uses the normal lexical cleanup path rather than exceptions."""
import json,os,pathlib,re,shutil,subprocess,sys,tempfile,unittest
from test_lsp import Client,p
ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'

class TryResultTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=pathlib.Path(t.name).resolve()
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=45)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',r.stderr);return r
    def test_real_packages_chinese_and_interface(self):
        fixture=ROOT/'examples/try-result';archive=self.root/'data.morpkg'
        self.cmd(CLI,'package','pack','--project',fixture/'provider','-o',archive)
        original=self.root/'old.morpkg';self.cmd(CLI,'package','pack','--project',ROOT/'examples/payload-error/provider','-o',original)
        report=json.loads(self.cmd(CLI,'package','compare',original,archive).stdout)
        self.assertFalse(report['breaking'])
        for name in ('app','zh-app'):
            app=self.root/name;shutil.copytree(fixture/name,app)
            zh=app/'main.zh'
            if zh.exists():
                (app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,zh).stdout)
            self.cmd(CLI,'package','install','--project',app,'--alias','data',archive)
            self.cmd(CLI,'project','lock','--project',app)
            expected=b'0\n1\n2\n1\n' if zh.exists() else b'count=2\nDisabled\nInvalid(-1)\nbyte=255\n'
            self.assertEqual(self.cmd(CLI,'project','run','--project',app,'--locked').stdout,expected)
            if zh.exists():
                self.assertEqual(self.cmd(CLI,'zh','run','--project',app,'--locked',zh).stdout,expected)
                lock=(app/'moraine.lock').read_bytes()
                zh.write_text(zh.read_text().replace('函数 测量(模式: 整数) 返回 结果<无符号整数, 组.Fault>','函数 测量(模式: 整数) 返回 结果<无符号整数, 字节>'))
                diag=self.cmd(CLI,'zh','diagnose','--project',app,'--locked',zh,code=1).stderr.decode()
                self.assertIn('main.zh:',diag);self.assertIn('same error type',diag)
                self.assertEqual((app/'moraine.lock').read_bytes(),lock)
    def test_context_type_and_ownership_rejections(self):
        f=self.root/'bad.mor'
        pre='enum E{Bad(i32)} enum F{Bad(i32)} fn read()->outcome<u32,E>{return err::<u32,E>(E::Bad(1));} fn owned()->outcome<vec_u8,E>{return err::<vec_u8,E>(E::Bad(1));}'
        cases=[
            ('i32','let n:u32=try read();return 0;','explicit typed outcome'),
            ('outcome<u32,F>','let n:u32=try read();return ok::<u32,F>(n);','same error type'),
            ('outcome<u32,E>','let n:i32=try read();return ok::<u32,E>(1u32);','expected i32'),
            ('outcome<u32,E>','using n=try read();return ok::<u32,E>(1u32);','owned outcome'),
            ('outcome<u32,E>','let n:u32=try 7u32;return ok::<u32,E>(n);','explicit typed outcome'),
            ('outcome<u32,E>','using r=owned();using n=try move r;free r;return ok::<u32,E>(1u32);','moved'),
            ('outcome<u32,E>','using r=owned();while true{using n=try move r;}return ok::<u32,E>(1u32);','not a loop'),
            ('outcome<u32,E>','using r=owned();if true{using n=try move r;}return ok::<u32,E>(1u32);','inconsistent ownership'),
            ('outcome<u32,E>','using r=owned();using n:vec_i32=try move r;return ok::<u32,E>(1u32);','expected vec_i32'),
            ('outcome<u32,E>','return ok::<u32,E>(try read());','complete initializer'),
            ('outcome<u32,E>','let n:u32=try read();let n:u32=0u32;return ok::<u32,E>(n);','duplicate binding'),
            ('outcome<u32,E>','using r=owned();let n:u32=try move r;return ok::<u32,E>(n);','using initializer'),
            ('outcome<u32,E>','using r=owned();using n=try r;return ok::<u32,E>(1u32);','move of an owned outcome'),
        ]
        for ret,body,msg in cases:
            f.write_text(pre+'fn test()->'+ret+'{'+body+'}')
            self.assertIn(msg,self.cmd(CLI,'check',f,code=1).stderr.decode())
    def test_allocator_and_defers(self):
        f=self.root/'native.mor'
        f.write_text("""enum Fault{Disabled,Invalid(i32),Exhausted(u64)}
extern "C" fn note(n:i32)->unit;
fn remember(n:i32)->unit{unsafe{note(n);}}
owned struct Pair{a:alloc_u8,b:alloc_u8}
fn make(mode:i32)->outcome<Pair,Fault>{
 if mode==0{return err::<Pair,Fault>(Fault::Invalid(-7));}
 using a=alloc_u8(1u32);if !buffer_ok(a){return err::<Pair,Fault>(Fault::Exhausted(1u64));}
 using b=alloc_u8(2u32);if !buffer_ok(b){return err::<Pair,Fault>(Fault::Exhausted(2u64));}
 using pair=Pair(move a,move b);return ok::<Pair,Fault>(move pair);
}
fn scalar(mode:i32)->outcome<u32,Fault>{if mode==2{return err::<u32,Fault>(Fault::Invalid(-7));}return ok::<u32,Fault>(42u32);}
fn run(mode:i32)->outcome<u32,Fault>{
 using outer=alloc_u8(3u32);
 defer remember(10);
 if !buffer_ok(outer){return err::<u32,Fault>(Fault::Exhausted(3u64));}
 using pair=try make(mode);
 defer remember(20);
 using nested=alloc_u8(4u32);
 if !buffer_ok(nested){return err::<u32,Fault>(Fault::Exhausted(4u64));}
 let n:u32=try scalar(mode);
 return ok::<u32,Fault>(n);
}
fn wrap(mode:i32)->outcome<Pair,Fault>{
 using pair=try make(mode);
 let n:u32=try scalar(mode);
 return ok::<Pair,Fault>(move pair);
}
export fn owned_scenario(mode:i32)->i32{
 using r=wrap(mode);
 match move r{ok(pair){return 0;}err(e){match e{Fault::Disabled{return 98;}Fault::Invalid(x){return x;}Fault::Exhausted(x){if x==1u64{return 1;}return 2;}}}}
}
export fn scenario(mode:i32)->i32{
 let r:outcome<u32,Fault>=run(mode);
 match r{ok(n){if n==42u32{return 0;}return 99;}err(e){match e{Fault::Disabled{return 98;}Fault::Invalid(x){return x;}Fault::Exhausted(x){if x==1u64{return 1;}if x==2u64{return 2;}if x==3u64{return 3;}return 4;}}}}
}
""".replace('Fault>=','Fault> ='))
        ir=self.cmd(CLI,'ir',f).stdout.decode().replace('@calloc(','@fixture_calloc(').replace('@free(','@fixture_free(')
        llvm=self.root/'code.ll';llvm.write_text(ir);obj=self.root/'code.o'
        if os.environ.get('MORAINE_LLVM_LIBRARY'):
            sys.path.insert(0,str(ROOT));from moraine_llvm import emit_object
            emit_object(os.environ['MORAINE_LLVM_LIBRARY'],llvm,obj,re.search(r'target triple = "([^"]+)"',ir)[1],pic=True)
        else:self.cmd('clang','-c',llvm,'-o',obj)
        c=self.root/'harness.c';c.write_text("""#include <stdlib.h>
static void* ptr[8];static int attempts,allocs,drops,n,events[16],failed,bad;
void*fixture_calloc(size_t a,size_t b){if(++attempts==failed)return NULL;void*p=calloc(a,b);ptr[++allocs]=p;return p;}
void fixture_free(void*p){int i;for(i=1;i<=allocs;i++)if(ptr[i]==p)break;if(i>allocs){bad=1;return;}ptr[i]=NULL;drops++;events[n++]=i;free(p);}
void note(int v){events[n++]=v;}
int scenario(int);int owned_scenario(int);
static int (*call)(int)=scenario;
static int verify(int mode,int fail,int result,const int*expected,int len){
 attempts=allocs=drops=n=bad=0;failed=fail;
 if(call(mode)!=result||bad||allocs!=drops||n!=len)return 1;
 for(int i=0;i<len;i++)if(events[i]!=expected[i])return 1;return 0;
}
int main(void){
 if(verify(1,0,0,(int[]){4,20,3,2,10,1},6))return 1;
 if(verify(2,0,-7,(int[]){4,20,3,2,10,1},6))return 2;
 if(verify(0,0,-7,(int[]){10,1},2))return 3;
 if(verify(1,1,3,(int[]){10},1))return 4;
 if(verify(1,2,1,(int[]){10,1},2))return 5;
 if(verify(1,3,2,(int[]){2,10,1},3))return 6;
 if(verify(1,4,4,(int[]){20,3,2,10,1},5))return 7;
 call=owned_scenario;
 if(verify(1,0,0,(int[]){2,1},2))return 8;
 if(verify(2,0,-7,(int[]){2,1},2))return 9;
 if(verify(0,0,-7,(int[]){0},0))return 10;
 if(verify(1,1,1,(int[]){0},0))return 11;
 if(verify(1,2,2,(int[]){1},1))return 12;
 return 0;
}
""")
        binary=self.root/'run';self.cmd('cc',c,obj,'-o',binary);self.cmd(binary)
    def test_fmt_lsp_and_if_join(self):
        f=self.root/'test.mor';source="""enum E{Bad(i32)}
fn make()->outcome<vec_u8,E>{using data=vec_u8();return ok::<vec_u8,E>(move data);}
fn run(flag:bool)->outcome<u32,E>{
 using r=make();
 if flag {using data=try move r;return ok::<u32,E>(len(data));}
 using data=try move r;
 return ok::<u32,E>(len(data));
}
"""
        f.write_text(source);self.cmd(CLI,'fmt',f);first=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(first,f.read_bytes());self.cmd(CLI,'check',f)
        c=Client(self.root);self.addCleanup(c.stop);c.init(self.root);c.open(f,source);self.assertEqual(c.diag(f,1),[])
        hover=c.ask('hover',f,p(source,'try move',1))['result'];self.assertIn('propagation',json.dumps(hover))
        c.change(f,2,{'text':source.replace('using data=try move r;\n return','using data:vec_i32=try move r;\n return')})
        self.assertTrue(any('expected vec_i32' in d['message'] for d in c.diag(f,2)))
