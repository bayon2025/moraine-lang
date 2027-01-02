"""Real optional SDL2 software canvas and events; never open a visible user window."""
import ctypes.util,json,os,pathlib,shlex,shutil,subprocess,sys,tempfile,unittest
from test_lsp import Client,p
import test_zh_stdlib as zh
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/'moraine';FIX=ROOT/'examples/desktop-canvas'
def available():
    if sys.platform=='darwin':
        pkg=shutil.which('pkg-config')
        return bool(pkg and subprocess.run([pkg,'--exists','sdl2']).returncode==0)
    return sys.platform.startswith('linux') and ctypes.util.find_library('SDL2-2.0')=='libSDL2-2.0.so.0'
class Base(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
        self.env={**os.environ,'SDL_VIDEODRIVER':'dummy','SDL_RENDER_DRIVER':'software','SDL_AUDIODRIVER':'dummy','SDL_MAC_BACKGROUND_APP':'1'}
        self.archive=self.root/'canvas.morpkg';self.cmd(CLI,'package','pack','--project',FIX/'provider','-o',self.archive)
    def cmd(self,*args,code=0,env=None):
        run=subprocess.run(list(map(str,args)),cwd=self.root,env=env or self.env,capture_output=True,timeout=50)
        self.assertEqual(run.returncode,code,run.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',run.stderr);return run
    def install(self,name):
        app=self.root/name;shutil.copytree(FIX/name,app)
        if name=='zh-app':
            (app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,app/'main.zh').stdout)
        self.cmd(CLI,'package','install','--project',app,'--alias','canvas',self.archive)
        self.cmd(CLI,'project','lock','--project',app);return app
class DesktopContract(Base):
    def test_lock_capability_and_chinese_confirmation(self):
        app=self.install('app')
        self.cmd(CLI,'project','check','--locked','--project',app)
        report=json.loads(self.cmd(CLI,'project','capabilities','--project',app).stdout)
        self.assertIn('ui.desktop',report['required']);self.assertFalse({'ffi','unsafe','net.loopback','file.write'}&set(report['required']))
        manifest=app/'moraine.json';cfg=json.loads(manifest.read_text());cfg['capabilities'].remove('ui.desktop');manifest.write_text(json.dumps(cfg))
        self.assertIn(b'ui.desktop',self.cmd(CLI,'project','lock','--project',app,code=1).stderr)
        del cfg['capabilities'];manifest.write_text(json.dumps(cfg))
        self.assertIn(b'explicit capabilities',self.cmd(CLI,'project','check','--project',app,code=1).stderr)
        zh=self.install('zh-app')
        self.cmd(CLI,'zh','check','--locked','--project',zh,zh/'main.zh')
        self.assertIn(b'--desktop',self.cmd(CLI,'zh','run','--locked','--project',zh,zh/'main.zh',code=1).stderr)
        self.cmd(CLI,'zh','run','--desktop','--connect','--locked','--project',zh,zh/'main.zh',code=1)
    def test_lsp_and_fmt_profile(self):
        source='''import desk "std:desktop";
export fn moraine_main(argc:i32)->i32 {
    using title=string_utf8();
    let h:i32=desk.open(borrow title,320,180,true);
    if h<0 {return 1;}
    return desk.close(h);
}
'''
        f=self.root/'main.mor';f.write_text(source);self.cmd(CLI,'fmt',f);old=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(old,f.read_bytes())
        self.cmd(CLI,'check',f);self.cmd(CLI,'check',f,'--profile','core',code=1)
        c=Client(self.root);self.addCleanup(c.stop);c.init(self.root);c.open(f,source);self.assertEqual(c.diag(f,1),[])
        self.assertIn('open',json.dumps(c.ask('hover',f,p(source,'open',2))['result']))
        c.change(f,2,{'text':source.replace('borrow title','title')});self.assertTrue(any('borrow' in d['message'] for d in c.diag(f,2)))
@unittest.skipUnless(available(),'requires existing SDL2 runtime / macOS SDL2 development ABI; no install')
class DesktopNative(Base):
    def run_panel(self,name,source):
        app,path=zh.ChineseStdlibTests.project(self,name,source,['heap','ui.desktop'])
        self.cmd(CLI,'zh','run','--desktop','--project',app,'--locked',path)

    def panel_frame(self):
        source=(ROOT/'examples/zh-systems/controls.zh').read_text().replace('360, 200, 假','360, 200, 真')
        before,loop=source.split('    当 空闲 < 150\n')
        frame=loop.split('        设 事件:')[0]
        return before+''.join(row[4:] for row in frame.splitlines(True))+'    返回 桌面.关闭(窗口)\n'

    def test_control_loop(self):
        source=(ROOT/'examples/zh-systems/controls.zh').read_text()
        app,path=zh.ChineseStdlibTests.project(self,'panel',source,['heap','ui.desktop'])
        run=[CLI,'zh','run','--project',app,'--locked',path]
        for flags in [('--desktop-seconds','10'),('--desktop','--desktop-seconds','301')]:
            self.assertIn(b'--desktop-seconds',self.cmd(*run,*flags,code=1).stderr)
        self.cmd(*run,'--desktop','--desktop-seconds','25')

    def test_panel_replay(self):
        # Exercise the sample's actual state transitions with deterministic inputs.
        source=(ROOT/'examples/zh-systems/controls.zh').read_text()
        events=[(2,32,0,0,0),(2,9,0,0,0),(2,1073741903,0,0,0),
                (4,0,90,160,1),(7,0,350,160,1),(8,0,0,0,0),
                (7,0,80,160,1),(4,0,30,150,1),(2,27,0,0,0)]
        source=source.replace('    当 空闲','    设 步 = 0\n    当 空闲')
        source=source.replace('        设 事件: 整数 = 桌面.控件事件(窗口, 100)',
            '        步 += 1\n        若 步 == 4 且 (亮度 != 51 或 开启)\n            返回 20\n        设 事件 = 模拟事件(步)')
        helpers=[]
        for index,name in enumerate(['事件','按键','横坐标','纵坐标','鼠标键']):
            source=source.replace('桌面.'+name+'(窗口)','模拟'+name+'(步)')
            helpers.append('函数 模拟'+name+'(步骤: 整数) 返回 整数')
            for n,row in enumerate(events,1):
                helpers.append(f'    若 步骤 == {n}\n        返回 {row[index]}')
            helpers.append('    返回 -1')
        source=source.replace('函数 主()', '\n'.join(helpers)+'\n函数 主()').replace('    返回 桌面.关闭',
            '    若 !开启 或 拖动 或 焦点 != 0 或 亮度 != 100 或 步 != 9\n        返回 21\n    返回 桌面.关闭')
        self.run_panel('replay',source)

    def test_checkbox(self):
        source=self.panel_frame()
        self.run_panel('checks',source.replace('    若 桌面.呈现',"""    若 !桌面.命中复选框(24, 144, 32, 24, 144) 或 桌面.命中复选框(24, 144, 32, 56, 145)
        返回 9
    若 桌面.切换焦点(0, 3, 真) != 2 或 桌面.切换焦点(2, 3, 假) != 0
        返回 10
    若 桌面.像素(窗口, 40, 160) != 1022081791i64 或 桌面.像素(窗口, 24, 144) != 1022081791i64
        返回 11
    若 桌面.复选框(窗口, 24, 144, 32, 假, 假, 859985919u32, 1022081791u32) != 0 或 桌面.像素(窗口, 40, 160) != 859985919i64
        返回 12
    若 桌面.呈现"""))

    def test_slider(self):
        source=self.panel_frame()
        self.run_panel('slider',source.replace('    若 桌面.呈现',"""    若 桌面.滑块值(80, 256, -1) != 0 或 桌面.滑块值(80, 256, 208) != 50 或 桌面.滑块值(80, 256, 360) != 100
        返回 10
    若 桌面.滑块值(80, 1, 88) != -1 或 桌面.滑块(窗口, 80, 148, 256, 101, 假, 0u32, 0u32) != -1
        返回 11
    若 桌面.像素(窗口, 208, 154) != 1022081791i64 或 桌面.像素(窗口, 332, 158) != 859985919i64
        返回 12
    若 桌面.呈现"""))

    def test_window_layout(self):
        source=(ROOT/'examples/zh-systems/buttons.zh').read_text()
        self.run_panel('layout',source.replace('    若 桌面.像素',"""    若 桌面.边框(窗口, 319, 1, 2, 10, 0u32) == 0 或 桌面.像素(窗口, 8, 112) != 4294967295i64
        返回 8
    若 桌面.像素"""))

    def test_locked_english_and_chinese(self):
        app=self.install('app')
        self.cmd(CLI,'project','build','--locked','--project',app)
        exe=app/'.moraine/morcanvas'
        self.assertEqual(self.cmd(exe,'hidden').stdout,b'canvas closed\n')
        self.cmd(exe,'invalid',code=2)
        frame=self.cmd(exe,'capture').stdout;header=b'P6\n320 180\n255\n'
        self.assertTrue(frame.startswith(header));pixels=frame[len(header):]
        self.assertEqual(len(pixels),320*180*3)
        def pixel(x,y):return pixels[(y*320+x)*3:(y*320+x)*3+3].hex()
        self.assertEqual([pixel(0,0),pixel(20,20),pixel(32,80),pixel(200,80)],['183030','2ea178','33beff','464f56'])
        zh=self.install('zh-app')
        self.assertEqual(self.cmd(CLI,'zh','run','--desktop','--locked','--project',zh,zh/'main.zh').stdout,'画布已关闭\n'.encode())
        # Explicit nonexistent video backend must fail closed, not simulate drawing.
        self.cmd(exe,'hidden',code=3,env={**self.env,'SDL_VIDEODRIVER':'moraine-fixture-unavailable'})
    def test_real_sdl_event_queue_pixels_and_lifetime(self):
        src=self.root/'native.c';src.write_text(r'''
#include "desktop.c"
#include <assert.h>
#include <stdio.h>
static void set_title(void){assert(moraine_desktop_title_clear()==0);for(const unsigned char*p=(const unsigned char*)"测试😀";*p;p++)assert(moraine_desktop_title_byte(*p)==0);}
static void post(SDL_Event *e){assert(SDL_PushEvent(e)==1);}
static int next_event(int h){for(int i=0;i<8;i++){int status=moraine_desktop_poll(h,0);if(status)return status;}return 0;}
static int ui_event(int h){for(int i=0;i<8;i++){int v=moraine_desktop_poll_ui(h,0);if(v)return v;}return 0;}
static void *wrong_thread(void *p){assert(moraine_desktop_poll(*(int*)p,0)==-1);return NULL;}
static void finished(void){assert(!window && !renderer && !SDL_WasInit(SDL_INIT_VIDEO));}
int main(void){
 assert(atexit(finished)==0);
 set_title();assert(moraine_desktop_open(31,180,1)<0);
 int h=moraine_desktop_open(320,180,1);assert(h>0);
 assert(moraine_desktop_open(320,180,1)<0);
 assert(moraine_desktop_clear(h,0x183030ffu)==0);
 assert(moraine_desktop_rect(h,16,16,288,148,0x2ea178ffu)==0);
 assert(moraine_desktop_rect(h,32,80,256,32,0x464f56ffu)==0);
 assert(moraine_desktop_rect(h,32,80,144,32,0x33beffffu)==0);
 assert(moraine_desktop_pixel(h,20,20)==0x2ea178ffu);
 assert(moraine_desktop_pixel(h,32,80)==0x33beffffu);
 assert(moraine_desktop_pixel(h,200,80)==0x464f56ffu);
 assert(moraine_desktop_rect(h,INT_MAX,0,1,1,0)<0);
 assert(moraine_desktop_rect(h,319,179,2,1,0)<0);
 assert(moraine_desktop_pixel(h,-1,0)<0);
 assert(moraine_desktop_present(h)==0);
 for(unsigned i=0;i<8;i++)moraine_desktop_poll(h,0);
 assert(moraine_desktop_poll(h,251)<0);
 pthread_t t;assert(!pthread_create(&t,NULL,wrong_thread,&h));assert(!pthread_join(t,NULL));
 SDL_Event e; memset(&e,0,sizeof e);
 e.type=SDL_MOUSEMOTION;e.motion.windowID=id;e.motion.x=8;e.motion.y=12;e.motion.state=1;
 post(&e);assert(next_event(h)==0);
 e.motion.windowID=id+1;post(&e);e.motion.windowID=id;e.motion.x=320;post(&e);
 e.motion.x=40;post(&e);assert(ui_event(h)==7);
 assert(moraine_desktop_event_value(h,1)==40 && moraine_desktop_event_value(h,3)==1);
 e.type=SDL_WINDOWEVENT;e.window.windowID=id;e.window.event=SDL_WINDOWEVENT_FOCUS_LOST;post(&e);
 assert(ui_event(h)==8 && moraine_desktop_event_value(h,1)==-1);
 e.window.event=SDL_WINDOWEVENT_EXPOSED;post(&e);assert(ui_event(h)==9);
 memset(&e,0,sizeof e);
 e.type=SDL_KEYDOWN;e.key.windowID=id;e.key.keysym.sym=97;post(&e);
 assert(next_event(h)==2);assert(moraine_desktop_event_value(h,0)==97);
 memset(&e,0,sizeof e);e.type=SDL_MOUSEBUTTONDOWN;e.button.windowID=id;e.button.button=1;e.button.x=37;e.button.y=90;post(&e);
 assert(next_event(h)==4);assert(moraine_desktop_event_value(h,1)==37);assert(moraine_desktop_event_value(h,2)==90);assert(moraine_desktop_event_value(h,3)==1);
 memset(&e,0,sizeof e);e.type=SDL_TEXTINPUT;e.text.windowID=id;strcpy(e.text.text,"disabled stale");post(&e);
 assert(moraine_desktop_poll(h,0)==0); /* text input not enabled */
 assert(moraine_desktop_text_input(h,1)==0);
 memset(&e,0,sizeof e);e.type=SDL_TEXTINPUT;e.text.windowID=id;memcpy(e.text.text,"\xc0\x80",2);post(&e);
 memset(&e,0,sizeof e);e.type=SDL_TEXTINPUT;e.text.windowID=id+99;strcpy(e.text.text,"wrong");post(&e);
 memset(&e,0,sizeof e);e.type=SDL_TEXTINPUT;e.text.windowID=id;strcpy(e.text.text,"你好😀é👩‍💻");post(&e);
 assert(next_event(h)==6);
 const unsigned char *expected=(const unsigned char*)"你好😀é👩‍💻";
 assert(moraine_desktop_text_size(h)==strlen((const char*)expected));
 for(size_t i=0;i<strlen((const char*)expected);i++)assert(moraine_desktop_text_byte(h,i)==expected[i]);
 assert(moraine_desktop_text_byte(h,32)==UINT64_MAX);
 assert(next_event(h)==0);assert(moraine_desktop_text_size(h)==UINT64_MAX);
 memset(&e,0,sizeof e);e.type=0x8000u;for(unsigned i=0;i<40;i++)post(&e);
 memset(&e,0,sizeof e);e.type=SDL_WINDOWEVENT;e.window.windowID=id;e.window.event=SDL_WINDOWEVENT_CLOSE;post(&e);
 assert(moraine_desktop_poll(h,0)==0);assert(next_event(h)==1);
 memset(&e,0,sizeof e);e.type=0x8000u;unsigned accepted=0;
 while(accepted<70000&&SDL_PushEvent(&e)==1)accepted++;
 assert(accepted>=40&&accepted<70000); /* real SDL queue backpressure, not invented throughput */
 assert(moraine_desktop_poll(h,0)==0);SDL_FlushEvent(0x8000u);
 memset(&e,0,sizeof e);e.type=SDL_WINDOWEVENT;e.window.windowID=id;e.window.event=SDL_WINDOWEVENT_CLOSE;post(&e);
 assert(next_event(h)==1);
 assert(moraine_desktop_close(h)==0);assert(moraine_desktop_close(h)<0);
 for(unsigned i=0;i<20;i++){set_title();int next=moraine_desktop_open(32,32,1);assert(next>h);assert(moraine_desktop_clear(h,0)<0);assert(moraine_desktop_close(next)==0);h=next;}
 set_title();assert(moraine_desktop_open(32,32,1)>h);
 puts("SDL real software pixels, queue, UTF-8, stale generations, reopen, atexit");
 return 0; /* atexit cleanup then finished() */
}
''')
        exe=self.root/'native'
        flags=shlex.split(subprocess.check_output(['pkg-config','--cflags','--libs','sdl2'],text=True)) if sys.platform=='darwin' else ['-Wl,-l:libSDL2-2.0.so.0']
        self.cmd('cc','-Wall','-Wextra','-Werror','-I'+str(ROOT/'stdlib'),src,*flags,'-pthread','-lz','-o',exe)
        self.assertIn(b'SDL real software pixels',self.cmd(exe).stdout)

    def test_moraine_text_output_and_short_destination(self):
        link=self.root/'inject.c'
        link.write_text('#include "'+str(ROOT/'stdlib/desktop_abi.h')+'"\n#include <string.h>\n'
            'extern SDL_Window *SDL_GetWindowFromID(Uint32);\n'
            'int fixture_send(void){SDL_Event e;memset(&e,0,sizeof e);'
            'for(Uint32 i=1;i<64;i++){if(SDL_GetWindowFromID(i)){'
            'e.type=SDL_TEXTINPUT;e.text.windowID=i;strcpy(e.text.text,"你好😀é👩‍💻");return SDL_PushEvent(&e);}}return -1;}\n')
        f=self.root/'text.mor';f.write_text("""import desk "std:desktop";
import io "std:io";
extern "C" fn fixture_send()->i32;
export fn moraine_main(argc:i32)->i32 {
    using title=string_utf8();if !str_append(title,"fixture") {return 1;}
    let h:i32=desk.open(borrow title,32,32,true);
    if h<0 {return 2;}
    if desk.text_input(h,true)!=0 {return 3;}
    unsafe {if fixture_send()!=1 {return 4;}}
    var i:i32=0;var event:i32=0;
    while i<8 {if event==0 {event=desk.poll(h,0);} i=i+1;}
    if event!=6 {return 5;}
    using small=alloc_u8(1u32);small[0u32]=77u8;
    match desk.read_text(h,borrow mut small) {ok(n) {return 6;} err(e) {if e!=2u8 {return 7;}}}
    if small[0u32]!=77u8 {return 8;}
    using big=alloc_u8(32u32);
    match desk.read_text(h,borrow mut big) {ok(n) {
        match io.write_chunk(1,borrow big,n) {ok(w) {} err(e) {return 9;}}
    } err(e) {return 10;}}
    if desk.close(h)!=0 {return 11;}
    match desk.read_text(h,borrow mut big) {ok(n) {return 12;} err(e) {}}
    return io.flush(1);
}
""")
        exe=self.root/'text'
        self.cmd(CLI,'build',f,'--link',link,'-o',exe)
        self.assertEqual(self.cmd(exe).stdout,'你好😀é👩‍💻'.encode())
