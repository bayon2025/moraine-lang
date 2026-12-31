#include <stdint.h>
#include <stdlib.h>
#include <string.h>
struct moraine_vec { unsigned char *data; uint32_t len, cap; };
enum { LIMIT = 1048576 };
/* One width-parametric runtime. Compiler supplies the actual width and
 * a typed stack value, so host byte order is preserved, no narrowing cast. */
static uint32_t max_elements(uint32_t width) {
    return width==1 || width==2 || width==4 || width==8 ? LIMIT/width : 0;
}
int32_t moraine_vec_reserve_t(struct moraine_vec *v,uint32_t size,uint32_t width) {
    uint32_t max=max_elements(width);
    if (!max || size>max || v->cap>max || v->len>v->cap) return 0;
    if (size<=v->cap) return 1;
    uint32_t cap=v->cap ? v->cap : 8;
    while (cap<size) cap=cap<=max/2 ? cap*2 : max;
    unsigned char *data=realloc(v->data,(size_t)cap*width);
    if (!data) return 0;
    v->data=data;v->cap=cap;return 1;
}
int32_t moraine_vec_push_t(struct moraine_vec *v,const void *value,uint32_t width) {
    uint32_t max=max_elements(width);
    if (!max || v->len>=max || !moraine_vec_reserve_t(v,v->len+1,width)) return 0;
    memcpy(v->data+(size_t)v->len*width,value,width);
    ++v->len;return 1;
}
int32_t moraine_vec_pop_t(struct moraine_vec *v,void *out,uint32_t width) {
    uint32_t max=max_elements(width);
    if (!max || !v->len || v->len>v->cap || v->cap>max) return 0;
    --v->len;memcpy(out,v->data+(size_t)v->len*width,width);return 1;
}
/* Preserve the original byte and 32-bit runtime ABI and legacy u8 sentinel. */
int32_t moraine_vec_reserve(struct moraine_vec *v,uint32_t size){return moraine_vec_reserve_t(v,size,1);}
int32_t moraine_vec_push(struct moraine_vec *v,uint32_t value){
    if(value>255)return 0; unsigned char item=(unsigned char)value;return moraine_vec_push_t(v,&item,1);
}
int32_t moraine_vec_pop(struct moraine_vec *v){unsigned char item;return moraine_vec_pop_t(v,&item,1)?item:-1;}
int32_t moraine_vec32_reserve(struct moraine_vec *v,uint32_t size){return moraine_vec_reserve_t(v,size,4);}
int32_t moraine_vec32_push(struct moraine_vec *v,uint32_t value){return moraine_vec_push_t(v,&value,4);}
int32_t moraine_vec32_pop(struct moraine_vec *v,uint32_t *out){return moraine_vec_pop_t(v,out,4);}

/* Strict scalar UTF-8, including U+0000. No C-string operations. */
static uint32_t scalar_width(const unsigned char *p, uint32_t n) {
    if (!n) return 0;
    unsigned char a=p[0];
    if (a < 0x80) return 1;
    if (a < 0xc2 || a > 0xf4) return 0;
    uint32_t w=a < 0xe0 ? 2 : (a < 0xf0 ? 3 : 4);
    if (n < w) return 0;
    unsigned char b=p[1];
    if ((a==0xe0 && b<0xa0) || (a==0xed && b>0x9f) ||
        (a==0xf0 && b<0x90) || (a==0xf4 && b>0x8f)) return 0;
    for(uint32_t i=1;i<w;i++) if(p[i]<0x80 || p[i]>0xbf) return 0;
    return w;
}
uint32_t moraine_str_scalars(const unsigned char *p, uint32_t n) {
    uint32_t at=0, count=0;
    while(at<n) {
        uint32_t w=scalar_width(p+at,n-at);
        if(!w) return UINT32_MAX;
        at+=w; ++count;
    }
    return count;
}
static int32_t append_valid(struct moraine_vec *v,const unsigned char *src,uint32_t n) {
    if(n>LIMIT-v->len || !moraine_vec_reserve(v,v->len+n)) return 0;
    if(n) memcpy(v->data+v->len,src,n);
    v->len+=n; return 1;
}
/* Compiler proves the source cannot alias the destination allocation. */
int32_t moraine_str_append(struct moraine_vec *v,const unsigned char *src,uint32_t n) {
    if(n>LIMIT-v->len || moraine_str_scalars(src,n)==UINT32_MAX) return 0;
    return append_valid(v,src,n);
}
int32_t moraine_str_append_slice(struct moraine_vec *v,const unsigned char *src,uint32_t n,uint32_t start,uint32_t count) {
    if(count>UINT32_MAX-start) return 0;
    uint32_t last_scalar=start+count, at=0, scalar=0, first=UINT32_MAX, last=UINT32_MAX;
    while(1) {
        if(scalar==start) first=at;
        if(scalar==last_scalar) last=at;
        if(at==n) break;
        uint32_t w=scalar_width(src+at,n-at);
        if(!w) return 0;
        at+=w; ++scalar;
    }
    if(first==UINT32_MAX || last==UINT32_MAX) return 0;
    return append_valid(v,last==first ? src : src+first,last-first);
}

