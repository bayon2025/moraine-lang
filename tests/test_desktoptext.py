"""Actual system font shaping, own-window software raster and typed bounds."""
import ctypes.util,json,os,pathlib,subprocess,sys,tempfile,unittest
from test_desktop import available
from test_lsp import Client,p
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/'moraine'
def text_available():
    if not available():return False
    if sys.platform=='darwin':return True
    return all(ctypes.util.find_library(k)==v for k,v in {
        'pangocairo-1.0':'libpangocairo-1.0.so.0','pangoft2-1.0':'libpangoft2-1.0.so.0',
        'pango-1.0':'libpango-1.0.so.0','cairo':'libcairo.so.2','fontconfig':'libfontconfig.so.1',
        'gobject-2.0':'libgobject-2.0.so.0'}.items())
class Base(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
        self.env={**os.environ,'SDL_VIDEODRIVER':'dummy','SDL_RENDER_DRIVER':'software','SDL_AUDIODRIVER':'dummy','SDL_MAC_BACKGROUND_APP':'1'}
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,env=self.env,capture_output=True,timeout=60)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',r.stderr);return r
class Contracts(Base):
    def test_capability_profile_lsp_fmt(self):
        source='''import text "std:desktoptext";import desk "std:desktop";
export fn moraine_main(argc:i32)->i32 {
    using title=string_utf8();using label=string_utf8();using metrics=vec_i32();
    let window:i32=desk.open(borrow title,320,180,true);
    if window<0{return 1;}
    let status:i32=text.measure(window,200,100,16,borrow label,borrow mut metrics);
    return desk.close(window);
}
'''
        f=self.root/'main.mor';f.write_text(source)
        config={'version':1,'name':'layout','entry':'main.mor','capabilities':['heap','ui.desktop']}
        manifest=self.root/'moraine.json';manifest.write_text(json.dumps(config))
        self.cmd(CLI,'project','lock','--project',self.root)
        report=json.loads(self.cmd(CLI,'project','capabilities','--project',self.root).stdout)
        self.assertEqual(report['required'],['heap','ui.desktop'])
        config['capabilities']=['heap'];manifest.write_text(json.dumps(config))
        self.assertIn(b'ui.desktop',self.cmd(CLI,'project','lock','--project',self.root,code=1).stderr)
        del config['capabilities'];manifest.write_text(json.dumps(config))
        self.assertIn(b'ui.desktop',self.cmd(CLI,'project','check','--project',self.root,code=1).stderr)
        manifest.unlink();self.cmd(CLI,'check',f,'--profile','core',code=1)
        self.cmd(CLI,'fmt',f);old=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(old,f.read_bytes())
        c=Client(self.root);self.addCleanup(c.stop);c.init(self.root);c.open(f,source);self.assertEqual(c.diag(f,1),[])
        self.assertIn('measure',json.dumps(c.ask('hover',f,p(source,'measure',2))['result']))
        c.change(f,2,{'text':source.replace('borrow mut metrics','borrow metrics')});self.assertTrue(c.diag(f,2))
