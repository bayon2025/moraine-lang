/* Optional hosted SDL2 bridge. Single main-thread window, no global input,
 * recording, clipboard, external URL, controller, audio or filesystem API. */
#include "desktop_abi.h"
#include <limits.h>
#include <string.h>
#include <stdlib.h>
#include <pthread.h>
#if defined(__linux__)
#include <unistd.h>
#include <sys/syscall.h>
#endif
static SDL_Window *window;
static SDL_Renderer *renderer;
static int32_t handle,generation,width,height,kind,x,y,key,button,text_enabled;
static Uint32 id;
static unsigned char text[32];
static size_t textlen;
static pthread_t owner;
static char title[129];
static size_t titlelen;
static int main_thread(void) {
#if defined(__APPLE__)
    return pthread_main_np()!=0;
#elif defined(__linux__)
    return syscall(SYS_gettid)==getpid();
#else
    return 0;
#endif
}
static int active(int32_t h) {return main_thread() && h>0 && handle==h && renderer && pthread_equal(pthread_self(),owner);}
static void reset_event(void){kind=x=y=key=button=0;textlen=0;memset(text,0,sizeof text);}
static int utf8(const unsigned char*p,size_t n){
    for(size_t i=0;i<n;){
        unsigned a=p[i++]; if(a<0x80){if(a<0x20 || a==0x7f)return 0;continue;}
        unsigned count,min=0x80,max=0xbf;
        if(a>=0xc2&&a<=0xdf)count=1;
        else if(a>=0xe0&&a<=0xef){count=2;if(a==0xe0)min=0xa0;if(a==0xed)max=0x9f;}
        else if(a>=0xf0&&a<=0xf4){count=3;if(a==0xf0)min=0x90;if(a==0xf4)max=0x8f;}
        else return 0;
        if(n-i<count || p[i]<min || p[i]>max)return 0;
        for(unsigned j=0;j<count;j++){unsigned b=p[i++];if(b<0x80 || b>0xbf)return 0;}
    }
    return 1;
}
int32_t moraine_desktop_title_clear(void){if(!main_thread())return -1;memset(title,0,sizeof title);titlelen=0;return 0;}
int32_t moraine_desktop_title_byte(uint64_t b){if(!main_thread()||titlelen>=128||b==0||b>255)return -1;title[titlelen++]=(char)b;return 0;}
static void image_clear(void);
static void cleanup(void){
    image_clear();
    if(text_enabled)SDL_StopTextInput();
    text_enabled=0;
    if(renderer)SDL_DestroyRenderer(renderer);
    if(window)SDL_DestroyWindow(window);
    renderer=NULL;window=NULL;handle=0;id=0;width=height=0;reset_event();
    SDL_QuitSubSystem(SDL_INIT_VIDEO);
}
static void at_exit(void){if(window&&main_thread())cleanup();}
int32_t moraine_desktop_open(int32_t w,int32_t h,int32_t hidden){
    if(!main_thread()||window||SDL_WasInit(0)||w<32||w>1280||h<32||h>960||hidden<0||hidden>1||!titlelen||!utf8((unsigned char*)title,titlelen)||generation==INT32_MAX)return -1;
    SDL_version v;SDL_GetVersion(&v);if(v.major!=2)return -2;
    if(SDL_InitSubSystem(SDL_INIT_VIDEO)!=0){SDL_QuitSubSystem(SDL_INIT_VIDEO);return -2;}
    /* No file drops or allocated extended IME events; no external input path. */
    SDL_EventState(0x1000u,0);SDL_EventState(0x1001u,0);SDL_EventState(0x305u,0);
    window=SDL_CreateWindow(title,SDL_WINDOWPOS_UNDEFINED,SDL_WINDOWPOS_UNDEFINED,w,h,hidden?SDL_WINDOW_HIDDEN:SDL_WINDOW_SHOWN);
    if(window)renderer=SDL_CreateRenderer(window,-1,SDL_RENDERER_SOFTWARE);
    int rw=0,rh=0;
    if(!renderer||SDL_GetRendererOutputSize(renderer,&rw,&rh)!=0||rw!=w||rh!=h){cleanup();return -2;}
    id=SDL_GetWindowID(window);if(!id){cleanup();return -2;}
    SDL_StopTextInput();owner=pthread_self();width=w;height=h;reset_event();
    static int exit_registered;
    if(!exit_registered){if(atexit(at_exit)!=0){cleanup();return -2;}exit_registered=1;}
    handle=++generation;return handle;
}
int32_t moraine_desktop_close(int32_t h){if(!active(h))return -1;cleanup();return 0;}
static int color(uint32_t c){return SDL_SetRenderDrawColor(renderer,c>>24,(c>>16)&255u,(c>>8)&255u,c&255u);}
int32_t moraine_desktop_clear(int32_t h,uint32_t c){if(!active(h))return -1;return color(c)||SDL_RenderClear(renderer)?-2:0;}
int32_t moraine_desktop_rect(int32_t h,int32_t px,int32_t py,int32_t w,int32_t hgt,uint32_t c){
    if(!active(h)||px<0||py<0||w<=0||hgt<=0||px>=width||py>=height||w>width-px||hgt>height-py)return -1;
    SDL_Rect rect={px,py,w,hgt};return color(c)||SDL_RenderFillRect(renderer,&rect)?-2:0;
}
int32_t moraine_desktop_present(int32_t h){if(!active(h))return -1;SDL_RenderPresent(renderer);return 0;}
int64_t moraine_desktop_pixel(int32_t h,int32_t px,int32_t py){
    if(!active(h)||px<0||py<0||px>=width||py>=height)return -1;
    SDL_Rect rect={px,py,1,1};uint32_t c=0;
    if(SDL_RenderReadPixels(renderer,&rect,SDL_PIXELFORMAT_RGBA8888,&c,4)!=0)return -2;
    return (int64_t)c;
}
int32_t moraine_desktop_text_input(int32_t h,int32_t enabled){
    if(!active(h)||enabled<0||enabled>1)return -1;
    if(enabled){SDL_FlushEvent(SDL_TEXTINPUT);SDL_StartTextInput();}
    else {SDL_StopTextInput();SDL_FlushEvent(SDL_TEXTINPUT);}
    text_enabled=enabled;reset_event();return 0;
}
/* 0 no supported event; 1 close; 2 key down; 3 key up;
 * 4 mouse down; 5 mouse up; 6 committed UTF-8 text. 31B maximum. */
