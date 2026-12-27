"""Actual bounded libcurl multi transport, ownership/cancellation and TLS timing."""
import json,os,pathlib,subprocess,tempfile,time,unittest
from test_http_client import fixture
from test_model_client import fixture as model_fixture
from test_lsp import Client,p
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/'moraine'
TOKEN=model_fixture.FIXTURE_BEARER.removeprefix('Bearer ')
class AsyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.root=pathlib.Path(cls.temp.name).resolve()
        cls.certs=cls.root/'certs';cls.certs.mkdir(mode=0o700);fixture.certificates(cls.certs)
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def setUp(self):
        td=tempfile.TemporaryDirectory(dir=self.root);self.addCleanup(td.cleanup);self.work=pathlib.Path(td.name)
    def cmd(self,*args,code=0,env=None):
        r=subprocess.run(list(map(str,args)),cwd=self.work,env=env,capture_output=True,timeout=60)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',r.stderr)
        self.assertNotIn(TOKEN.encode(),r.stdout+r.stderr)
        return r
    def build(self,source):
        src=self.work/'main.mor';src.write_text(source);exe=self.work/'probe';self.cmd(CLI,'build',src,'-o',exe);return exe
    def args(self,server,ca=None):return [server.server_port,ca if ca is not None else (self.certs/'ca.pem').read_text()]
    def test_two_real_tls_tasks_cancel_take_capacity_and_copy(self):
        source='''import c "std:httpclient";import io "std:io";import text "std:text";import clock "std:time";
fn wait(h:i32)->i32 {
    var i:i32=0;while i<120 {
        let state:i32=c.poll(h,30);
        if state!=0{return state;}
        i=i+1;
    } return -1;
}
export fn moraine_main(argc:i32)->i32 {
    using raw=alloc_u8(16384u32);let n:u32=io.read_arg(argc,1,borrow mut raw);
    var port:i32=0;match text.parse_i32(borrow raw,0u32,n){ok(v){port=v;}err(e){return 1;}}
    let size:u32=io.read_arg(argc,2,borrow mut raw);
    using ca=string_utf8();if !str_append(ca,borrow raw,size){return 2;}
    using path=string_utf8();using body=string_utf8();
    if !str_append(path,"/slow"){return 3;}
    var slow:i32=0;match c.start(true,false,port,borrow path,borrow body,borrow ca){ok(h){slow=h;}err(e){return 4;}}
    using pending=c.take(slow);match move pending {ok(r){return 5;}err(e){if e!=9u8{return 6;}}}
    str_clear(path);if !str_append(path,"/echo"){return 7;}
    if !str_append(body,"{\\"text\\":\\"你好😀é👩‍💻\\"}"){return 8;}
    var fast:i32=0;match c.start(true,true,port,borrow path,borrow body,borrow ca){ok(h){fast=h;}err(e){return 9;}}
    match c.start(true,true,port,borrow path,borrow body,borrow ca){ok(h){return 10;}err(e){if e!=11u8{return 11;}}}
    // Every borrowed input is changed after start. Copied request still correct.
    str_clear(path);str_clear(body);str_clear(ca);
    var before:u64=0u64;var after:u64=0u64;
    match clock.monotonic_ms(){ok(t){before=t;}err(e){return 12;}}
    if c.poll(slow,0)!=0{return 13;}
    match clock.monotonic_ms(){ok(t){after=t;}err(e){return 14;}}
    if after-before>1000u64{return 15;}
    if wait(fast)!=1{return 16;}
    using ready=c.take(fast);match move ready {ok(r){
        if r.status!=200{return 17;}
        match io.write_chunk(1,borrow r.body,len(r.body)){ok(k){}err(e){return 18;}}
    }err(e){return 19;}}
    if io.println("")!=0{return 20;}
    if c.poll(fast,0)>=0{return 21;}
    if c.cancel(slow)!=0{return 22;}
    if c.cancel(slow)!=0{return 23;}
    if c.poll(slow,0)!=1{return 24;}
    using stopped=c.take(slow);match move stopped {ok(r){return 25;}err(e){if e!=8u8{return 26;}}}
    if c.close(slow)>=0{return 27;}
    if !str_append(ca,borrow raw,size){return 28;}
    if !str_append(path,"/health"){return 29;}
    var next:i32=0;match c.start(true,false,port,borrow path,borrow body,borrow ca){ok(h){next=h;}err(e){return 30;}}
    if next==slow{return 31;}if next==fast{return 32;}
    // Ordinary synchronous transport remains independent while a task exists.
    using sync=c.request(true,false,port,borrow path,borrow body,borrow ca);
    match move sync {ok(r){if r.status!=200{return 33;}}err(e){return 34;}}
    if wait(next)!=1{return 35;}
    using again=c.take(next);match move again {ok(r){if r.status!=200{return 36;}}err(e){return 37;}}
    if c.poll(next,0)>=0{return 38;}
    return 0;
}
'''
        exe=self.build(source)
        with fixture.running(self.certs,'valid') as server:
            started=time.monotonic();r=self.cmd(exe,*self.args(server));elapsed=time.monotonic()-started
            self.assertEqual(json.loads(r.stdout),{'text':'回声: 你好😀é👩‍💻'})
            self.assertLess(elapsed,2.0)
            self.assertIn(('GET','/slow'),server.seen)
            self.assertEqual(server.seen.count(('POST','/echo')),1);self.assertEqual(server.seen.count(('GET','/health')),2)
    def test_slow_timeout_and_no_network_on_dormant_or_close(self):
        source='''import c "std:httpclient";import io "std:io";import text "std:text";
export fn moraine_main(argc:i32)->i32 {
    using raw=alloc_u8(16384u32);let n:u32=io.read_arg(argc,1,borrow mut raw);
    var port:i32=0;match text.parse_i32(borrow raw,0u32,n){ok(v){port=v;}err(e){return 1;}}
    let size:u32=io.read_arg(argc,2,borrow mut raw);using ca=string_utf8();
    if !str_append(ca,borrow raw,size){return 2;}
    using path=string_utf8();using empty=string_utf8();if !str_append(path,"/slow"){return 3;}
    var handle:i32=0;match c.start(true,false,port,borrow path,borrow empty,borrow ca){ok(h){handle=h;}err(e){return 4;}}
    if io.arg_is(3,"close"){if c.close(handle)!=0{return 5;}if c.poll(handle,0)>=0{return 6;}return 0;}
    var i:i32=0;var state:i32=0;
    while i<100 { if state==0 {state=c.poll(handle,50);}i=i+1; }
    if state!=1{return 7;}
    using done=c.take(handle);match move done{ok(r){return 8;}err(e){if e!=3u8{return 9;}}}
    if c.close(handle)>=0{return 10;} return 0;
}
'''
        exe=self.build(source)
        with fixture.running(self.certs,'valid') as server:
            self.cmd(exe,*self.args(server),'close');self.assertFalse(server.seen)
            t=time.monotonic();self.cmd(exe,*self.args(server),'wait');elapsed=time.monotonic()-t
            self.assertGreater(elapsed,2.0);self.assertLess(elapsed,4.5);self.assertEqual(server.seen,[('GET','/slow')])
        # Native internal fixture checks slot/header copies wiped on cancel, no
        # background work before poll, main-thread guard and expired idle task.
        src=self.work/'lifetime.c';src.write_text('#include "'+str(ROOT/'stdlib/httpclient.c')+'"\n'+r'''
#include <assert.h>
static void put(int kind,const char *value){for(;*value;value++)assert(moraine_client_byte(kind,(unsigned char)*value)==0);}
static int zero(const void *ptr,size_t n){const unsigned char*p=ptr;while(n--)if(*p++)return 0;return 1;}
static void *foreign(void*p){assert(moraine_client_async_poll(*(int*)p,0)==STALE);return NULL;}
int main(int argc,char**argv){
 if(argc!=3)return 1;
 FILE *f=fopen(argv[2],"rb");assert(f);
 char ca[CA_CAP+1];size_t n=fread(ca,1,CA_CAP,f);assert(n>0&&feof(f));fclose(f);ca[n]=0;
 put(1,"/echo");put(2,"{}");put(3,ca);put(4,"synthetic-ephemeral");
 int h=moraine_client_async_start(1,1,atoi(argv[1]));assert(h>0&&zero(&stage,sizeof stage));
 struct slot *s=lookup(h);assert(s&&s->request.authnode&&strstr(s->request.authnode->data,"synthetic-ephemeral"));
 assert(zero(s->request.data.token,sizeof s->request.data.token));
 pthread_t t;assert(!pthread_create(&t,NULL,foreign,&h));assert(!pthread_join(t,NULL));
 assert(moraine_client_async_cancel(h)==0);
 assert(s->state==2&&s->result==CANCELLED&&!s->request.easy&&!s->request.headers&&zero(&s->request.data,sizeof s->request.data)&&zero(&s->request.flow,sizeof s->request.flow));
 assert(moraine_client_async_close(h)==0&&!lookup(h));
 put(1,"/health");put(3,ca);int dormant=moraine_client_async_start(1,0,atoi(argv[1]));assert(dormant>0&&dormant!=h);
 struct timespec pause={3,100000000};nanosleep(&pause,NULL);
 assert(moraine_client_async_poll(dormant,0)==1);
 assert(moraine_client_async_result(dormant)==-3);
 assert(moraine_client_async_close(dormant)==0);
 return 0;
}
''')
        probe=self.work/'lifetime';self.cmd('cc',src,'-lcurl','-pthread','-o',probe)
        with fixture.running(self.certs,'valid') as server:
            self.cmd(probe,server.server_port,self.certs/'ca.pem');self.assertFalse(server.seen)
    def test_capability_and_pure_worker_rejection(self):
        source='''import c "std:httpclient";
export fn moraine_main(argc:i32)->i32 {
    using path=string_utf8();using e=string_utf8();
    if !str_append(path,"/health"){return 1;}
    match c.start(false,false,12345,borrow path,borrow e,borrow e){ok(h){return c.close(h);}err(e){return 2;}}
}
'''
        f=self.work/'main.mor';f.write_text(source);m=self.work/'moraine.json'
        cfg={'version':1,'entry':'main.mor','name':'async','capabilities':['heap','net.loopback.client']};m.write_text(json.dumps(cfg))
        self.cmd(CLI,'project','lock','--project',self.work)
        report=json.loads(self.cmd(CLI,'project','capabilities','--project',self.work).stdout)
        self.assertEqual(report['required'],['heap','net.loopback.client'])
        cfg['capabilities']=['heap'];m.write_text(json.dumps(cfg));self.assertIn(b'net.loopback.client',self.cmd(CLI,'project','lock','--project',self.work,code=1).stderr)
        m.unlink();self.cmd(CLI,'fmt',f);old=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(old,f.read_bytes())
        client=Client(self.work);self.addCleanup(client.stop);client.init(self.work);client.open(f,source);self.assertEqual(client.diag(f,1),[])
        self.assertIn('start',json.dumps(client.ask('hover',f,p(source,'start',2))['result']))
        f.write_text('''import c "std:httpclient";
fn worker(x:u32)->u32 {let status:i32=c.poll(2,0);return x;}
export fn moraine_main(argc:i32)->i32 {let r:outcome<u64,u8> = parallel2(worker,1u32,2u32);return 0;}
''')
        self.assertIn(b'parallel worker',self.cmd(CLI,'check',f,code=1).stderr)