@unittest.skipUnless(text_available(),'requires existing system SDL2 and platform text backends; no installation')
class Native(Base):
    def test_actual_glyphs_metrics_clip_invalid_and_lifetime(self):
        source='''import desk "std:desktop";import text "std:desktoptext";import io "std:io";
fn work(window:i32)->i32 {
    using metrics=vec_i32();using measured=vec_i32();var i:u32=0u32;
    while i<5u32 {if !vec_push(metrics,77) {return 1;} if !vec_push(measured,0) {return 1;} i=i+1u32;}
    using msg=string_utf8();
    if !str_append(msg,"中文你好 Hello é 😀 👩‍💻\\n第二行") {return 2;}
    if desk.clear(window,255u32)!=0 {return 3;}
    if text.measure(window,280,140,20,borrow msg,borrow mut measured)!=0 {return 4;}
    if measured[0u32]<=0 {return 5;}
    if measured[1u32]<=20 {return 6;}
    if measured[2u32]<2 {return 7;}
    if measured[4u32]!=0 {return 8;}
    if desk.pixel(window,20,20)!=255i64 {return 9;}
    if text.draw(window,10,10,280,140,20,4294967295u32,borrow msg,borrow mut metrics)!=0 {return 10;}
    i=0u32;while i<5u32 {if metrics[i]!=measured[i] {return 11;} i=i+1u32;}
    var ink:i32=0;var y:i32=10;
    while y<150 {var x:i32=10;while x<290 {if desk.pixel(window,x,y)!=255i64 {ink=ink+1;} x=x+1;} y=y+1;}
    if ink<100 {return 12;}
    if desk.pixel(window,9,25)!=255i64 {return 13;}
    if desk.pixel(window,290,25)!=255i64 {return 14;}
    if io.write_i32(1,metrics[3u32])<0{return 15;}if io.println("")!=0{return 15;}
    // Actual Han glyph fallback: no tofu on installed CJK-capable host.
    str_clear(msg);if !str_append(msg,"你好世界") {return 16;}
    if text.measure(window,280,140,12,borrow msg,borrow mut metrics)!=0 {return 17;}
    let width:i32=metrics[0u32];
    if metrics[3u32]!=0 {return 18;}
    if text.measure(window,280,140,24,borrow msg,borrow mut metrics)!=0 {return 19;}
    if metrics[0u32]<=width {return 20;}
    if text.measure(window,44,12,24,borrow msg,borrow mut metrics)!=0 {return 21;}
    if metrics[4u32]!=1 {return 22;}
    str_clear(msg);if !str_append(msg,"\\u001b") {return 23;}
    metrics[0u32]=777;
    if text.draw(window,0,0,32,32,16,4294967295u32,borrow msg,borrow mut metrics)>=0 {return 24;}
    if metrics[0u32]!=777 {return 25;}
    if desk.pixel(window,0,0)!=255i64 {return 26;}
    using invalid=alloc_u8(2u32);invalid[0u32]=192u8;invalid[1u32]=128u8;
    if text.measure(window,40,40,16,borrow invalid,borrow mut metrics)>=0 {return 27;}
    if metrics[0u32]!=777 {return 28;}
    if text.measure(window,321,40,16,borrow msg,borrow mut metrics)>=0 {return 29;}
    str_clear(msg);if !str_append(msg,"Z") {return 30;}
    if text.measure(window,30,40,49,borrow msg,borrow mut metrics)>=0 {return 31;}
    if text.draw(window,319,0,2,20,16,4294967295u32,borrow msg,borrow mut metrics)>=0 {return 32;}
    if text.draw(window,0,0,32,32,16,4294967040u32,borrow msg,borrow mut metrics)!=0 {return 33;}
    if desk.pixel(window,1,1)!=255i64 {return 34;}
    str_clear(msg);
    if text.measure(window,20,20,16,borrow msg,borrow mut metrics)!=0 {return 35;}
    i=0u32;while i<5u32 {if metrics[i]!=0 {return 36;} i=i+1u32;}
    if !str_append(msg,"\\uDBFF\\uDFFF") {return 37;}
    if text.measure(window,280,140,16,borrow msg,borrow mut metrics)!=0 {return 38;}
    if io.write_i32(1,metrics[3u32])<0{return 39;}if io.println("")!=0{return 39;}
    // Native color glyphs: preserve colors when available, but requested
    // opacity zero must leave the original canvas unchanged even for emoji.
    str_clear(msg);if !str_append(msg,"😀"){return 46;}
    if desk.clear(window,255u32)!=0{return 47;}
    if text.draw(window,0,0,80,80,32,4294967295u32,borrow msg,borrow mut metrics)!=0{return 48;}
    if text.draw(window,90,0,80,80,32,4294967040u32,borrow msg,borrow mut metrics)!=0{return 49;}
    var colored:i32=0;var y2:i32=0;
    while y2<80 {
        var x2:i32=0;
        while x2<80 {
            let v:i64=desk.pixel(window,x2,y2);
            if v<0i64{return 50;}
            let q:u64=widen_u64(to_u32(to_f64(v)));
            let r:u64=q/16777216u64;let g:u64=q/65536u64%256u64;let b:u64=q/256u64%256u64;
            if r!=g {colored=colored+1;} else {if g!=b {colored=colored+1;}}
            if desk.pixel(window,90+x2,y2)!=255i64{return 51;}
            x2=x2+1;
        }
        y2=y2+1;
    }
    if io.write_i32(1,colored)<0{return 52;}
    if desk.clear(window,255u32)!=0{return 55;}
    str_clear(msg);if !str_append(msg,"汉A"){return 56;}
    if text.draw(window,0,0,80,60,24,4278190335u32,borrow msg,borrow mut metrics)!=0{return 57;}
    var red:i32=0;var y3:i32=0;while y3<60 {var x3:i32=0;while x3<80 {
        let q:u64=widen_u64(to_u32(to_f64(desk.pixel(window,x3,y3))));
        if q/16777216u64>0u64 {red=red+1;}
        if q/65536u64%256u64!=0u64{return 58;}
        if q/256u64%256u64!=0u64{return 59;}
        x3=x3+1;
    }y3=y3+1;}
    if red<10{return 60;}
    using long=alloc_u8(4097u32);metrics[0u32]=777;
    if text.measure(window,40,40,16,borrow long,borrow mut metrics)>=0{return 53;}
    if metrics[0u32]!=777{return 54;}
    return io.println("");
}
export fn moraine_main(argc:i32)->i32 {
    using title=string_utf8();if !str_append(title,"fixture"){return 40;}
    let window:i32=desk.open(borrow title,320,180,true);if window<0{return 41;}
    let status:i32=work(window);if desk.close(window)!=0{return 42;}
    if status!=0{return status;}
    using result=vec_i32();var i:u32=0u32;while i<5u32 {if !vec_push(result,7){return 43;}i=i+1u32;}
    if text.measure(window,40,40,16,borrow title,borrow mut result)>=0{return 44;}
    if result[0u32]!=7{return 45;}return 0;
}
'''
        # Moraine literal uses Unicode scalar rather than surrogate syntax.
        source=source.replace('\\uDBFF\\uDFFF',chr(0x10ffff))
        f=self.root/'layout.mor';f.write_text(source);exe=self.root/'layout'
        self.cmd(CLI,'build',f,'-o',exe);r=self.cmd(exe)
        mixed,missing,colored=map(int,r.stdout.splitlines())
        self.assertGreaterEqual(mixed,0);self.assertGreaterEqual(missing,0)
        if sys.platform.startswith('linux'):self.assertGreater(missing,0)
        if sys.platform=='darwin' or (pathlib.Path('/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf').is_file() and all(pathlib.Path('/etc/fonts/conf.d/'+name).is_file() for name in ('10-scale-bitmap-fonts.conf','45-generic.conf','60-generic.conf'))):self.assertGreater(colored,10)