static int32_t poll_window(int32_t h,int32_t timeout,int controls){
    if(!active(h)||timeout<0||timeout>250)return -1;
    reset_event();SDL_Event event;
    for(unsigned i=0;i<32;i++){
        int ready=i==0&&timeout?SDL_WaitEventTimeout(&event,timeout):SDL_PollEvent(&event);
        if(!ready)return 0;
        if(event.type==SDL_QUIT){kind=1;return kind;}
        if(event.type==SDL_WINDOWEVENT&&event.window.windowID==id&&event.window.event==SDL_WINDOWEVENT_CLOSE){kind=1;return kind;}
        if((event.type==SDL_KEYDOWN||event.type==SDL_KEYUP)&&event.key.windowID==id){
            kind=event.type==SDL_KEYDOWN?2:3;key=event.key.keysym.sym;return kind;
        }
        if((event.type==SDL_MOUSEBUTTONDOWN||event.type==SDL_MOUSEBUTTONUP)&&event.button.windowID==id&&event.button.x>=0&&event.button.y>=0&&event.button.x<width&&event.button.y<height&&event.button.button>=1&&event.button.button<=5){
            kind=event.type==SDL_MOUSEBUTTONDOWN?4:5;x=event.button.x;y=event.button.y;button=event.button.button;return kind;
        }
        if(controls && event.type==SDL_WINDOWEVENT && event.window.windowID==id){
            if(event.window.event==SDL_WINDOWEVENT_FOCUS_LOST)return kind=8;
            if(event.window.event==SDL_WINDOWEVENT_EXPOSED)return kind=9;
        }
        if(controls && event.type==SDL_MOUSEMOTION && event.motion.windowID==id &&
           event.motion.x>=0 && event.motion.y>=0 && event.motion.x<width && event.motion.y<height){
            x=event.motion.x;y=event.motion.y;
            button=(event.motion.state&1u)?1:0;
            return kind=7;
        }
        if(event.type==SDL_TEXTINPUT&&event.text.windowID==id&&text_enabled){
            const unsigned char *p=(const unsigned char*)event.text.text;
            size_t n=strnlen((const char*)p,sizeof event.text.text);
            if(n==0||n>=sizeof event.text.text||!utf8(p,n))continue;
            memcpy(text,p,n);textlen=n;kind=6;return kind;
        }
    }
    return 0;
}
int32_t moraine_desktop_poll(int32_t h,int32_t timeout){return poll_window(h,timeout,0);}
int32_t moraine_desktop_poll_ui(int32_t h,int32_t timeout){return poll_window(h,timeout,1);}
int32_t moraine_desktop_event_value(int32_t h,int32_t field){
    if(!active(h))return -1;
    if(field==4)return width;
    if(field==5)return height;
    if(kind==2||kind==3)return field==0?key:-1;
    if(kind==4||kind==5||kind==7)return field==1?x:field==2?y:field==3?button:-1;
    return -1;
}
uint64_t moraine_desktop_text_size(int32_t h){return active(h)&&kind==6?textlen:UINT64_MAX;}
uint64_t moraine_desktop_text_byte(int32_t h,uint64_t i){return active(h)&&kind==6&&i<textlen?text[i]:UINT64_MAX;}

