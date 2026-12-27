/* Bounded UTF-8 font shaping/RGBA rasterization on the caller's own SDL canvas.
 * No font path argument, no clipboard/screen capture, no rich text execution. */
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#if defined(__APPLE__)
#include <CoreFoundation/CoreFoundation.h>
#include <CoreGraphics/CoreGraphics.h>
#include <CoreText/CoreText.h>
#else
#include "desktoptext_abi.h"
#include <unistd.h>
#include <limits.h>
#endif
extern int32_t moraine_desktop_bounds(int32_t,int32_t,int32_t,int32_t,int32_t);
extern int32_t moraine_desktop_blend_rgba(int32_t,int32_t,int32_t,int32_t,int32_t,const uint32_t*);
/* Both native backends produce premultiplied colors. Convert to SDL straight
 * RGBA, preserving actual system color glyphs and applying caller opacity even
 * when a color glyph ignores the text foreground color. */
static uint32_t pack(unsigned r,unsigned g,unsigned b,unsigned a,unsigned opacity) {
    if(!a)return 0;
    if(r>a)r=a;
    if(g>a)g=a;
    if(b>a)b=a;
    r=(r*255u+a/2u)/a;g=(g*255u+a/2u)/a;b=(b*255u+a/2u)/a;
    a=(a*opacity+127u)/255u;
    return (r<<24)|(g<<16)|(b<<8)|a;
}
static unsigned char staged[4096];
static size_t length;
static int metrics[5],valid;
int32_t moraine_desktoptext_reset(void){memset(staged,0,sizeof staged);length=0;valid=0;memset(metrics,0,sizeof metrics);return 0;}
int32_t moraine_desktoptext_byte(uint64_t b){if(length>=sizeof staged||b>255u)return -1;staged[length++]=(unsigned char)b;return 0;}
static int valid_text(const unsigned char*p,size_t n){
    size_t i=0;
    while(i<n){
        unsigned a=p[i++],value=a,count=0,min=0x80,max=0xbf;
        if(a<0x80){if((a<32&&a!=9&&a!=10)||a==127)return 0;continue;}
        if(a>=0xc2&&a<=0xdf){count=1;value=a&31u;}
        else if(a>=0xe0&&a<=0xef){count=2;value=a&15u;if(a==0xe0)min=0xa0;if(a==0xed)max=0x9f;}
        else if(a>=0xf0&&a<=0xf4){count=3;value=a&7u;if(a==0xf0)min=0x90;if(a==0xf4)max=0x8f;}
        else return 0;
        if(n-i<count||p[i]<min||p[i]>max)return 0;
        for(unsigned j=0;j<count;j++){unsigned b=p[i++];if(b<0x80||b>0xbf)return 0;value=(value<<6)|(b&63u);}
        if(value>=128u&&value<=159u)return 0;
    }
    return 1;
}
#if defined(__APPLE__)
static int platform_layout(int hdl,int x,int y,int w,int h,int font,uint32_t color,int draw){
    int status=-2;
    CFStringRef str=NULL;CTFontRef face=NULL;CFDictionaryRef attrs=NULL;CFAttributedStringRef attributed=NULL;
    CTFramesetterRef setter=NULL;CGMutablePathRef path=NULL;CTFrameRef frame=NULL;CGColorSpaceRef space=NULL;CGContextRef ctx=NULL;
    uint8_t *rgba=NULL;uint32_t *packed=NULL;
    str=CFStringCreateWithBytes(kCFAllocatorDefault,staged,(CFIndex)length,kCFStringEncodingUTF8,false);
    face=CTFontCreateUIFontForLanguage(kCTFontUIFontSystem,(CGFloat)font,CFSTR("zh-Hans"));
    if(!str||!face)goto done;
    const void *keys[]={kCTFontAttributeName,kCTForegroundColorFromContextAttributeName};
    const void *values[]={face,kCFBooleanTrue};
    attrs=CFDictionaryCreate(kCFAllocatorDefault,keys,values,2,&kCFTypeDictionaryKeyCallBacks,&kCFTypeDictionaryValueCallBacks);
    if(!attrs)goto done;
    attributed=CFAttributedStringCreate(kCFAllocatorDefault,str,attrs);if(!attributed)goto done;
    setter=CTFramesetterCreateWithAttributedString(attributed);if(!setter)goto done;
    CFRange fit;
    CGSize size=CTFramesetterSuggestFrameSizeWithConstraints(setter,CFRangeMake(0,0),NULL,CGSizeMake(w,262144),&fit);
    if(!isfinite(size.width)||!isfinite(size.height)||size.width<0||size.height<0||size.width>262144||size.height>262140||fit.length!=CFStringGetLength(str))goto done;
    int full=(int)ceil(size.height)+2;
    path=CGPathCreateMutable();if(!path)goto done;
    CGPathAddRect(path,NULL,CGRectMake(0,0,w,full));
    frame=CTFramesetterCreateFrame(setter,CFRangeMake(0,0),path,NULL);if(!frame)goto done;
    if(CTFrameGetVisibleStringRange(frame).length!=CFStringGetLength(str))goto done;
    CFArrayRef lines=CTFrameGetLines(frame);CFIndex count=CFArrayGetCount(lines);
    if(count<1||count>4096)goto done;
    int missing=0;double maxwidth=0;
    for(CFIndex i=0;i<count;i++){
        CTLineRef line=CFArrayGetValueAtIndex(lines,i);
        double advance=CTLineGetTypographicBounds(line,NULL,NULL,NULL);
        if(!isfinite(advance)||advance<0||advance>262144)goto done;
        if(advance>maxwidth)maxwidth=advance;
        CFArrayRef runs=CTLineGetGlyphRuns(line);
        for(CFIndex j=0;j<CFArrayGetCount(runs);j++){
            CTRunRef run=CFArrayGetValueAtIndex(runs,j);CFIndex n=CTRunGetGlyphCount(run);
            if(n<0||n>8192)goto done;
            CTFontRef used=CFDictionaryGetValue(CTRunGetAttributes(run),kCTFontAttributeName);
            CFStringRef name=used?CTFontCopyPostScriptName(used):NULL;
            int fallback=name && CFStringFind(name,CFSTR("LastResort"),kCFCompareCaseInsensitive).location!=kCFNotFound;
            if(name)CFRelease(name);
            for(CFIndex k=0;k<n;k++){CGGlyph glyph=0;CTRunGetGlyphs(run,CFRangeMake(k,1),&glyph);if(!glyph||fallback)missing++;}
        }
    }
    metrics[0]=(int)ceil(maxwidth);metrics[1]=(int)ceil(size.height);metrics[2]=(int)count;metrics[3]=missing;
    metrics[4]=metrics[0]>w||metrics[1]>h;
    if(!draw){status=0;goto done;}
    size_t countpx=(size_t)w*(size_t)h;
    rgba=calloc(countpx,4);packed=malloc(countpx*sizeof *packed);
    if(!rgba||!packed){status=-3;goto done;}
    space=CGColorSpaceCreateDeviceRGB();if(!space)goto done;
    ctx=CGBitmapContextCreate(rgba,w,h,8,(size_t)w*4,space,kCGImageAlphaPremultipliedLast|kCGBitmapByteOrder32Big);
    if(!ctx)goto done;
    CGContextSetRGBFillColor(ctx,(color>>24)/255.0,((color>>16)&255u)/255.0,((color>>8)&255u)/255.0,1);
    CGContextTranslateCTM(ctx,0,(CGFloat)h-(CGFloat)full);
    CGContextSetTextMatrix(ctx,CGAffineTransformIdentity);
    CTFrameDraw(frame,ctx);CGContextFlush(ctx);
    for(size_t i=0;i<countpx;i++)packed[i]=pack(rgba[i*4],rgba[i*4+1],rgba[i*4+2],rgba[i*4+3],color&255u);
    status=moraine_desktop_blend_rgba(hdl,x,y,w,h,packed);
done:
    if(ctx)CGContextRelease(ctx);if(space)CGColorSpaceRelease(space);
    free(packed);free(rgba);
    if(frame)CFRelease(frame);if(path)CGPathRelease(path);if(setter)CFRelease(setter);
    if(attributed)CFRelease(attributed);if(attrs)CFRelease(attrs);if(face)CFRelease(face);if(str)CFRelease(str);
    return status;
}
#else
static PangoFontMap *fontmap;
static void release_fonts(void){if(fontmap){g_object_unref(fontmap);fontmap=NULL;}}
static int fonts(void){
    if(fontmap)return 1;
    /* Explicit public system font files, no directory recursion, user font
     * discovery or writable font cache. Permit only resolved system-font paths. */
    FcConfig *config=FcConfigCreate();if(!config)return 0;
    const char *files[]={
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansSymbols2-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"
    };
    /* The installed system's bitmap scaling rule permits fixed-strike color
     * emoji at requested size. If absent, do not load the bitmap-only font. */
    int scale=access("/etc/fonts/conf.d/10-scale-bitmap-fonts.conf",R_OK)==0 &&
        FcConfigParseAndLoad(config,(const unsigned char*)"/etc/fonts/conf.d/10-scale-bitmap-fonts.conf",0);
    /* Public system emoji-family aliases; no user fontconfig include tree. */
    const char *aliases[]={"/etc/fonts/conf.d/45-generic.conf","/etc/fonts/conf.d/60-generic.conf"};
    for(unsigned i=0;i<sizeof aliases/sizeof aliases[0];i++)if(access(aliases[i],R_OK)==0)
        FcConfigParseAndLoad(config,(const unsigned char*)aliases[i],0);
    unsigned loaded=0;
    for(unsigned i=0;i<sizeof files/sizeof files[0];i++){
        if(i==sizeof files/sizeof files[0]-1&&!scale)continue;
        char resolved[PATH_MAX];
        if(realpath(files[i],resolved)&&!strncmp(resolved,"/usr/share/fonts/",17))
            loaded+=!!FcConfigAppFontAddFile(config,(const unsigned char*)resolved);
    }
    if(!loaded||!FcConfigBuildFonts(config)){FcConfigDestroy(config);return 0;}
    FcConfigSetRescanInterval(config,0);
    fontmap=pango_cairo_font_map_new();
    if(!fontmap){FcConfigDestroy(config);return 0;}
    pango_fc_font_map_set_config(fontmap,config);FcConfigDestroy(config);
    if(atexit(release_fonts)){release_fonts();return 0;}
    return 1;
}
static int platform_layout(int hdl,int x,int y,int w,int h,int font,uint32_t color,int draw){
    if(!fonts())return -2;
    int status=-2;
    cairo_surface_t *surface=cairo_image_surface_create(0,w,h);cairo_t *ctx=NULL;uint32_t *packed=NULL;
    PangoContext *context=NULL;PangoLayout *layout=NULL;PangoFontDescription *description=NULL;
    if(!surface||cairo_surface_status(surface)!=0)goto done;
    ctx=cairo_create(surface);if(!ctx||cairo_status(ctx)!=0)goto done;
    context=pango_font_map_create_context(fontmap);if(!context)goto done;
    layout=pango_layout_new(context);if(!layout)goto done;
    description=pango_font_description_from_string("Noto Sans CJK SC, DejaVu Sans");if(!description)goto done;
    pango_font_description_set_absolute_size(description,(double)font*1024.0);
    pango_layout_set_font_description(layout,description);
    pango_layout_set_text(layout,(const char*)staged,(int)length);
    pango_layout_set_width(layout,w*1024);pango_layout_set_wrap(layout,2);
    pango_cairo_update_layout(ctx,layout);
    pango_layout_get_pixel_size(layout,&metrics[0],&metrics[1]);
    metrics[2]=pango_layout_get_line_count(layout);metrics[3]=pango_layout_get_unknown_glyphs_count(layout);
    if(metrics[0]<0||metrics[1]<0||metrics[0]>262144||metrics[1]>262144||metrics[2]<1||metrics[2]>4096||metrics[3]<0)goto done;
    metrics[4]=metrics[0]>w||metrics[1]>h;
    if(!draw){status=0;goto done;}
    cairo_set_source_rgba(ctx,(color>>24)/255.0,((color>>16)&255u)/255.0,((color>>8)&255u)/255.0,1);cairo_move_to(ctx,0,0);
    pango_cairo_show_layout(ctx,layout);cairo_surface_flush(surface);
    if(cairo_status(ctx)!=0||cairo_surface_status(surface)!=0)goto done;
    unsigned char *data=cairo_image_surface_get_data(surface);int stride=cairo_image_surface_get_stride(surface);
    if(!data||stride<w*4)goto done;
    packed=malloc((size_t)w*(size_t)h*sizeof *packed);if(!packed){status=-3;goto done;}
    for(int py=0;py<h;py++)for(int px=0;px<w;px++){
        uint32_t pixel;memcpy(&pixel,data+(size_t)py*(size_t)stride+(size_t)px*4,4);
        packed[(size_t)py*(size_t)w+(size_t)px]=pack((pixel>>16)&255u,(pixel>>8)&255u,pixel&255u,pixel>>24,color&255u);
    }
    status=moraine_desktop_blend_rgba(hdl,x,y,w,h,packed);
done:
    free(packed);
    if(description)pango_font_description_free(description);
    if(layout)g_object_unref(layout);if(context)g_object_unref(context);
    if(ctx)cairo_destroy(ctx);if(surface)cairo_surface_destroy(surface);
    return status;
}
#endif
int32_t moraine_desktoptext_layout(int32_t window,int32_t x,int32_t y,int32_t w,int32_t h,int32_t font,uint32_t color,int32_t draw){
    valid=0;memset(metrics,0,sizeof metrics);
    if(w<1||w>1024||h<1||h>768||font<8||font>48||draw<0||draw>1||!moraine_desktop_bounds(window,x,y,w,h)||!valid_text(staged,length))return -1;
    if(!length){valid=1;return 0;}
    int status=platform_layout(window,x,y,w,h,font,color,draw);
    if(status==0)valid=1;
    return status;
}
int32_t moraine_desktoptext_metric(int32_t i){return valid&&i>=0&&i<5?metrics[i]:-1;}
