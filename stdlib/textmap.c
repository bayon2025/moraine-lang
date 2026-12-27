#include <stdint.h>
#include <stdlib.h>
#include <string.h>

/* Byte-identical key equality, with validated Unicode scalar UTF-8. */
enum { EMPTY=0, LIVE=1, DEAD=2, MAX_CAP=16384, MAX_LEN=MAX_CAP/2,
       MAX_KEY=4096, MAX_KEY_BYTES=1048576 };
struct entry { unsigned char *key; uint32_t size, hash, value, state; };
struct moraine_textmap { struct entry *data; uint32_t len, cap, used, key_bytes; };
_Static_assert(sizeof(struct entry)*MAX_CAP <= 524288, "text map slot limit");
uint32_t moraine_str_scalars(const unsigned char *,uint32_t);
static int valid(const unsigned char *key,uint32_t size) {
    return size<=MAX_KEY && moraine_str_scalars(key,size)!=UINT32_MAX;
}
static uint32_t hash_bytes(const unsigned char *key,uint32_t size) {
    uint32_t h=UINT32_C(2166136261);
    for(uint32_t i=0;i<size;i++){h^=key[i];h*=UINT32_C(16777619);}
    h^=h>>16;return h;
}
static uint32_t locate(const struct moraine_textmap *m,const unsigned char *key,uint32_t size,uint32_t hash,int *found) {
    *found=0;if(!m->cap)return UINT32_MAX;
    uint32_t dead=UINT32_MAX,at=hash&(m->cap-1);
    for(uint32_t i=0;i<m->cap;i++,at=(at+1)&(m->cap-1)) {
        const struct entry *e=&m->data[at];
        if(e->state==EMPTY)return dead==UINT32_MAX?at:dead;
        if(e->state==DEAD){if(dead==UINT32_MAX)dead=at;}
        else if(e->hash==hash && e->size==size && (!size || !memcmp(e->key,key,size))) {*found=1;return at;}
    }
    return dead;
}
static void insert(struct moraine_textmap *m,uint32_t at,struct entry e) {
    if(m->data[at].state==EMPTY)++m->used;
    m->data[at]=e;++m->len;m->key_bytes+=e.size;
}
static int rebuild(struct moraine_textmap *m,uint32_t cap) {
    struct entry *data=calloc(cap,sizeof *data);if(!data)return 0;
    struct moraine_textmap next={data,0,cap,0,0};
    for(uint32_t i=0;i<m->cap;i++)if(m->data[i].state==LIVE){
        int found;struct entry e=m->data[i];
        uint32_t at=locate(&next,e.key,e.size,e.hash,&found);insert(&next,at,e);
    }
    free(m->data);*m=next;return 1; /* transfers key ownership, no key copies */
}
int32_t moraine_textmap_put(struct moraine_textmap *m,const unsigned char *key,uint32_t size,uint32_t value) {
    if(!valid(key,size))return -1;
    int found;uint32_t hash=hash_bytes(key,size),at=locate(m,key,size,hash,&found);
    if(found){m->data[at].value=value;return 1;}
    if(m->len>=MAX_LEN || size>MAX_KEY_BYTES-m->key_bytes)return 0;
    unsigned char *copy=NULL;
    if(size){copy=malloc(size);if(!copy)return 0;memcpy(copy,key,size);}
    uint32_t cap=m->cap;
    if(!cap)cap=8;else if(m->len+1>cap/2)cap*=2;
    if(cap!=m->cap || (m->used>=cap*3/4 && at!=UINT32_MAX && m->data[at].state==EMPTY)){
        if(!rebuild(m,cap)){free(copy);return 0;}
        at=locate(m,copy,size,hash,&found);
    }
    if(at==UINT32_MAX){free(copy);return 0;}
    struct entry e={copy,size,hash,value,LIVE};insert(m,at,e);return 1;
}
int32_t moraine_textmap_get(struct moraine_textmap *m,const unsigned char *key,uint32_t size,uint32_t *out) {
    if(!valid(key,size))return -1;
    int found;uint32_t at=locate(m,key,size,hash_bytes(key,size),&found);
    if(!found)return 0;
    *out=m->data[at].value;return 1;
}
int32_t moraine_textmap_clear(struct moraine_textmap *m) {
    for(uint32_t i=0;i<m->cap;i++)if(m->data[i].state==LIVE)free(m->data[i].key);
    if(m->cap)memset(m->data,0,(size_t)m->cap*sizeof *m->data);
    m->len=0;m->used=0;m->key_bytes=0;return 1;
}
int32_t moraine_textmap_remove(struct moraine_textmap *m,const unsigned char *key,uint32_t size,uint32_t *out) {
    if(!valid(key,size))return -1;
    int found;uint32_t at=locate(m,key,size,hash_bytes(key,size),&found);
    if(!found)return 0;
    struct entry *e=&m->data[at];*out=e->value;m->key_bytes-=e->size;free(e->key);
    e->key=NULL;e->size=0;e->state=DEAD;
    if(--m->len==0)moraine_textmap_clear(m);
    return 1;
}
int32_t moraine_textmap_drop(struct moraine_textmap *m) {
    moraine_textmap_clear(m);free(m->data);*m=(struct moraine_textmap){0};return 1;
}