/* Internal optional text renderer bridge. No public pointer ABI in Moraine. */
int32_t moraine_desktop_bounds(int32_t h,int32_t px,int32_t py,int32_t w,int32_t hgt) {
    return active(h)&&px>=0&&py>=0&&w>0&&hgt>0&&px<width&&py<height&&w<=width-px&&hgt<=height-py;
}
int32_t moraine_desktop_blend_rgba(int32_t h,int32_t px,int32_t py,int32_t w,int32_t hgt,const uint32_t *pixels) {
    if(!moraine_desktop_bounds(h,px,py,w,hgt)||!pixels||w>1024||hgt>768)return -1;
    SDL_Texture *texture=SDL_CreateTexture(renderer,SDL_PIXELFORMAT_RGBA8888,SDL_TEXTUREACCESS_STATIC,w,hgt);
    if(!texture)return -2;
    SDL_Rect dest={px,py,w,hgt};
    int status=(SDL_UpdateTexture(texture,NULL,pixels,w*4)||SDL_SetTextureBlendMode(texture,SDL_BLENDMODE_BLEND)||SDL_RenderCopy(renderer,texture,NULL,&dest))?-2:0;
    SDL_DestroyTexture(texture);return status;
}

/* Caller-owned byte input; only the current main-thread window. No path I/O.
 * Strict PNG subset: RGBA8, no interlace, bounded chunks/pixels, CRC and zlib.
 * Decode completely before painting. Staging is synchronous and never escapes. */
