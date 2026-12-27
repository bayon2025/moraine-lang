import pathlib
import subprocess
import shutil
import tempfile
import unittest
import json

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/"moraine"

class ParallelTests(unittest.TestCase):
    def cmd(self,*args,code=0):
        p=subprocess.run([str(x) for x in args],capture_output=True,timeout=30)
        self.assertEqual(p.returncode,code,p.stderr.decode(errors="replace"))
        return p.stdout,p.stderr

    def test_native_parallel_and_repeated_cleanup(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td);project=root/"demo";shutil.copytree(ROOT/"examples/mortask",project)
            self.cmd(CLI,"project","lock","--project",project)
            self.assertIn(b"PASS compare-sequential",self.cmd(CLI,"project","test","--locked","--project",project)[0])
            source=root/"repeat.mor"
            source.write_text('''fn worker(x:u32)->u32 {return x+x;}
export fn main()->i32 {
 var i:u32=0u32;
 while i<100u32 {
  match parallel2(worker,i,4294967295u32) {
   ok(pair) { if task_first(pair)!=i+i {return 1;} if task_second(pair)!=4294967294u32 {return 2;} }
   err(reason) {return 3;}
  }
  i=i+1u32;
 }
 return 0;
}
''')
            self.cmd(CLI,"build",source,"-o",root/"probe")
            self.cmd(root/"probe")
            self.assertIn(b"forbids hosted parallel2",self.cmd(CLI,"check",source,"--profile","core",code=1)[1])

    def test_reject_effectful_recursive_and_wrong_signature_workers(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/"main.mor"
            main='export fn main()->i32 { match parallel2(worker,1u32,2u32) { ok(pair){return 0;} err(e){return 1;} } }'
            cases=[
             'fn worker(x:u32)->i32{return 0;}',
             'fn worker(x:u32)->u32{return worker(x);}',
             'fn worker(x:u32)->u32{using b=vec_u8();return x;}',
             'extern "C" fn outside(x:u32)->u32; fn worker(x:u32)->u32{unsafe{return outside(x);}}',
             'import io "std:io"; fn inner(x:u32)->u32{let r:i32=io.println("no");return x;} fn worker(x:u32)->u32{return inner(x);}',
             'fn inner(x:u32)->u32 {return x;} fn worker(x:u32)->u32{match parallel2(inner,x,x){ok(pair){return task_first(pair);}err(e){return x;}}}',
            ]
            for body in cases:
                f.write_text(body+main)
                self.assertIn(b"parallel worker",self.cmd(CLI,"check",f,code=1)[1])
            (p/"bad.mor").write_text('import io "std:io"; pub fn bad<T>(x:T)->T{let r:i32=io.println("no");return x;}')
            f.write_text('import m "bad.mor"; fn worker(x:u32)->u32{return m.bad::<u32>(x);}'+main)
            self.assertIn(b"parallel worker",self.cmd(CLI,"check",f,code=1)[1])

    def test_capability_denial_no_effect_laundering(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);shutil.copytree(ROOT/"examples/mortask",p/"demo")
            manifest=p/"demo/moraine.json";config=json.loads(manifest.read_text())
            config["capabilities"].remove("task.parallel");manifest.write_text(json.dumps(config))
            report=json.loads(self.cmd(CLI,"project","capabilities","--project",p/"demo")[0])
            self.assertEqual(report["missing"],["task.parallel"])
            self.assertIn(b"missing capabilities",self.cmd(CLI,"project","build","--project",p/"demo",code=1)[1])

    def test_real_thread_overlap_and_spawn_failure_cleanup(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td);fixture=root/"fixture.c"
            fixture.write_text(r'''
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <time.h>
#include <errno.h>
int32_t moraine_task_parallel2(uint32_t (*)(uint32_t),uint32_t,uint32_t,uint64_t*);
atomic_int entered, completed, overlap;
int calls,joins,fail_at;
int fixture_create(pthread_t *t,const pthread_attr_t *a,void *(*f)(void*),void *p) {
    if (++calls==fail_at) return EAGAIN;
    return pthread_create(t,a,f,p);
}
int fixture_join(pthread_t t,void **p) { ++joins; return pthread_join(t,p); }
uint32_t worker(uint32_t x) {
    atomic_fetch_add(&entered,1);
    if (!fail_at) {
        struct timespec wait={0,1000000};
        for(int i=0;i<1000 && atomic_load(&entered)<2;i++) nanosleep(&wait,NULL);
        if(atomic_load(&entered)==2) atomic_store(&overlap,1);
    }
    atomic_fetch_add(&completed,1);return x+1;
}
int main(void) {
    uint64_t pair=0;
    if(moraine_task_parallel2(worker,4,9,&pair) || !overlap || completed!=2 || joins!=2 ||
       (uint32_t)pair!=5 || (uint32_t)(pair>>32)!=10) return 1;
    calls=joins=0;entered=completed=0;fail_at=2;pair=99;
    if(moraine_task_parallel2(worker,4,9,&pair)!=2 || joins!=1 || completed!=1 || pair!=99) return 2;
    calls=joins=0;entered=completed=0;fail_at=1;
    if(moraine_task_parallel2(worker,4,9,&pair)!=1 || joins || completed || pair!=99) return 3;
    return 0;
}
''')
            self.cmd("cc","-pthread","-Dpthread_create=fixture_create","-Dpthread_join=fixture_join","-c",ROOT/"stdlib/task.c","-o",root/"task.o")
            self.cmd("cc","-pthread",fixture,root/"task.o","-o",root/"fixture");self.cmd(root/"fixture")