/* Bounded resource vector. Payload byte capacity counts retained allocation
 * capacity, not just used UTF-8 bytes. Transfer descriptors only; no text copy.
 * The compiler guarantees independent live descriptors and validated strings. */
struct moraine_textvec { struct moraine_vec *data; uint32_t len, cap, bytes; };
enum { TEXTVEC_MAX = 4096 };
static int valid_textvec(const struct moraine_textvec *v) {
    return v->len<=v->cap && v->cap<=TEXTVEC_MAX && v->bytes<=LIMIT;
}
int32_t moraine_textvec_reserve(struct moraine_textvec *v,uint32_t size) {
    if(!valid_textvec(v)||size>TEXTVEC_MAX)return 0;
    if(size<=v->cap)return 1;
    uint32_t cap=v->cap?v->cap:8;
    while(cap<size)cap*=2;
    struct moraine_vec *data=realloc(v->data,(size_t)cap*sizeof *data);
    if(!data)return 0;
    v->data=data;v->cap=cap;return 1;
}
int32_t moraine_textvec_push_move(struct moraine_textvec *v,struct moraine_vec *text) {
    if(!valid_textvec(v)||text->len>text->cap||text->cap>LIMIT-v->bytes||v->len==TEXTVEC_MAX)return 0;
    if(!moraine_textvec_reserve(v,v->len+1))return 0;
    v->data[v->len++]=*text;v->bytes+=text->cap;
    *text=(struct moraine_vec){0};return 1;
}
int32_t moraine_textvec_pop_move(struct moraine_textvec *v,struct moraine_vec *out) {
    if(!valid_textvec(v)||!v->len||out->data||out->len||out->cap)return 0;
    struct moraine_vec item=v->data[v->len-1];
    if(item.cap>v->bytes)return 0;
    *out=item;v->bytes-=item.cap;
    v->data[--v->len]=(struct moraine_vec){0};return 1;
}
/* Copy into a fresh descriptor. Never expose a pointer into a growable vector. */
int32_t moraine_textvec_copy_at(const struct moraine_textvec *v,uint32_t index,struct moraine_vec *out) {
    if(!valid_textvec(v)||index>=v->len||out->data||out->len||out->cap)return 0;
    const struct moraine_vec *item=&v->data[index];
    return append_valid(out,item->data,item->len);
}
int32_t moraine_textvec_replace_move(struct moraine_textvec *v,uint32_t index,struct moraine_vec *text) {
    if(!valid_textvec(v)||index>=v->len||text->len>text->cap)return 0;
    struct moraine_vec *item=&v->data[index];
    if(item->cap>v->bytes||text->cap>LIMIT-(v->bytes-item->cap))return 0;
    v->bytes=v->bytes-item->cap+text->cap;
    free(item->data);
    *item=*text;
    *text=(struct moraine_vec){0};
    return 1;
}
int32_t moraine_textvec_at_len(const struct moraine_textvec *v,uint32_t index,uint32_t *out) {
    if(!valid_textvec(v)||index>=v->len)return 0;
    *out=v->data[index].len;return 1;
}
int32_t moraine_textvec_clear(struct moraine_textvec *v) {
    while(v->len){struct moraine_vec *item=&v->data[--v->len];if(item->data)free(item->data);*item=(struct moraine_vec){0};}
    v->bytes=0;return 1;
}
int32_t moraine_textvec_drop(struct moraine_textvec *v) {
    moraine_textvec_clear(v);if(v->data)free(v->data);*v=(struct moraine_textvec){0};return 1;
}

