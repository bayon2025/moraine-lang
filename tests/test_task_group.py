"""Bounded synchronous native task groups, loan checks and transactional output."""
import json,os,pathlib,re,shutil,subprocess,sys,tempfile,unittest
from test_lsp import Client,p
ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'
FIX=ROOT/'examples/task-group'
class TaskGroupTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=60)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',r.stderr);return r
    def pack(self,source,name):
        a=self.root/(name+'.morpkg');self.cmd(CLI,'package','pack','--project',source,'-o',a);return a
    def test_native_locked_and_chinese_capability(self):
        archive=self.pack(FIX/'provider','group')
        report=json.loads(self.cmd(CLI,'package','interface',archive).stdout)
        self.assertEqual(report['interface_sha256'],'19d6e4a125d139fee967eaf40c2ecce810d9336aa0ca13fb31af6c9b357ab6a3')
        self.assertEqual(report['interface']['capabilities'],{'declared':['heap','task.parallel'],'required':['heap','task.parallel']})
        old=self.pack(ROOT/'examples/text-vector/provider','old')
        self.assertEqual(json.loads(self.cmd(CLI,'package','interface',old).stdout)['interface_sha256'],'b570ecb1d395273395adc39aa6402cd20c6434292bd41d39ebf59ebb33ff341f')
        for name in ('app','zh-app'):
            app=self.root/name;shutil.copytree(FIX/name,app)
            zh=app/'main.zh'
            if zh.exists():(app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,zh).stdout)
            self.cmd(CLI,'package','install','--project',app,'--alias','data',archive)
            self.cmd(CLI,'project','lock','--project',app)
            expected=b'1\n' if zh.exists() else b'732928\n11\n'
            self.assertEqual(self.cmd(CLI,'project','run','--project',app,'--locked').stdout,expected)
            if zh.exists():self.assertEqual(self.cmd(CLI,'zh','run','--project',app,'--locked',zh).stdout,expected)
            else:self.assertIn(b'1/1',self.cmd(CLI,'project','test','--project',app,'--locked').stdout)
            cfg=json.loads((app/'moraine.json').read_text());cfg['capabilities'].remove('task.parallel');(app/'moraine.json').write_text(json.dumps(cfg))
            self.assertIn(b'"missing": ["task.parallel"]',self.cmd(CLI,'project','capabilities','--project',app).stdout)
            self.cmd(CLI,'project','check','--project',app,code=1)
            if zh.exists():self.cmd(CLI,'zh','run','--project',app,'--locked',zh,code=1)
    def test_native_bounds_order_and_repeat(self):
        f=self.root/'native.mor'
        f.write_text("""fn score(x:u32)->u32{return x*x+3u32*x+7u32;}
fn run(n:u32,workers:u32)->i32{
 using a=vec::<u32>();using b=vec::<u32>();var i:u32=0u32;
 while i<n{if !vec_push(a,4294967295u32-i){return 9;}if !vec_push(b,123u32){return 9;}i=i+1u32;}
 let result:outcome<u32,u8> = parallel_map(score,borrow a,borrow mut b,workers);
 match result{
  ok(count){if n>4096u32{return 1;}if workers==0u32{return 1;}if workers>8u32{return 1;}if count!=n{return 2;}
   i=0u32;while i<n{if b[i]!=score(a[i]){return 3;}i=i+1u32;}return 0;}
  err(e){if n>4096u32{if e!=1u8{return 4;}}else{if workers==0u32{if e!=2u8{return 4;}}else{if workers>8u32{if e!=2u8{return 4;}}else{return 5;}}}
   i=0u32;while i<n{if b[i]!=123u32{return 6;}i=i+1u32;}return 0;}
 }
}
export fn main()->i32{
 var i:u32=0u32;while i<24u32{if run(i,1u32+i%8u32)!=0{return 1;}i=i+1u32;}
 if run(4096u32,8u32)!=0{return 2;}if run(4097u32,8u32)!=0{return 3;}
 if run(5u32,0u32)!=0{return 4;}if run(5u32,9u32)!=0{return 5;}
 if run(0u32,0u32)!=0{return 6;}
 using a=vec::<u32>();using b=vec::<u32>();if !vec_push(a,1u32){return 7;}
 match parallel_map(score,borrow a,borrow mut b,1u32){ok(n){return 8;}err(e){if e!=1u8{return 9;}}}
 return 0;
}
""")
        binary=self.root/'run';self.cmd(CLI,'build',f,'-o',binary);self.cmd(binary)
        f.write_text('fn score(x:u32)->u32{return x;} fn run(a:borrow[u32],b:borrow mut[u32])->outcome<u32,u8>{return parallel_map(score,borrow a,borrow mut b,2u32);}')
        self.assertIn(b'forbids hosted parallel2/parallel_map',self.cmd(CLI,'check',f,'--profile','core',code=1).stderr)
    def test_rejections(self):
        f=self.root/'bad.mor'
        pre='fn worker(x:u32)->u32{return x;} fn bump(x:borrow mut[u32])->u32{x[0u32]=1u32;return 1u32;} '
        base='using a=vec::<u32>();using b=vec::<u32>();'
        for body,msg in [
            (base+'let r:outcome<u32,u8> = parallel_map(worker,borrow a,borrow mut a,2u32);','conflicting borrow'),
            (base+'let r:outcome<u32,u8> = parallel_map(worker,borrow a,borrow b,2u32);','borrow argument mode'),
            (base+'let r:outcome<u32,u8> = parallel_map(worker,borrow a,borrow mut b,bump(borrow mut a));','conflicting borrow'),
            (base+'let r:outcome<u32,u8> = parallel_map(worker,borrow a,borrow mut b,bump(borrow mut b));','conflicting borrow'),
            (base+'let r:outcome<u32,u8> = parallel_map(worker,borrow a,borrow mut b,1);','expected u32'),
            ('using a=vec::<i32>();using b=vec::<u32>();let r:outcome<u32,u8> = parallel_map(worker,borrow a,borrow mut b,2u32);','borrow element type'),
            (base+'free a;let r:outcome<u32,u8> = parallel_map(worker,borrow a,borrow mut b,2u32);','was freed')]:
            f.write_text(pre+'export fn main()->i32{'+body+'return 0;}');self.assertIn(msg,self.cmd(CLI,'check',f,code=1).stderr.decode())
        for worker in ('fn worker(x:u32)->i32{return 0;}','fn worker(x:u32)->u32{return worker(x);}',
                       'fn worker(x:u32)->u32{using data=vec_u8();return x;}',
                       'import io "std:io";fn worker(x:u32)->u32{let r:i32=io.println("no");return x;}',
                       'fn helper(x:u32)->u32{return x;}fn worker(x:u32)->u32{using a=vec::<u32>();using b=vec::<u32>();let r:outcome<u32,u8> = parallel_map(helper,borrow a,borrow mut b,1u32);return x;}'):
            f.write_text(worker+'export fn main()->i32{'+base+'let r:outcome<u32,u8> = parallel_map(worker,borrow a,borrow mut b,2u32);return 0;}')
            self.assertIn(b'parallel worker',self.cmd(CLI,'check',f,code=1).stderr)
    def test_actual_threads_and_partial_spawn_transaction(self):
        c=self.root/'fixture.c';c.write_text("""#include <pthread.h>
#include <stdint.h>
#include <stdatomic.h>
#include <time.h>
#include <errno.h>
int moraine_task_parallel_map(uint32_t(*)(uint32_t),const uint32_t*,uint32_t,uint32_t*,uint32_t,uint32_t);
static atomic_int entered,completed,overlap;
static int calls,joins,fail_at,gate;
int fixture_create(pthread_t*t,const pthread_attr_t*a,void*(*f)(void*),void*p){
 if(++calls==fail_at)return EAGAIN;return pthread_create(t,a,f,p);
}
int fixture_join(pthread_t t,void**p){joins++;return pthread_join(t,p);}
static uint32_t worker(uint32_t x){
 atomic_fetch_add(&entered,1);
 if(gate){
   struct timespec wait={0,1000000};
   for(int i=0;i<2000&&atomic_load(&entered)<8;i++)nanosleep(&wait,NULL);
   if(atomic_load(&entered)>=8)atomic_store(&overlap,1);
 }
 atomic_fetch_add(&completed,1);return x*x+1;
}
static void reset(int f,int wait){calls=joins=0;fail_at=f;gate=wait;entered=completed=overlap=0;}
int main(void){
 uint32_t in[4097],out[4097];for(uint32_t i=0;i<4097;i++){in[i]=i+1;out[i]=99;}
 reset(0,1);
 if(moraine_task_parallel_map(worker,in,8,out,8,8)||calls!=8||joins!=8||!overlap||completed!=8)return 1;
 for(int i=0;i<8;i++)if(out[i]!=(uint32_t)((i+1)*(i+1)+1))return 2;
 for(int f=1;f<=8;f++){
  reset(f,0);for(int i=0;i<37;i++)out[i]=99;
  if(moraine_task_parallel_map(worker,in,37,out,37,8)!=3||calls!=f||joins!=f-1||completed!=(37*(f-1))/8)return 3;
  for(int i=0;i<37;i++)if(out[i]!=99)return 4;
 }
 reset(0,0);
 if(moraine_task_parallel_map(worker,in,37,out,37,8)||joins!=8||completed!=37)return 5;
 for(int i=0;i<37;i++)if(out[i]!=(uint32_t)((i+1)*(i+1)+1))return 6;
 reset(0,0);
 if(moraine_task_parallel_map(worker,in,3,out,3,8)||calls!=3||joins!=3)return 7;
 reset(0,0);out[0]=99;
 if(moraine_task_parallel_map(worker,in,4097,out,4097,8)!=1||
    moraine_task_parallel_map(worker,in,3,out,2,2)!=1||
    moraine_task_parallel_map(worker,in,0,out,0,0)!=2||
    moraine_task_parallel_map(worker,in,3,out,3,9)!=2||
    moraine_task_parallel_map(worker,NULL,0,NULL,0,4)||calls||joins||out[0]!=99)return 8;
 return 0;
}
""")
        obj=self.root/'task.o';self.cmd('cc','-pthread','-Dpthread_create=fixture_create','-Dpthread_join=fixture_join','-c',ROOT/'stdlib/task.c','-o',obj)
        binary=self.root/'run';self.cmd('cc','-pthread',c,obj,'-o',binary);self.cmd(binary)
    def test_native_try_cleanup_after_spawn_failure(self):
        f=self.root/'fixture.mor';f.write_text("""fn score(x:u32)->u32{return x+1u32;}
fn run()->outcome<u32,u8>{
 using a=vec::<u32>();using b=vec::<u32>();
 var i:u32=0u32;while i<8u32{if !vec_push(a,i){return err::<u32,u8>(9u8);}if !vec_push(b,0u32){return err::<u32,u8>(9u8);}i=i+1u32;}
 let done:u32=try parallel_map(score,borrow a,borrow mut b,4u32);
 return ok::<u32,u8>(done);
}
export fn scenario()->i32{
 let result:outcome<u32,u8> = run();
 match result{ok(n){if n==8u32{return 0;}return 9;}err(e){if e==3u8{return 3;}return 8;}}
}
""")
        ir=self.cmd(CLI,'ir',f).stdout.decode().replace('@free(','@fixture_free(')
        self.assertIn('moraine_task_parallel_map',ir)
        llvm=self.root/'code.ll';llvm.write_text(ir);obj=self.root/'code.o'
        if os.environ.get('MORAINE_LLVM_LIBRARY'):
            sys.path.insert(0,str(ROOT));from moraine_llvm import emit_object
            emit_object(os.environ['MORAINE_LLVM_LIBRARY'],llvm,obj,re.search(r'target triple = "([^"]+)"',ir)[1],pic=True)
        else:self.cmd('clang','-c',llvm,'-o',obj)
        task=self.root/'task.o';vec=self.root/'vector.o'
        self.cmd('cc','-pthread','-Dpthread_create=fixture_create','-Dpthread_join=fixture_join','-c',ROOT/'stdlib/task.c','-o',task)
        self.cmd('cc','-Drealloc=fixture_realloc','-Dfree=fixture_free','-c',ROOT/'stdlib/vector.c','-o',vec)
        c=self.root/'harness.c';c.write_text("""#include <pthread.h>
#include <stdlib.h>
#include <errno.h>
static void*live[3];static int allocated,dropped,bad,order[3],starts,joins,fail;
void*fixture_realloc(void*p,size_t n){if(p){bad=1;return NULL;}void*q=realloc(p,n);if(q)live[++allocated]=q;return q;}
void fixture_free(void*p){if(!p)return;int i;for(i=1;i<=allocated;i++)if(live[i]==p)break;if(i>allocated){bad=1;return;}live[i]=NULL;order[dropped++]=i;free(p);}
int fixture_create(pthread_t*t,const pthread_attr_t*a,void*(*f)(void*),void*p){if(++starts==fail)return EAGAIN;return pthread_create(t,a,f,p);}
int fixture_join(pthread_t t,void**p){joins++;return pthread_join(t,p);}
int scenario(void);
int main(void){for(int f=0;f<=4;f++){
 allocated=dropped=bad=starts=joins=0;fail=f;
 if(scenario()!=(f?3:0)||bad||allocated!=2||dropped!=2||order[0]!=2||order[1]!=1||joins!=(f?f-1:4))return f+1;
 }return 0;}
""")
        binary=self.root/'run';self.cmd('cc','-pthread',c,obj,task,vec,'-o',binary);self.cmd(binary)
    def test_lsp_fmt(self):
        f=self.root/'main.mor';source='''fn worker(x:u32)->u32{return x;}
fn run()->outcome<u32,u8>{
 using a=vec::<u32>();using b=vec::<u32>();
 let n:u32=try parallel_map(worker,borrow a,borrow mut b,4u32);
 return ok::<u32,u8>(n);
}
'''
        f.write_text(source);self.cmd(CLI,'fmt',f);before=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(before,f.read_bytes());self.cmd(CLI,'check',f)
        c=Client(self.root);self.addCleanup(c.stop);c.init(self.root);c.open(f,source);self.assertEqual(c.diag(f,1),[])
        h=c.ask('hover',f,p(source,'parallel_map',3))['result'];self.assertIn('8 threads',json.dumps(h))
        c.change(f,2,{'text':source.replace('borrow mut b','borrow mut a')})
        self.assertTrue(any('conflicting borrow' in d['message'] for d in c.diag(f,2)))
