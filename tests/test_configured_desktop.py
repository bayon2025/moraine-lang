"""Real local TLS + SDL2, explicit private inputs and separate package graph. No user files/window."""
import importlib.util,json,os,pathlib,shutil,subprocess,sys,tempfile,unittest
from unittest.mock import patch
from test_desktop import available
from test_model_client import fixture
from test_lsp import Client,p
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/'moraine';FIX=ROOT/'examples/configured-desktop'
TOKEN=fixture.FIXTURE_BEARER.removeprefix('Bearer ').encode()
spec=importlib.util.spec_from_file_location('configured_fixture',FIX/'fixture.py');configured_fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(configured_fixture)
PROMPT='你好😀é👩‍💻'
class Base(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
        self.env={**os.environ,'SDL_VIDEODRIVER':'dummy','SDL_RENDER_DRIVER':'software','SDL_AUDIODRIVER':'dummy','SDL_MAC_BACKGROUND_APP':'1'}
        self.model=self.root/'model.morpkg';self.settings=self.root/'settings.morpkg';self.pet=self.root/'pet.morpkg'
        self.cmd(CLI,'package','pack','--project',ROOT/'examples/model-client/provider','-o',self.model)
        self.cmd(CLI,'package','pack','--project',FIX/'settings','-o',self.settings)
        pet=self.root/'provider';shutil.copytree(FIX/'pet',pet)
        self.cmd(CLI,'package','install','--project',pet,'--alias','settings',self.settings)
        self.cmd(CLI,'package','install','--project',pet,'--alias','model',self.model)
        self.cmd(CLI,'package','pack','--project',pet,'-o',self.pet)
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,env=self.env,capture_output=True,timeout=60)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',r.stderr)
        self.assertNotIn(TOKEN,r.stdout+r.stderr)
        return r
    def install(self,name):
        app=self.root/name;shutil.copytree(FIX/name,app)
        if name=='zh-app':(app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,app/'main.zh').stdout)
        self.cmd(CLI,'package','install','--project',app,'--alias','pet',self.pet,self.settings,self.model)
        self.cmd(CLI,'project','lock','--project',app);return app
class Contracts(Base):
    def test_permissions_package_and_chinese_flags(self):
        app=self.install('app')
        report=json.loads(self.cmd(CLI,'project','capabilities','--project',app).stdout)
        self.assertTrue({'args','heap','file.read','file.private.read','ui.desktop','net.loopback.client','stdout'}<=set(report['required']))
        self.assertFalse({'ffi','unsafe','file.write','net.loopback'}&set(report['required']))
        manifest=app/'moraine.json';cfg=json.loads(manifest.read_text())
        for cap in ('file.private.read','ui.desktop','net.loopback.client'):
            changed={**cfg,'capabilities':[x for x in cfg['capabilities'] if x!=cap]};manifest.write_text(json.dumps(changed))
            self.assertIn(cap.encode(),self.cmd(CLI,'project','lock','--project',app,code=1).stderr)
        del cfg['capabilities'];manifest.write_text(json.dumps(cfg));self.assertIn(b'explicit capabilities',self.cmd(CLI,'project','check','--project',app,code=1).stderr)
        zh=self.install('zh-app')
        self.cmd(CLI,'zh','check','--locked','--project',zh,zh/'main.zh')
        for missing in ('--private-read','--desktop','--connect'):
            flags=[x for x in ('--private-read','--desktop','--connect') if x!=missing]
            self.assertIn(missing.encode(),self.cmd(CLI,'zh','run','--locked','--project',zh,zh/'main.zh',*flags,code=1).stderr)
        self.cmd(CLI,'zh','run','--locked','--project',zh,zh/'main.zh','--private-read','--desktop','--connect','--serve',code=1)
    def test_private_io_lsp_and_legacy_refusal(self):
        source='''import io "std:io";
export fn moraine_main(argc:i32)->i32 {
    let h:i32=io.open_private_arg(1,512u32);
    if h<0 {return 1;} return io.close(h);
}
'''
        f=self.root/'main.mor';f.write_text(source);self.cmd(CLI,'fmt',f);old=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(old,f.read_bytes())
        self.cmd(CLI,'check',f)
        c=Client(self.root);self.addCleanup(c.stop);c.init(self.root);c.open(f,source);self.assertEqual(c.diag(f,1),[])
        self.assertIn('open_private_arg',json.dumps(c.ask('hover',f,p(source,'open_private_arg',2))['result']))
        c.change(f,2,{'text':source.replace('512u32','true')});self.assertTrue(c.diag(f,2))
        (self.root/'moraine.json').write_text(json.dumps({'version':1,'name':'legacy','entry':'main.mor'}))
        self.assertIn(b'file.private.read',self.cmd(CLI,'project','check','--project',self.root,code=1).stderr)