#include <zlib.h>
#define IMAGE_CAP (1024u*1024u)
#define IMAGE_SIDE 256
static unsigned char image_bytes[IMAGE_CAP];
static size_t image_len,image_expected;
static int32_t image_owner;
static void image_clear(void){memset(image_bytes,0,image_len);image_owner=0;image_expected=image_len=0;}
int32_t moraine_desktop_image_reset(int32_t h,uint64_t n){
    if(!active(h))return -1;
    image_clear();if(n>IMAGE_CAP)return -1;image_owner=h;image_expected=(size_t)n;return 0;
}
int32_t moraine_desktop_image_byte(int32_t h,uint64_t v){
    if(!active(h)||image_owner!=h||image_len>=image_expected||v>255)return -1;
    image_bytes[image_len++]=(unsigned char)v;return 0;
}
static int paint_rgba(int32_t h,int32_t px,int32_t py,uint32_t w,uint32_t hgt,const unsigned char *rgba){
    if(!w||!hgt||w>IMAGE_SIDE||hgt>IMAGE_SIDE||!moraine_desktop_bounds(h,px,py,(int)w,(int)hgt))return -1;
    size_t pixels=(size_t)w*hgt;
    uint32_t *packed=malloc(pixels*sizeof *packed);if(!packed)return -2;
    for(size_t i=0;i<pixels;i++)packed[i]=((uint32_t)rgba[i*4]<<24)|((uint32_t)rgba[i*4+1]<<16)|((uint32_t)rgba[i*4+2]<<8)|rgba[i*4+3];
    int result=moraine_desktop_blend_rgba(h,px,py,w,hgt,packed);
    free(packed);return result;
}
int32_t moraine_desktop_image_rgba(int32_t h,int32_t px,int32_t py,int32_t w,int32_t hgt){
    if(!active(h)||image_owner!=h)return -1;
    if(image_len!=image_expected||w<1||hgt<1||w>IMAGE_SIDE||hgt>IMAGE_SIDE||image_len!=(size_t)w*hgt*4){image_clear();return -1;}
    int result=paint_rgba(h,px,py,w,hgt,image_bytes);
    image_clear();return result;
}
static uint32_t be32(const unsigned char *p){return ((uint32_t)p[0]<<24)|((uint32_t)p[1]<<16)|((uint32_t)p[2]<<8)|p[3];}
static unsigned char paeth(unsigned a,unsigned b,unsigned c){
    int p=(int)a+(int)b-(int)c;int pa=abs(p-(int)a),pb=abs(p-(int)b),pc=abs(p-(int)c);
    return (unsigned char)(pa<=pb&&pa<=pc?a:pb<=pc?b:c);
}
static int png_draw(int32_t h,int32_t px,int32_t py,const unsigned char *p,size_t n){
    static const unsigned char magic[]={137,80,78,71,13,10,26,10};
    if(n<8||memcmp(p,magic,8))return -1;
    unsigned char *compressed=malloc(n);if(!compressed)return -2;
    unsigned char *filtered=NULL,*raw=NULL;int result=-1;
    size_t at=8,used=0;uint32_t w=0,hgt=0;int state=0;unsigned chunks=0;
    while(at<n&&++chunks<=256){
        if(n-at<12)goto done;
        uint32_t len=be32(p+at);const unsigned char *type=p+at+4,*data=type+4;
        if(len>n-at-12)goto done;
        uLong crc=crc32(0L,Z_NULL,0);crc=crc32(crc,type,4);crc=crc32(crc,data,len);
        if((uint32_t)crc!=be32(data+len))goto done;
        at+=12u+len;
        if(!memcmp(type,"IHDR",4)){
            if(state||len!=13)goto done;
            w=be32(data);hgt=be32(data+4);
            if(!w||!hgt||w>IMAGE_SIDE||hgt>IMAGE_SIDE||data[8]!=8||data[9]!=6||data[10]||data[11]||data[12]||!moraine_desktop_bounds(h,px,py,w,hgt))goto done;
            state=1;
        } else if(!memcmp(type,"IDAT",4)){
            if(state!=1&&state!=2)goto done;
            if(len>n-used)goto done;
            memcpy(compressed+used,data,len);used+=len;state=2;
        } else if(!memcmp(type,"IEND",4)){
            if(state!=2||len||at!=n||!used)goto done;
            state=3;break;
        } else {
            /* Deliberate subset: no palette/color-profile/text or other chunks. */
            goto done;
        }
    }
    if(state!=3)goto done;
    size_t row=(size_t)w*4,filtered_n=(row+1)*hgt,raw_n=row*hgt;
    filtered=malloc(filtered_n+1);raw=malloc(raw_n);
    if(!filtered||!raw){result=-2;goto done;}
    z_stream stream;memset(&stream,0,sizeof stream);
    stream.next_in=compressed;stream.avail_in=(uInt)used;stream.next_out=filtered;stream.avail_out=(uInt)(filtered_n+1);
    if(inflateInit(&stream)!=Z_OK){result=-2;goto done;}
    int z=inflate(&stream,Z_FINISH);
    int valid=z==Z_STREAM_END&&stream.total_out==filtered_n&&stream.avail_in==0;
    inflateEnd(&stream);if(!valid)goto done;
    for(uint32_t y=0;y<hgt;y++){
        const unsigned char *src=filtered+(row+1)*y;unsigned filter=*src++;
        if(filter>4)goto done;
        for(size_t x0=0;x0<row;x0++){
            unsigned a=x0>=4?raw[(size_t)y*row+x0-4]:0;
            unsigned b=y?raw[(size_t)(y-1)*row+x0]:0;
            unsigned c=y&&x0>=4?raw[(size_t)(y-1)*row+x0-4]:0;
            unsigned pred=filter==1?a:filter==2?b:filter==3?(a+b)/2:filter==4?paeth(a,b,c):0;
            raw[(size_t)y*row+x0]=(unsigned char)(src[x0]+pred);
        }
    }
    result=paint_rgba(h,px,py,w,hgt,raw);
done:
    free(raw);free(filtered);free(compressed);return result;
}
int32_t moraine_desktop_image_png(int32_t h,int32_t px,int32_t py){
    if(!active(h)||image_owner!=h)return -1;
    if(image_len!=image_expected){image_clear();return -1;}
    int result=png_draw(h,px,py,image_bytes,image_len);
    image_clear();return result;
}
