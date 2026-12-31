#include <stdint.h>
#include <stdlib.h>
#include <string.h>

/* Separate state field: every key/value bit pattern is available. */
enum { EMPTY=0, LIVE=1, DEAD=2, MAX_CAP=65536, MAX_LEN=MAX_CAP/2 };
struct entry { uint32_t key, value, state; };
struct moraine_map { struct entry *data; uint32_t len, cap, used; };
_Static_assert(sizeof(struct entry)*MAX_CAP <= 1048576, "map byte limit");

static uint32_t hash(uint32_t k) {
    k ^= k >> 16; k *= UINT32_C(0x7feb352d);
    k ^= k >> 15; k *= UINT32_C(0x846ca68b);
    return k ^ (k >> 16);
}
/* Return existing live entry or reusable insertion slot. Bounded even with tombstones. */
static uint32_t locate(const struct moraine_map *m, uint32_t key, int *found) {
    *found=0;
    if (!m->cap) return UINT32_MAX;
    uint32_t first_dead=UINT32_MAX, slot=hash(key)&(m->cap-1);
    for(uint32_t n=0;n<m->cap;n++,slot=(slot+1)&(m->cap-1)) {
        const struct entry *e=&m->data[slot];
        if(e->state==EMPTY) return first_dead==UINT32_MAX?slot:first_dead;
        if(e->state==DEAD) { if(first_dead==UINT32_MAX) first_dead=slot; }
        else if(e->key==key) { *found=1; return slot; }
    }
    return first_dead;
}
static void insert_at(struct moraine_map *m,uint32_t at,uint32_t key,uint32_t value) {
    struct entry *e=&m->data[at];
    if(e->state==EMPTY) ++m->used;
    e->state=LIVE; e->key=key; e->value=value; ++m->len;
}
static int rebuild(struct moraine_map *m,uint32_t cap) {
    struct entry *data=calloc(cap,sizeof *data);
    if(!data) return 0;
    struct moraine_map next={data,0,cap,0};
    for(uint32_t i=0;i<m->cap;i++) if(m->data[i].state==LIVE) {
        int found; struct entry e=m->data[i];
        uint32_t at=locate(&next,e.key,&found);
        insert_at(&next,at,e.key,e.value);
    }
    free(m->data); *m=next; return 1;
}
int32_t moraine_map_put(struct moraine_map *m,uint32_t key,uint32_t value) {
    int found; uint32_t at=locate(m,key,&found);
    if(found) { m->data[at].value=value; return 1; }
    if(m->len>=MAX_LEN) return 0;
    uint32_t cap=m->cap;
    if(!cap) cap=8;
    else if(m->len+1>cap/2) cap*=2;
    if(cap!=m->cap || (m->used>=cap*3/4 && at!=UINT32_MAX && m->data[at].state==EMPTY)) {
        if(!rebuild(m,cap)) return 0;
        at=locate(m,key,&found);
    }
    if(at==UINT32_MAX) return 0;
    insert_at(m,at,key,value);return 1;
}
int32_t moraine_map_get(struct moraine_map *m,uint32_t key,uint32_t *out) {
    int found;uint32_t at=locate(m,key,&found);
    if(!found) return 0;
    *out=m->data[at].value;return 1;
}
int32_t moraine_map_clear(struct moraine_map *m) {
    if(m->cap) memset(m->data,0,(size_t)m->cap*sizeof *m->data);
    m->len=0;m->used=0;return 1;
}
int32_t moraine_map_remove(struct moraine_map *m,uint32_t key,uint32_t *out) {
    int found;uint32_t at=locate(m,key,&found);
    if(!found) return 0;
    *out=m->data[at].value;m->data[at].state=DEAD;
    if(--m->len==0) moraine_map_clear(m);
    return 1;
}

/* Zero starts/ends traversal. Return one-based cursors, never entry pointers. */
uint32_t moraine_map_next(const struct moraine_map *m, uint32_t after) {
    for (uint32_t i=after;i<m->cap;i++)
        if (m->data[i].state==LIVE) return i+1;
    return 0;
}
int32_t moraine_map_key(const struct moraine_map *m,uint32_t cursor,uint32_t *out) {
    if (!cursor || cursor>m->cap || m->data[cursor-1].state!=LIVE) return 0;
    *out=m->data[cursor-1].key;
    return 1;
}
int32_t moraine_set_insert(struct moraine_map *m,uint32_t key) {
    int found;
    locate(m,key,&found);
    return found || moraine_map_put(m,key,1);
}