@unittest.skipUnless(available(),'requires existing SDL2 native runtime/development ABI')
class Native(Base):
    def private_fixture(self):
        d=self.root/'private';d.mkdir(mode=0o700);fixture.certificates(d)
        self.config,self.ca,self.secret=configured_fixture.write_inputs(d,1,'fixture-echo')
        return d
    def configure(self,port,name='fixture-echo',ca=None,**extra):
        self.config.write_text(json.dumps({'model':name,'port':port,'ca_path':str(ca or self.ca),**extra},ensure_ascii=False))
        self.config.chmod(0o600)
    def args(self,config=None,ca=None,secret=None):return [config or self.config,ca or self.ca,secret or self.secret,'hidden-demo']
    def native(self):
        app=self.install('app');self.cmd(CLI,'project','build','--locked','--project',app);return app,app/'.moraine/morpetconfig'
    def expected(self):return ('state=waiting\nstate=reply\n'+json.dumps('模拟回复: '+PROMPT,ensure_ascii=False)+'\n').encode()
    def test_real_tls_native_and_chinese_configuration(self):
        d=self.private_fixture();_,exe=self.native();zh=self.install('zh-app')
        with fixture.running(d) as server:
            self.configure(server.server_port)
            self.assertEqual(self.cmd(exe,*self.args()).stdout,self.expected())
            self.assertEqual(server.requests[-1]['messages'][1]['content'],PROMPT)
            args=[CLI,'zh','run','--locked','--project',zh,zh/'main.zh','--desktop','--connect','--private-read']
            for x in self.args():args+=['--arg',x]
            self.assertEqual(self.cmd(*args).stdout,self.expected())
            self.assertEqual(server.requests[-1]['messages'][0]['content'],'合成中文角色，仅本机协议测试')
            capture=self.cmd(exe,*self.args()[:3],'hidden-capture').stdout
            header=b'P6\n480 360\n255\n';self.assertTrue(capture.startswith(header))
            pixels=capture[len(header):];self.assertEqual(len(pixels),480*360*3)
            def ink(x0,y0,x1,y1,bg):
                return sum(pixels[(y*480+x)*3:(y*480+x)*3+3]!=bg for y in range(y0,y1) for x in range(x0,x1))
            self.assertGreater(ink(28,153,452,207,bytes.fromhex('235d4c')),100)
            self.assertGreater(ink(28,249,452,323,bytes.fromhex('464f56')),100)
            self.assertEqual(server.requests[-1]['messages'][1]['content'],PROMPT)
            self.configure(server.server_port,'fixture-rate');self.assertEqual(self.cmd(exe,*self.args(),code=22).stdout,b'state=waiting\nstate=error\n')
            self.configure(server.server_port,'fixture-malformed');self.cmd(exe,*self.args(),code=24)
            self.configure(server.server_port);self.secret.write_bytes(b'fixture-wrong');self.cmd(exe,*self.args(),code=21)
            self.assertEqual(server.attempts,6)
            self.secret.write_bytes(TOKEN)
            original=fixture.Handler.emit
            def echo_secret(handler,status,body,headers=()):
                if status==200:
                    response=json.loads(body);response['choices'][0]['message']['content']=TOKEN.decode()
                    response['usage']['completion_tokens']=len(TOKEN)
                    response['usage']['total_tokens']=response['usage']['prompt_tokens']+len(TOKEN)
                    body=json.dumps(response).encode()
                return original(handler,status,body,headers)
            with patch.object(fixture.Handler,'emit',echo_secret):
                self.assertEqual(self.cmd(exe,*self.args(),code=6).stdout,b'state=waiting\n')
            self.assertEqual(server.attempts,7)
            self.assertEqual(server.traps,0)
    def test_invalid_config_and_private_file_never_contact(self):
        d=self.private_fixture();_,exe=self.native()
        with fixture.running(d) as server:
            port=server.server_port
            self.configure(port,token='do-not-read');self.cmd(exe,*self.args(),code=10)
            self.configure(port,unknown=True);self.cmd(exe,*self.args(),code=10)
            self.configure(65536);self.cmd(exe,*self.args(),code=10)
            self.configure(port,'bad/model');self.cmd(exe,*self.args(),code=10)
            self.configure(port,ca=d/'different.pem');self.cmd(exe,*self.args(),code=10)
            self.configure(port)
            original=self.config.read_text();self.config.write_text(original[:-1]+',"mo\\u0064el":"fixture-echo"}');self.cmd(exe,*self.args(),code=10)
            self.configure(port)
            self.secret.chmod(0o644);self.cmd(exe,*self.args(),code=11);self.secret.chmod(0o600)
            link=d/'link';link.symlink_to(self.secret);self.cmd(exe,*self.args(secret=link),code=11);link.unlink()
            os.link(self.secret,link);self.cmd(exe,*self.args(),code=11);link.unlink()
            special=d/'fifo';os.mkfifo(special,0o600);self.cmd(exe,*self.args(secret=special),code=11)
            self.secret.write_bytes(TOKEN+b'\n');self.cmd(exe,*self.args(),code=11)
            self.secret.write_bytes(b'a'*513);self.cmd(exe,*self.args(),code=11)
            self.secret.write_bytes(TOKEN);d.chmod(0o755)
            try:self.cmd(exe,*self.args(),code=10)
            finally:d.chmod(0o700)
            parent=self.root/'alias';parent.symlink_to(d,target_is_directory=True)
            self.cmd(exe,*self.args(config=parent/'config.json'),code=10)
            self.assertEqual(server.attempts,0)
            self.configure(port);self.assertEqual(self.cmd(exe,*self.args()).stdout,self.expected())
            self.assertEqual(server.attempts,1)
    def test_real_text_enter_backspace_close_and_mask(self):
        d=self.private_fixture();app=self.install('app')
        # The fixture alone has explicit ffi/unsafe. Application's ordinary
        # dependency is identical to the actual locked consumer.
        manifest=app/'moraine.json';cfg=json.loads(manifest.read_text())
        cfg['capabilities']+=['ffi','unsafe'];manifest.write_text(json.dumps(cfg))
        link=self.root/'inject.c'
        link.write_text('#include "'+str(ROOT/'stdlib/desktop_abi.h')+'"\n#include <string.h>\n'
            'extern SDL_Window *SDL_GetWindowFromID(Uint32);\n'
            'int fixture_events(int close_only){SDL_Event e;memset(&e,0,sizeof e);Uint32 id=0;'
            'for(Uint32 i=1;i<64;i++)if(SDL_GetWindowFromID(i)){id=i;break;}if(!id)return -1;'
            'if(close_only){e.type=SDL_WINDOWEVENT;e.window.windowID=id;e.window.event=SDL_WINDOWEVENT_CLOSE;return SDL_PushEvent(&e);}'
            'e.type=SDL_TEXTINPUT;e.text.windowID=id;strcpy(e.text.text,"你好😀é👩‍💻X");if(SDL_PushEvent(&e)!=1)return -1;'
            'memset(&e,0,sizeof e);e.type=SDL_KEYDOWN;e.key.windowID=id;e.key.keysym.sym=8;if(SDL_PushEvent(&e)!=1)return -1;'
            'e.key.keysym.sym=13;return SDL_PushEvent(&e);}\n')
        source=app/'main.mor';source.write_text("""import pet "pkg:pet";import desk "std:desktop";import io "std:io";
extern "C" fn fixture_events(close_only:i32)->i32;
fn work(argc:i32,window:i32)->i32 {
            using initial=string_utf8();using system=string_utf8();if !str_append(system,"事件测试") {return 2;}
            using mask=alloc_u8(4u32);mask[0u32]=1u8;mask[1u32]=2u8;
            if desk.clear(window,255u32)!=0 {return 3;}
            if desk.blit_mask(window,0,0,2,2,borrow mask,4294967295u32)>=0 {return 4;}
            if desk.pixel(window,0,0)!=255i64 {return 5;}
            mask[1u32]=0u8;
            if desk.blit_mask(window,479,359,2,2,borrow mask,4294967295u32)>=0 {return 6;}
            if desk.blit_mask(window,0,0,2,2,borrow mask,4294967295u32)!=0 {return 7;}
            if desk.pixel(window,0,0)!=4294967295i64 {return 8;}
            if desk.text_input(window,true)!=0 {return 9;}
            unsafe {if fixture_events(0)!=1 {return 10;}}
            let status:i32=pet.configured_session(argc,window,borrow system,borrow initial,30);
            if status!=0 {return status;}
            if desk.text_input(window,true)!=0 {return 11;}
            unsafe {if fixture_events(1)!=1 {return 12;}}
            let close_status:i32=pet.configured_session(argc,window,borrow system,borrow initial,30);
            if close_status!=8 {return 13;}
            return 0;
}
export fn moraine_main(argc:i32)->i32 {
    using title=string_utf8();if !str_append(title,"fixture") {return 2;}
    let window:i32=desk.open(borrow title,480,360,true);if window<0 {return 3;}
    let status:i32=work(argc,window);
    if desk.close(window)!=0 {return 4;} return status;
}
""")
        self.cmd(CLI,'project','lock','--project',app)
        exe=self.root/'events';runner='''import sys,pathlib
sys.path.insert(0,sys.argv[1]);import moraine
from moraine_packages import read_json,resolve_project
root=pathlib.Path(sys.argv[2]);manifest=root/'moraine.json'
graph=resolve_project(manifest,read_json(manifest),locked=True)
sys.exit(moraine.main(['build',str(root/'main.mor'),'--link',sys.argv[3],'-o',sys.argv[4]],package_graph=graph))
'''
        self.cmd(sys.executable,'-c',runner,ROOT,app,link,exe)
        with fixture.running(d) as server:
            self.configure(server.server_port)
            self.assertEqual(self.cmd(exe,*self.args()).stdout,self.expected())
            self.assertEqual(server.attempts,1)
            self.assertEqual(server.requests[0]['messages'][1]['content'],PROMPT)
    def test_async_real_window_cancel_resend_repeat_and_close(self):
        import queue,threading,time
        d=self.private_fixture();app=self.install('app')
        manifest=app/'moraine.json';cfg=json.loads(manifest.read_text())
        cfg['capabilities']+=['ffi','unsafe'];manifest.write_text(json.dumps(cfg))
        link=self.root/'async_events.c'
        link.write_text('#include "'+str(ROOT/'stdlib/desktop_abi.h')+'"\n'+r'''
#include <pthread.h>
#include <stdio.h>
#include <string.h>
extern SDL_Window *SDL_GetWindowFromID(Uint32);
static pthread_t worker; static Uint32 window; static int mode;
static int key(int sym){SDL_Event e;memset(&e,0,sizeof e);e.type=SDL_KEYDOWN;e.key.windowID=window;e.key.keysym.sym=sym;return SDL_PushEvent(&e)==1;}
static int input(const char *s){SDL_Event e;memset(&e,0,sizeof e);e.type=SDL_TEXTINPUT;e.text.windowID=window;strcpy(e.text.text,s);return SDL_PushEvent(&e)==1;}
static int click(int x,int y){SDL_Event e;memset(&e,0,sizeof e);e.type=SDL_MOUSEBUTTONUP;e.button.windowID=window;e.button.button=1;e.button.x=x;e.button.y=y;return SDL_PushEvent(&e)==1;}
static int shut(void){SDL_Event e;memset(&e,0,sizeof e);e.type=SDL_WINDOWEVENT;e.window.windowID=window;e.window.event=SDL_WINDOWEVENT_CLOSE;return SDL_PushEvent(&e)==1;}
static void *events(void *unused){(void)unused;
  /* Test-only control pipe. The parent advances only after it has observed
     the real TLS request and the app's acknowledged state, never based on
     a sleep measured from process/window startup. */
  int c=getchar();
  if(mode==2){
    if(c!='n'||!key(27)||!input("第二次X")||!key(8)||!click(375,132))return (void*)1;
    if(getchar()!='r'||!click(435,132)||!input("新对话")||!click(375,132))return (void*)1;
    if(getchar()!='q'||!shut())return (void*)1;
  } else if(mode==1){
    if(c!='q'||!shut())return (void*)1;
  } else {
    if(c!='c'||!click(375,132))return (void*)1;
    if(getchar()!='s'||!click(375,132))return (void*)1;
  }
  return 0;
}
int fixture_async_events(int choice){mode=choice;window=0;
  for(Uint32 i=1;i<64;i++)if(SDL_GetWindowFromID(i)){window=i;break;}
  if(!window||!input("你好😀é👩‍💻")||!key(13))return -1;
  return pthread_create(&worker,0,events,0);
}
int fixture_async_join(void){void *result=0;return pthread_join(worker,&result)||result!=0;}
''')
        (app/'main.mor').write_text(r'''import pet "pkg:pet";import desk "std:desktop";import io "std:io";
extern "C" fn fixture_async_events(choice:i32)->i32;
extern "C" fn fixture_async_join()->i32;
fn work(argc:i32,w:i32)->i32 {
    using initial=string_utf8();using system=string_utf8();
    if !str_append(system,"事件测试") {return 2;}
    if desk.text_input(w,true)!=0 {return 3;}
    var mode:i32=0;
    if io.arg_is(4,"close") {mode=1;}
    if io.arg_is(4,"repeat") {mode=2;}
    unsafe {if fixture_async_events(mode)!=0 {return 4;}}
    var status:i32=0;
    if mode==2 {status=pet.configured_interactive(argc,w,borrow system,borrow initial,100);}
    else {status=pet.configured_session(argc,w,borrow system,borrow initial,100);}
    unsafe {if fixture_async_join()!=0 {return 5;}}
    if mode!=0 {
        if status!=8 {return 6;} return 0;
    }
    return status;
}
export fn moraine_main(argc:i32)->i32 {
    using title=string_utf8();if !str_append(title,"async fixture") {return 2;}
    let w:i32=desk.open(borrow title,480,360,true);if w<0 {return 3;}
    let status:i32=work(argc,w);if desk.close(w)!=0 {return 4;} return status;
}
''')
        self.cmd(CLI,'project','lock','--project',app)
        exe=self.root/'async-events'
        runner='''import sys,pathlib
sys.path.insert(0,sys.argv[1]);import moraine
from moraine_packages import read_json,resolve_project
root=pathlib.Path(sys.argv[2]);manifest=root/'moraine.json'
graph=resolve_project(manifest,read_json(manifest),locked=True)
sys.exit(moraine.main(['build',str(root/'main.mor'),'--link',sys.argv[3],'-o',sys.argv[4]],package_graph=graph))
'''
        self.cmd(sys.executable,'-c',runner,ROOT,app,link,exe)
        # Observe request receipt before allowing cancellation or window close.
        # A delayed font initialization used to race a fixed 850ms click:
        # libcurl could be cancelled before the server saw a first request,
        # incorrectly making the *resend* the fixture's slow-once request.
        requests=queue.Queue()
        class ObservedRequests(list):
            def append(self,value):
                super().append(value)
                requests.put(value)
        def run(mode):
            start=time.monotonic()
            output=bytearray();lines=queue.Queue()
            with tempfile.TemporaryFile() as errors:
                proc=subprocess.Popen([str(exe),*map(str,self.args()[:3]),mode],cwd=self.root,env=self.env,
                                      stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=errors)
                def read_lines():
                    for line in proc.stdout:
                        output.extend(line)
                        lines.put(line)
                    lines.put(None)
                reader=threading.Thread(target=read_lines,daemon=True);reader.start()
                def line(expected):
                    try: actual=lines.get(timeout=5)
                    except queue.Empty: self.fail(f'{mode}: timed out waiting for {expected!r}')
                    self.assertEqual(actual,expected)
                def send(value):
                    proc.stdin.write(value);proc.stdin.flush()
                def received():
                    try: return requests.get(timeout=5)
                    except queue.Empty: self.fail(f'{mode}: expected TLS request was not received')
                def reply(expected):
                    line(b'state=waiting\n');received()
                    line(b'state=reply\n');line(json.dumps('模拟回复: '+expected,ensure_ascii=False).encode()+b'\n')
                try:
                    if mode=='repeat':
                        reply(PROMPT);send(b'n')
                        reply('第二次');send(b'r')
                        reply('新对话');send(b'q')
                    else:
                        line(b'state=waiting\n');received()
                        if mode=='close':
                            send(b'q')
                        else:
                            cancel_start=time.monotonic();send(b'c')
                            line(b'state=cancelled\n')
                            # This measures actual cancellation acknowledgement,
                            # including SDL event handling and rendering, not the
                            # artificial pause of the old event injector.
                            self.assertLess(time.monotonic()-cancel_start,0.75)
                            send(b's');reply(PROMPT)
                    self.assertEqual(proc.wait(timeout=5),0)
                finally:
                    if proc.poll() is None: proc.kill();proc.wait()
                    proc.stdin.close();reader.join(timeout=5);proc.stdout.close()
                errors.seek(0);stderr=errors.read()
                self.assertNotIn(TOKEN,bytes(output)+stderr)
                self.assertNotIn(b'Traceback',stderr)
                self.assertFalse(reader.is_alive())
                return bytes(output),time.monotonic()-start
        with fixture.running(d) as server:
            server.requests=ObservedRequests()
            self.configure(server.server_port,'fixture-slow-once')
            out,elapsed=run('cancel')
            self.assertEqual(out,b'state=waiting\nstate=cancelled\n'+self.expected())
            self.assertLess(elapsed,2.7)
            self.assertEqual([r['messages'][1]['content'] for r in server.requests],[PROMPT,PROMPT])
            self.configure(server.server_port,'fixture-timeout')
            out,elapsed=run('close')
            self.assertEqual(out,b'state=waiting\n');self.assertLess(elapsed,2.7)
            self.assertEqual(server.attempts,3)
            self.configure(server.server_port)
            out,elapsed=run('repeat')
            self.assertEqual(out,self.expected()+('state=waiting\nstate=reply\n'+json.dumps('模拟回复: 第二次',ensure_ascii=False)+'\nstate=waiting\nstate=reply\n'+json.dumps('模拟回复: 新对话',ensure_ascii=False)+'\n').encode())
            self.assertEqual(server.attempts,6)
            self.assertEqual(server.requests[-2]['messages'],[{'role':'system','content':'事件测试'},{'role':'user','content':PROMPT},{'role':'assistant','content':'模拟回复: '+PROMPT},{'role':'user','content':'第二次'}])
            self.assertEqual(server.requests[-1]['messages'],[{'role':'system','content':'事件测试'},{'role':'user','content':'新对话'}])