int32_t moraine_vec_remove_at(struct moraine_vec *v,uint32_t i,uint32_t width) {
    if(i>=v->len || v->len>v->cap || v->cap>max_elements(width))return 0;
    unsigned char *at=v->data+(size_t)i*width;
    memmove(at,at+width,(size_t)(v->len-i-1)*width);
    --v->len;
    return 1;
}
int32_t moraine_vec_contains(const struct moraine_vec *v,const void *item,uint32_t width) {
    if(!max_elements(width)||v->len>v->cap||v->cap>max_elements(width))return 0;
    for(uint32_t i=0;i<v->len;i++)
        if(!memcmp(v->data+(size_t)i*width,item,width))return 1;
    return 0;
}
int32_t moraine_textvec_remove_at(struct moraine_textvec *v,uint32_t i) {
    if(!valid_textvec(v)||i>=v->len||v->bytes<v->data[i].cap)return 0;
    v->bytes-=v->data[i].cap;
    free(v->data[i].data);
    memmove(v->data+i,v->data+i+1,(v->len-i-1)*sizeof *v->data);
    v->data[--v->len]=(struct moraine_vec){0};
    return 1;
}
int32_t moraine_textvec_contains(const struct moraine_textvec *v,const unsigned char *src,uint32_t n) {
    if(!valid_textvec(v))return 0;
    for(uint32_t i=0;i<v->len;i++)
        if(v->data[i].len==n && (!n || !memcmp(v->data[i].data,src,n)))return 1;
    return 0;
}

/* A min-heap over integer vector storage. Compare native-width values without
 * alignment assumptions, widening, or signed subtraction. */
static int heap_less(const void *a,const void *b,uint32_t width,int sign) {
#define LESS(T) do { T x,y; memcpy(&x,a,sizeof x); memcpy(&y,b,sizeof y); return x<y; } while(0)
    switch(width) {
    case 1: if(sign)LESS(int8_t); LESS(uint8_t);
    case 2: if(sign)LESS(int16_t); LESS(uint16_t);
    case 4: if(sign)LESS(int32_t); LESS(uint32_t);
    default: if(sign)LESS(int64_t); LESS(uint64_t);
    }
#undef LESS
}
int32_t moraine_heap_push(struct moraine_vec *v,const void *value,uint32_t w,int32_t sign) {
    if(!moraine_vec_push_t(v,value,w))return 0;
    uint32_t i=v->len-1;
    while(i) {
        uint32_t parent=(i-1)/2;
        if(!heap_less(value,v->data+parent*w,w,sign))break;
        memcpy(v->data+i*w,v->data+parent*w,w);
        i=parent;
    }
    memcpy(v->data+i*w,value,w);
    return 1;
}
int32_t moraine_heap_take(struct moraine_vec *v,void *out,uint32_t w,int32_t sign) {
    if(!v->len || v->len>v->cap || v->cap>max_elements(w))return 0;
    memcpy(out,v->data,w);
    if(!--v->len)return 1;
    unsigned char *last=v->data+v->len*w;
    uint32_t i=0;
    while(i<v->len/2) {
        uint32_t child=2*i+1;
        if(child+1<v->len && heap_less(v->data+(child+1)*w,v->data+child*w,w,sign))child++;
        if(!heap_less(v->data+child*w,last,w,sign))break;
        memcpy(v->data+i*w,v->data+child*w,w);
        i=child;
    }
    memcpy(v->data+i*w,last,w);
    return 1;
}

/* A unique optional integer slot. The descriptor uses the vector drop path. */
int32_t moraine_box_set(struct moraine_vec *box,const void *item,uint32_t width) {
    if(!max_elements(width))return 0;
    if(!box->data) {
        box->data=malloc(width);
        if(!box->data)return 0;
        box->cap=1;
    }
    memcpy(box->data,item,width);
    box->len=1;
    return 1;
}
int32_t moraine_box_get(const struct moraine_vec *box,void *item,uint32_t width) {
    if(!box->len || !max_elements(width))return 0;
    memcpy(item,box->data,width);
    return 1;
}
