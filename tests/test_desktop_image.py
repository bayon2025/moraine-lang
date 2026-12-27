"""Strict bounded PNG and raw RGBA: reference bytes, actual SDL pixels, no user files."""
import json,pathlib,random,shlex,struct,subprocess,sys,unittest,zlib
from test_desktop import Base,available,ROOT,CLI
from test_lsp import Client,p
MAGIC=b'\x89PNG\r\n\x1a\n'
def chunk(kind,data):
    return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data))
def header(w,h,depth=8,kind=6,interlace=0):
    return chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,depth,kind,0,0,interlace))
def image(w,h,raw,*,packed=None):
    compressed=zlib.compress(raw) if packed is None else packed
    return MAGIC+header(w,h)+chunk(b'IDAT',compressed)+chunk(b'IEND',b'')
def encode_rows(w,h,pixels,filters):
    result=bytearray();stride=w*4
    for y in range(h):
        f=filters[y];result.append(f)
        for x in range(stride):
            a=pixels[y*stride+x-4] if x>=4 else 0
            b=pixels[(y-1)*stride+x] if y else 0
            c=pixels[(y-1)*stride+x-4] if y and x>=4 else 0
            pred=a+b-c
            paeth=min((a,b,c),key=lambda q:abs(pred-q))
            result.append((pixels[y*stride+x]-(0,a,b,(a+b)//2,paeth)[f])%256)
    return bytes(result)
@unittest.skipUnless(available(),'requires existing SDL2 and zlib development/runtime')
class ImageNative(Base):
    def test_png_all_filters_bounds_alpha_crc_and_actual_pixel_reference(self):
        rng=random.Random(9701);w=5;h=5
        pixels=bytes(v for i in range(w*h) for v in (*[rng.randrange(256) for _ in range(3)],255))
        rows=encode_rows(w,h,pixels,list(range(5)))
        good=image(w,h,rows);split=zlib.compress(rows);split_png=MAGIC+header(w,h)+chunk(b'IDAT',split[:5])+chunk(b'IDAT',split[5:])+chunk(b'IEND',b'')
        invalid=[b'',good[:-1],good+b'x',good[:25]+bytes([good[25]^1])+good[26:],MAGIC+header(257,1)+chunk(b'IDAT',b'')+chunk(b'IEND',b''),
                 MAGIC+header(1,1,kind=2)+chunk(b'IDAT',b'')+chunk(b'IEND',b''),
                 MAGIC+header(1,1,interlace=1)+chunk(b'IDAT',b'')+chunk(b'IEND',b''),
                 image(w,h,b'\x05'+rows[1:]),image(w,h,rows[:-1]),image(w,h,rows+b'x'),
                 image(w,h,b'',packed=zlib.compress(rows)+b'extra'),
                 image(w,h,b'',packed=b'bad-zlib'),
                 MAGIC+header(w,h)+chunk(b'tEXt',b'x\x00y')+chunk(b'IDAT',split)+chunk(b'IEND',b''),
                 MAGIC+header(w,h)+header(w,h)+chunk(b'IDAT',split)+chunk(b'IEND',b'')]
        # Explicit 0/255 alpha, no interpolation or desktop access.
        rgba=bytes([255,0,0,255,0,0,255,0])
        source=self.root/'image.c'
        def arr(name,data):return 'static const unsigned char '+name+'[]={'+','.join(map(str,data or b'\0'))+'};\n'
        src='#include "desktop.c"\n#include <assert.h>\n#include <stdio.h>\n'+arr('good',good)+arr('split',split_png)+arr('rgba',rgba)+arr('pixels',pixels)
        src+='\n'.join(arr('bad'+str(i),b) for i,b in enumerate(invalid))
        src+=r'''
static void stage(int h,const unsigned char *p,size_t n){assert(moraine_desktop_image_reset(h,n)==0);for(size_t i=0;i<n;i++)assert(moraine_desktop_image_byte(h,p[i])==0);}
int main(void){
 assert(moraine_desktop_title_clear()==0);assert(moraine_desktop_title_byte('X')==0);
 int h=moraine_desktop_open(32,32,1);assert(h>0);assert(moraine_desktop_clear(h,0x0c2030ff)==0);
 stage(h,good,sizeof good);assert(moraine_desktop_image_png(h,2,2)==0);
 for(unsigned y=0;y<5;y++)for(unsigned x=0;x<5;x++){const unsigned char *p=pixels+(y*5+x)*4;unsigned c=((unsigned)p[0]<<24)|((unsigned)p[1]<<16)|((unsigned)p[2]<<8)|p[3];assert(moraine_desktop_pixel(h,2+x,2+y)==c);}
 stage(h,split,sizeof split);assert(moraine_desktop_image_png(h,10,10)==0);
 stage(h,rgba,sizeof rgba);assert(moraine_desktop_image_rgba(h,0,0,2,1)==0);
 assert(moraine_desktop_pixel(h,0,0)==0xff0000ffu);assert(moraine_desktop_pixel(h,1,0)==0x0c2030ffu);
 stage(h,good,sizeof good);assert(moraine_desktop_image_png(h,31,31)<0);
 assert(moraine_desktop_pixel(h,31,31)==0x0c2030ffu);
 assert(moraine_desktop_image_reset(h,1048577)<0);
 assert(moraine_desktop_image_reset(h,4)==0);assert(moraine_desktop_image_byte(h,256)<0);
'''
        for i,b in enumerate(invalid):
            src+=f'stage(h,bad{i},{len(b)});assert(moraine_desktop_image_png(h,20,20)<0);assert(moraine_desktop_pixel(h,20,20)==0x0c2030ffu);\n'
        src+='assert(moraine_desktop_close(h)==0);assert(moraine_desktop_image_reset(h,1)<0);assert(image_len==0);puts("RGBA/PNG native reference and rejects");return 0;}'
        source.write_text(src);exe=self.root/'image'
        flags=shlex.split(subprocess.check_output(['pkg-config','--cflags','--libs','sdl2'],text=True)) if sys.platform=='darwin' else ['-Wl,-l:libSDL2-2.0.so.0']
        self.cmd('cc','-Wall','-Wextra','-Werror','-I'+str(ROOT/'stdlib'),source,*flags,'-lz','-pthread','-o',exe)
        self.assertIn(b'RGBA/PNG native reference and rejects',self.cmd(exe).stdout)
    def test_public_moraine_api_permissions_fmt_lsp_and_pixels(self):
        png=image(1,1,b'\x00\x00\xff\x00\xff')
        assignments=''.join(f'bytes[{i}u32]={v}u8;' for i,v in enumerate(png))
        source='''import desk "std:desktop";
export fn moraine_main(argc:i32)->i32 {
    using title=string_utf8();if !str_append(title,"PNG fixture"){return 1;}
    let w:i32=desk.open(borrow title,32,32,true);if w<0{return 2;}
    using bytes=alloc_u8('''+str(len(png))+'''u32);
    '''+assignments+'''
    if desk.clear(w,255u32)!=0 {return 3;}
    if desk.blit_png(w,1,1,borrow bytes)!=0 {return 4;}
    if desk.pixel(w,1,1)!=16711935i64 {return 5;}
    if desk.blit_rgba(w,2,2,1,1,borrow bytes)>=0 {return 6;}
    return desk.close(w);
}
'''
        f=self.root/'main.mor';f.write_text(source)
        self.cmd(CLI,'fmt',f);once=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(f.read_bytes(),once)
        m=self.root/'moraine.json';cfg={'version':1,'entry':'main.mor','name':'img','capabilities':['heap','ui.desktop']};m.write_text(json.dumps(cfg))
        report=json.loads(self.cmd(CLI,'project','capabilities','--project',self.root).stdout)
        self.assertEqual(set(report['required']),{'heap','ui.desktop'})
        self.cmd(CLI,'project','lock','--project',self.root);self.cmd(CLI,'project','run','--locked','--project',self.root)
        cfg['capabilities']=['heap'];m.write_text(json.dumps(cfg));self.assertIn(b'ui.desktop',self.cmd(CLI,'project','check','--project',self.root,code=1).stderr)
        c=Client(self.root);self.addCleanup(c.stop);c.init(self.root);c.open(f,source);self.assertEqual(c.diag(f,1),[])
        self.assertIn('blit_png',json.dumps(c.ask('hover',f,p(source,'blit_png',2))['result']))
