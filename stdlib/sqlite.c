#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#include <sqlite3.h>
#else
#include "sqlite_abi.h"
#endif
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

// One connection, eight statements, no shared mutable access from parallel workers.
enum { SLOTS=8, CAP=4096, INVALID=-1, PATH=-2, BUSY=-3, LIMIT=-4 };
static sqlite3 *db;
static int32_t connection, next_connection;
static struct statement {
    sqlite3_stmt *ptr;
    int32_t generation;
    int state, params;
    uint32_t bound;
} slots[SLOTS];
static unsigned char stage[CAP+1];
static size_t staged;
static int budget;
static int32_t result(int rc) { return rc==SQLITE_OK?0:-100-rc; }
static int valid_db(int32_t token) { return db && token==connection; }
static struct statement *lookup(int32_t token) {
    if(token<16 || token%2) return NULL;
    struct statement *s=&slots[(token%16)/2];
    return s->ptr && s->generation==token/16?s:NULL;
}
int32_t moraine_db_stage_reset(void) { staged=0; stage[0]=0; return 0; }
int32_t moraine_db_stage_byte(uint64_t byte) {
    if(byte>255 || staged==CAP)return LIMIT;
    stage[staged++]=(unsigned char)byte; stage[staged]=0; return 0;
}
static int private_file(const char *name, int missing_ok) {
    struct stat st;
    if(lstat(name,&st))return missing_ok && errno==ENOENT;
    return S_ISREG(st.st_mode) && st.st_uid==geteuid() && st.st_nlink==1 &&
      !(st.st_mode&077) && st.st_size>=0 && st.st_size<=16*1024*1024;
}
static int absent(const char *name) {
    struct stat st;
    return lstat(name,&st)<0 && errno==ENOENT;
}
static int authorizer(void *ctx,int action,const char *a,const char *b,const char *schema,const char *source) {
    (void)ctx;(void)a;
    if(source || (schema && strcmp(schema,"main")))return SQLITE_DENY;
    switch(action) {
      case SQLITE_SELECT: case SQLITE_READ: case SQLITE_INSERT: case SQLITE_UPDATE:
      case SQLITE_DELETE: case SQLITE_CREATE_TABLE: case SQLITE_CREATE_INDEX:
      case SQLITE_TRANSACTION: return SQLITE_OK;
      case SQLITE_FUNCTION:
        return b && (!strcmp(b,"count") || !strcmp(b,"sum") || !strcmp(b,"length") ||
          !strcmp(b,"typeof") || !strcmp(b,"min") || !strcmp(b,"max"))?SQLITE_OK:SQLITE_DENY;
      default:return SQLITE_DENY;
    }
}
static int progress(void *ctx) { (void)ctx; return --budget<=0; }
static int engine_open(const char *name) {
    int rc=sqlite3_open_v2(name,&db,SQLITE_OPEN_READWRITE|SQLITE_OPEN_NOFOLLOW,NULL);
    if(rc!=SQLITE_OK)goto fail;
    // Extension loading is disabled on a new connection; never enable it.
    if((rc=sqlite3_db_config(db,SQLITE_DBCONFIG_DEFENSIVE,1,NULL)) ||
       (rc=sqlite3_db_config(db,SQLITE_DBCONFIG_TRUSTED_SCHEMA,0,NULL)) ||
       (rc=sqlite3_busy_timeout(db,250)) ||
       (rc=sqlite3_exec(db,"PRAGMA temp_store=MEMORY; PRAGMA journal_mode=DELETE; PRAGMA page_size=4096; PRAGMA max_page_count=256;",NULL,NULL,NULL)))goto fail;
    sqlite3_limit(db,SQLITE_LIMIT_LENGTH,1024*1024);
    sqlite3_limit(db,SQLITE_LIMIT_SQL_LENGTH,CAP);
    sqlite3_limit(db,SQLITE_LIMIT_COLUMN,32);
    sqlite3_limit(db,SQLITE_LIMIT_EXPR_DEPTH,32);
    sqlite3_limit(db,SQLITE_LIMIT_COMPOUND_SELECT,4);
    sqlite3_limit(db,SQLITE_LIMIT_VDBE_OP,100000);
    sqlite3_limit(db,SQLITE_LIMIT_FUNCTION_ARG,16);
    sqlite3_limit(db,SQLITE_LIMIT_ATTACHED,0);
    sqlite3_limit(db,SQLITE_LIMIT_VARIABLE_NUMBER,16);
    sqlite3_limit(db,SQLITE_LIMIT_TRIGGER_DEPTH,0);
    sqlite3_limit(db,SQLITE_LIMIT_WORKER_THREADS,0);
    // Existing private DBs may use another page size (up to 64KiB);
    // 256 pages therefore bound newly grown databases to at most 16MiB.
    if((rc=sqlite3_set_authorizer(db,authorizer,NULL)))goto fail;
    sqlite3_progress_handler(db,1000,progress,NULL);
    return SQLITE_OK;
fail:
    if(db)sqlite3_close(db);
    db=NULL;return rc;
}
int32_t moraine_db_open(void) {
    if(db)return BUSY;
    if(sqlite3_libversion_number()<3031000 || next_connection>=INT32_MAX-2)return LIMIT;
    if(staged<4 || staged>64 || strcmp((char*)stage+staged-3,".db"))return PATH;
    for(size_t i=0;i<staged-3;i++){
        unsigned char c=stage[i];
        if(!((c>='A'&&c<='Z')||(c>='a'&&c<='z')||(c>='0'&&c<='9')||c=='_'||c=='-'))return PATH;
    }
    struct stat cwd;
    if(stat(".",&cwd)||!S_ISDIR(cwd.st_mode)||cwd.st_uid!=geteuid()||(cwd.st_mode&077))return PATH;
    char name[65], side[80];
    memcpy(name,stage,staged+1);
    const char *suffixes[]={"-journal","-wal","-shm"};
    for(int i=0;i<3;i++){snprintf(side,sizeof side,"%s%s",name,suffixes[i]);if(!absent(side))return PATH;}
    if(!private_file(name,1))return PATH;
    if(absent(name)){
        int fd=open(name,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC,0600);
        if(fd<0)return PATH;
        if(close(fd))return PATH;
    }
    if(!private_file(name,0))return PATH;
    int rc=engine_open(name);
    if(rc!=SQLITE_OK)return result(rc);
    next_connection+=2;
    return connection=next_connection-1;
}
int32_t moraine_db_close(int32_t token) {
    if(!valid_db(token))return INVALID;
    for(int i=0;i<SLOTS;i++)if(slots[i].ptr)return BUSY;
    int rc=sqlite3_close(db);
    if(rc==SQLITE_OK){db=NULL;connection=0;}
    return result(rc);
}
int32_t moraine_db_prepare(int32_t token) {
    if(!valid_db(token)||!staged||memchr(stage,0,staged))return INVALID;
    int i=0;
    for(;i<SLOTS;i++)if(!slots[i].ptr && slots[i].generation<(INT32_MAX-16)/16)break;
    if(i==SLOTS)return LIMIT;
    sqlite3_stmt *q=NULL;const char *tail=NULL;
    budget=100;
    int rc=sqlite3_prepare_v2(db,(char*)stage,(int)staged,&q,&tail);
    if(rc!=SQLITE_OK){if(q)sqlite3_finalize(q);return result(rc);}
    if(!q)return INVALID;
    const char *end=(char*)stage+staged;
    while(tail<end && (*tail==' '||*tail=='\t'||*tail=='\r'||*tail=='\n'))tail++;
    int n=sqlite3_bind_parameter_count(q);
    if(tail!=end || n>16){sqlite3_finalize(q);return INVALID;}
    for(int j=1;j<=n;j++)if(sqlite3_bind_parameter_name(q,j)){sqlite3_finalize(q);return INVALID;}
    struct statement *s=&slots[i];s->ptr=q;s->generation++;s->state=0;s->params=n;s->bound=0;
    return s->generation*16+i*2;
}
static struct statement *binding(int32_t token,int32_t index) {
    struct statement *s=lookup(token);
    return s && !s->state && index>=1 && index<=s->params?s:NULL;
}
static int32_t bound(struct statement *s,int index,int rc) {
    if(rc==SQLITE_OK)s->bound|=1u<<(index-1);
    else s->bound&=~(1u<<(index-1));
    return result(rc);
}
int32_t moraine_db_bind_int(int32_t token,int32_t index,int32_t value) {
    struct statement *s=binding(token,index);
    return s?bound(s,index,sqlite3_bind_int(s->ptr,index,value)):INVALID;
}
int32_t moraine_db_bind_i64(int32_t token,int32_t index,int64_t value) {
    struct statement *s=binding(token,index);
    return s?bound(s,index,sqlite3_bind_int64(s->ptr,index,(sqlite3_int64)value)):INVALID;
}
int32_t moraine_db_bind_null(int32_t token,int32_t index) {
    struct statement *s=binding(token,index);
    return s?bound(s,index,sqlite3_bind_null(s->ptr,index)):INVALID;
}
int32_t moraine_db_bind_text(int32_t token,int32_t index) {
    struct statement *s=binding(token,index);
    return s?bound(s,index,sqlite3_bind_text(s->ptr,index,(char*)stage,(int)staged,SQLITE_TRANSIENT)):INVALID;
}
int32_t moraine_db_step(int32_t token) {
    struct statement *s=lookup(token);
    if(!s || s->state==2 || s->bound!=((1u<<s->params)-1))return INVALID;
    budget=100;int rc=sqlite3_step(s->ptr);
    if(rc==SQLITE_ROW){s->state=1;return 1;}
    s->state=2;return rc==SQLITE_DONE?0:result(rc);
}
int32_t moraine_db_finalize(int32_t token) {
    struct statement *s=lookup(token);if(!s)return INVALID;
    sqlite3_stmt *q=s->ptr;s->ptr=NULL;int rc=sqlite3_finalize(q);return result(rc);
}
static struct statement *column(int32_t token,int32_t index) {
    struct statement *s=lookup(token);
    return s && s->state==1 && index>=0 && index<sqlite3_column_count(s->ptr)?s:NULL;
}
int32_t moraine_db_kind(int32_t token,int32_t index) {
    struct statement *s=column(token,index);
    return s?sqlite3_column_type(s->ptr,index):INVALID;
}
int64_t moraine_db_integer(int32_t token,int32_t index) {
    struct statement *s=column(token,index);
    if(!s || sqlite3_column_type(s->ptr,index)!=SQLITE_INTEGER)return INT64_MIN;
    return sqlite3_column_int64(s->ptr,index);
}
uint64_t moraine_db_text_size(int32_t token,int32_t index) {
    struct statement *s=column(token,index);
    if(!s || sqlite3_column_type(s->ptr,index)!=SQLITE_TEXT || !sqlite3_column_text(s->ptr,index))return UINT64_MAX;
    int n=sqlite3_column_bytes(s->ptr,index);
    return n>=0 && n<=CAP?(uint64_t)n:UINT64_MAX;
}
uint64_t moraine_db_text_byte(int32_t token,int32_t index,uint64_t offset) {
    uint64_t n=moraine_db_text_size(token,index);
    if(n==UINT64_MAX || offset>=n)return UINT64_MAX;
    return sqlite3_column_text(lookup(token)->ptr,index)[offset];
}
