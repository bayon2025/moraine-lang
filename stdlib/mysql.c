#define _XOPEN_SOURCE 700
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif
#include <mysql.h>
#include "mysql_sql.h"
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <limits.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

#if MYSQL_VERSION_ID < 80000 || defined(MARIADB_BASE_VERSION)
#error "std:mysql requires the installed Oracle MySQL 8.x client development ABI"
#endif

enum { CAP=4096, MAX=8, INVALID=-1, PATH=-2, BUSY=-3, LIMIT=-4 };
struct field_buffer {
    union {long long signed_value;unsigned long long unsigned_value;} integer;
    int32_t small;
    unsigned long length;
    bool null,error,unsign;
    int kind;
    unsigned char bytes[CAP];
};
// The hosted runtime dispatches these synchronous calls serially. Each
// connection owns its statement, binds and row until finalize, even across
// interleaved calls on other connections. No implicit connection selection.
enum { SLOTS=8 };
struct connection {
    MYSQL *db;
    MYSQL_STMT *stmt;
    int32_t db_token, stmt_token, pool;
    int transaction, executed, row, done, params, columns, rows, successful_dml;
    uint32_t bound;
    my_ulonglong affected;
    struct field_buffer input[MAX], output[MAX];
    MYSQL_BIND in_bind[MAX], out_bind[MAX];
};
static struct connection slots[SLOTS];
static int32_t pools[SLOTS], generation;
/* A service admission parent must never initialize the native client. */
extern void moraine_host_db_initialized(void);
extern uint64_t moraine_host_db_metric_start(void);
extern void moraine_host_db_metric_end(int phase,uint64_t start,int failed);
enum { DB_CONNECT, DB_PREPARE, DB_STEP, DB_COMMIT, DB_ROLLBACK, DB_ACQUIRE, DB_RELEASE };

static int32_t fresh(void){
    return generation==INT32_MAX ? LIMIT : ++generation;
}
static struct connection *lookup(int32_t token, bool statement){
    if(token<=0)return NULL;
    for(int i=0;i<SLOTS;i++){
        struct connection *c=&slots[i];
        if((statement?c->stmt_token:c->db_token)==token)return c;
    }
    return NULL;
}
static char host[254], ca_path[PATH_MAX];
static size_t nh,nca;
static char socket_name[sizeof(((struct sockaddr_un*)0)->sun_path)],user[65],password[129],database[65];
static unsigned char stage[CAP+1];
static size_t ns,nu,np,nd,staged;
// Keep the clearing call observable while allowing libc to zero entire bind
// buffers in bulk. Preserve the same full-buffer wipe on every exit path.
static void wipe(void *p, size_t n){
    static void *(*volatile clear_bytes)(void *, int, size_t) = memset;
    clear_bytes(p, 0, n);
}
int32_t moraine_mysql_reset(void){
    wipe(socket_name,sizeof socket_name);wipe(user,sizeof user);wipe(password,sizeof password);wipe(database,sizeof database);wipe(stage,sizeof stage);
    wipe(host,sizeof host);wipe(ca_path,sizeof ca_path);
    nh=nca=ns=nu=np=nd=staged=0;return 0;
}
int32_t moraine_mysql_byte(int32_t kind,uint64_t b){
    if(b>255)return INVALID;
    if(kind==1&&ns+1<sizeof socket_name&&b){socket_name[ns++]=(char)b;return 0;}
    if(kind==2&&nu+1<sizeof user&&b){user[nu++]=(char)b;return 0;}
    if(kind==3&&np+1<sizeof password&&b){password[np++]=(char)b;return 0;}
    if(kind==4&&nd+1<sizeof database&&b){database[nd++]=(char)b;return 0;}
    if(kind==6&&nh+1<sizeof host&&b){host[nh++]=(char)b;return 0;}
    if(kind==7&&nca+1<sizeof ca_path&&b){ca_path[nca++]=(char)b;return 0;}
    if(kind==5&&staged<CAP){stage[staged++]=(unsigned char)b;stage[staged]=0;return 0;}
    return LIMIT;
}
static int name(const char *p,size_t n){
    if(!n||n>64)return 0;
    for(size_t i=0;i<n;i++){
        unsigned char c=(unsigned char)p[i];
        if(!((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||c=='_'||c=='-'))return 0;
    }
    return 1;
}
// Never discover sockets or use default config. Parent directory must be explicit,
// canonical and private; the final entry must be an owned real Unix socket.
static int private_socket(void){
    if(ns<7||socket_name[0]!='/')return 0;
    for(size_t i=0;i<ns;i++)if((unsigned char)socket_name[i]<32||(unsigned char)socket_name[i]==127)return 0;
    char dir[sizeof socket_name];memcpy(dir,socket_name,ns+1);
    char *slash=strrchr(dir,'/');
    if(!slash||slash==dir)return 0;
    char *base=slash+1;size_t n=strlen(base);
    if(n<6||strcmp(base+n-5,".sock")||!name(base,n-5))return 0;
    *slash=0;
    char canonical[PATH_MAX];
    if(!realpath(dir,canonical)||strcmp(canonical,dir))return 0;
    struct stat st;
    if(lstat(dir,&st)||!S_ISDIR(st.st_mode)||st.st_uid!=geteuid()||(st.st_mode&077))return 0;
    if(lstat(socket_name,&st)||!S_ISSOCK(st.st_mode)||st.st_uid!=geteuid()||st.st_nlink!=1)return 0;
    return 1;
}
static int32_t db_error(struct connection *c){return c->db?(int32_t)(-1000-(int)mysql_errno(c->db)):INVALID;}
static int32_t stmt_error(struct connection *c){return c->stmt?(int32_t)(-1000-(int)mysql_stmt_errno(c->stmt)):INVALID;}
static void discard(struct connection *c){
    mysql_close(c->db);
    wipe(c,sizeof *c);
}
static int valid_endpoint(int32_t port){
    if(port<1||port>65535||!nh||ca_path[0]!='/')return 0;
    size_t label=0;
    for(size_t i=0;i<nh;i++){
        char b=host[i];
        if(b=='.'){
            if(!label||host[i-1]=='-')return 0;
            label=0;continue;
        }
        if(!((b>='a'&&b<='z')||(b>='A'&&b<='Z')||(b>='0'&&b<='9')||b=='-'))return 0;
        if((!label&&b=='-')||++label>63)return 0;
    }
    if(!label||host[nh-1]=='-')return 0;
    struct stat st;char canonical[PATH_MAX];
    return realpath(ca_path,canonical)&&!strcmp(ca_path,canonical)&&
           !lstat(ca_path,&st)&&S_ISREG(st.st_mode)&&(st.st_uid==geteuid()||st.st_uid==0)&&!(st.st_mode&022);
}
static int32_t connect_one(struct connection *c,int32_t pool,int32_t port){
    unsigned int protocol=port?MYSQL_PROTOCOL_TCP:MYSQL_PROTOCOL_SOCKET;
    unsigned int timeout=2,local_infile=0,mode=SSL_MODE_VERIFY_IDENTITY;
    unsigned long packet=1024*1024;
    bool cleartext=false;
    moraine_host_db_initialized();
    MYSQL *db=mysql_init(NULL);
    if(!db)return LIMIT;
    if(mysql_options(db,MYSQL_OPT_PROTOCOL,&protocol)||
       mysql_options(db,MYSQL_OPT_CONNECT_TIMEOUT,&timeout)||
       mysql_options(db,MYSQL_OPT_READ_TIMEOUT,&timeout)||
       mysql_options(db,MYSQL_OPT_WRITE_TIMEOUT,&timeout)||
       mysql_options(db,MYSQL_OPT_LOCAL_INFILE,&local_infile)||
       mysql_options(db,MYSQL_ENABLE_CLEARTEXT_PLUGIN,&cleartext)||
       mysql_options(db,MYSQL_DEFAULT_AUTH,"caching_sha2_password")||
       mysql_options(db,MYSQL_OPT_MAX_ALLOWED_PACKET,&packet)||
       mysql_options(db,MYSQL_SET_CHARSET_NAME,"utf8mb4"))goto fail;
    if(port&&(mysql_options(db,MYSQL_OPT_SSL_CA,ca_path)||
              mysql_options(db,MYSQL_OPT_TLS_VERSION,"TLSv1.2,TLSv1.3")||
              mysql_options(db,MYSQL_OPT_SSL_MODE,&mode)))goto fail;
    // UPDATE counts matched rows, including an identical replacement.
    if(!mysql_real_connect(db,port?host:"localhost",user,password,database,
                           (unsigned)port,port?NULL:socket_name,CLIENT_FOUND_ROWS))goto fail;
    if((port&&!mysql_get_ssl_cipher(db))||mysql_set_character_set(db,"utf8mb4"))goto fail;
    c->db=db;
    c->pool=pool;
    return 0;
fail:{
    int32_t code=-1000-(int)mysql_errno(db);
    mysql_close(db);
    return code;
}}
static int32_t *pool_slot(int32_t token){
    for(int i=0;i<SLOTS;i++)if(pools[i]==token)return &pools[i];
    return NULL;
}
int32_t moraine_mysql_pool_close(int32_t pool){
    int32_t *id=pool_slot(pool);
    if(!id||pool<=0)return INVALID;
    for(int i=0;i<SLOTS;i++)if(slots[i].pool==pool&&slots[i].db_token)return BUSY;
    for(int i=0;i<SLOTS;i++)if(slots[i].pool==pool)discard(&slots[i]);
    *id=0;
    return 0;
}
// count=0 is reserved for a standalone connection. Never retain credentials
// for implicit reconnects or retries of a possibly committed transaction.
static int32_t open_group_impl(int32_t port,int32_t count){
    if(count<0||count>SLOTS||!name(user,nu)||!name(database,nd)||!np)return INVALID;
    for(size_t i=0;i<np;i++)if((unsigned char)password[i]<32||(unsigned char)password[i]>126)return INVALID;
    if(port?!valid_endpoint(port):!private_socket())return PATH;
    int available=0;
    for(int i=0;i<SLOTS;i++)if(!slots[i].db)available++;
    if(available<(count?count:1))return BUSY;
    int32_t token=fresh();
    if(token<0)return token;
    if(count){
        int32_t *id=pool_slot(0);
        if(!id)return BUSY;
        *id=token;
    }
    for(int i=0;i<SLOTS;i++){
        struct connection *c=&slots[i];
        if(c->db)continue;
        int32_t status=connect_one(c,count?token:0,port);
        if(status){
            if(count)moraine_mysql_pool_close(token);
            return status;
        }
        if(!count){c->db_token=token;break;}
        if(--count==0)break;
    }
    return token;
}
static int32_t open_group(int32_t port,int32_t count){
    uint64_t start=moraine_host_db_metric_start();
    int32_t rc=open_group_impl(port,count);
    moraine_host_db_metric_end(DB_CONNECT,start,rc<=0);
    return rc;
}
int32_t moraine_mysql_open(void){return open_group(0,0);}
int32_t moraine_mysql_pool_open(int32_t count){return count>0?open_group(0,count):INVALID;}
int32_t moraine_mysql_open_tls(int32_t port,int32_t count){
    if(port<=0)return INVALID;
    return open_group(port,count);
}
int32_t moraine_mysql_pool_size(int32_t pool){
    if(pool<=0||!pool_slot(pool))return INVALID;
    int32_t count=0;
    for(int i=0;i<SLOTS;i++)if(slots[i].pool==pool)count++;
    return count;
}
int32_t moraine_mysql_pool_idle(int32_t pool){
    if(pool<=0||!pool_slot(pool))return INVALID;
    int32_t count=0;
    for(int i=0;i<SLOTS;i++)if(slots[i].pool==pool&&!slots[i].db_token)count++;
    return count;
}
static int32_t acquire_impl(int32_t pool){
    if(pool<=0||!pool_slot(pool))return INVALID;
    int32_t error=BUSY;
    for(int i=0;i<SLOTS;i++){
        struct connection *c=&slots[i];
        if(c->pool!=pool||c->db_token)continue;
        if(mysql_ping(c->db)){error=db_error(c);discard(c);continue;}
        int32_t token=fresh();
        if(token<0)return token;
        c->db_token=token;
        return token;
    }
    return error;
}
int32_t moraine_mysql_acquire(int32_t pool){
    uint64_t start=moraine_host_db_metric_start();
    int32_t rc=acquire_impl(pool);
    moraine_host_db_metric_end(DB_ACQUIRE,start,rc<=0);
    return rc;
}
static int32_t release_impl(int32_t pool,int32_t token){
    struct connection *c=lookup(token,false);
    if(!c||pool<=0||c->pool!=pool)return INVALID;
    if(c->stmt)return BUSY;
    if((c->transaction&&mysql_rollback(c->db))||mysql_reset_connection(c->db)||
       mysql_set_character_set(c->db,"utf8mb4")||mysql_autocommit(c->db,1)){
        int32_t error=db_error(c);
        discard(c);
        return error;
    }
    c->transaction=0;
    c->db_token=0;
    return 0;
}
int32_t moraine_mysql_release(int32_t pool,int32_t token){
    uint64_t start=moraine_host_db_metric_start();
    int32_t rc=release_impl(pool,token);
    moraine_host_db_metric_end(DB_RELEASE,start,rc!=0);
    return rc;
}
int32_t moraine_mysql_close(int32_t token){
    struct connection *c=lookup(token,false);
    if(!c)return INVALID;
    if(c->stmt||c->pool)return BUSY;
    int32_t status=0;
    if(c->transaction&&mysql_rollback(c->db))status=db_error(c);
    discard(c);return status;
}
int32_t moraine_mysql_begin(int32_t token){
    struct connection *c=lookup(token,false);
    if(!c||c->stmt||c->transaction)return INVALID;
    if(mysql_autocommit(c->db,0))return db_error(c);
    c->transaction=1;return 0;
}
static int32_t end_transaction(int32_t token,int commit){
    struct connection *c=lookup(token,false);
    if(!c||c->stmt||!c->transaction)return INVALID;
    // A failed COMMIT may already be durable. Never return this lease
    // to the pool or let the caller issue another statement on it.
    if((commit?mysql_commit(c->db):mysql_rollback(c->db)) ||
       mysql_autocommit(c->db,1)){
        int32_t error=db_error(c);
        discard(c);
        return error;
    }
    c->transaction=0;return 0;
}
int32_t moraine_mysql_commit(int32_t token){
    uint64_t start=moraine_host_db_metric_start();int32_t rc=end_transaction(token,1);
    moraine_host_db_metric_end(DB_COMMIT,start,rc!=0);return rc;
}
int32_t moraine_mysql_rollback(int32_t token){
    uint64_t start=moraine_host_db_metric_start();int32_t rc=end_transaction(token,0);
    moraine_host_db_metric_end(DB_ROLLBACK,start,rc!=0);return rc;
}
static void clear_stmt(struct connection *c){
    wipe(c->input,sizeof c->input);wipe(c->output,sizeof c->output);wipe(c->in_bind,sizeof c->in_bind);wipe(c->out_bind,sizeof c->out_bind);
    c->params=c->columns=c->executed=c->row=c->done=c->rows=c->successful_dml=0;c->bound=0;c->affected=0;c->stmt_token=0;
}
static int32_t prepare_impl(int32_t token){
    struct connection *c=lookup(token,false);
    if(!c)return INVALID;
    if(c->stmt)return BUSY;
    if(generation==INT32_MAX)return LIMIT;
    int n=moraine_mysql_sql_params((char*)stage,staged);
    if(n<0)return INVALID;
    c->stmt=mysql_stmt_init(c->db);if(!c->stmt)return LIMIT;
    if(mysql_stmt_prepare(c->stmt,(char*)stage,(unsigned long)staged)||mysql_stmt_param_count(c->stmt)!=(unsigned long)n){
        int32_t code=stmt_error(c);mysql_stmt_close(c->stmt);c->stmt=NULL;return code;
    }
    clear_stmt(c);c->params=n;c->stmt_token=fresh();return c->stmt_token;
}
int32_t moraine_mysql_prepare(int32_t token){
    uint64_t start=moraine_host_db_metric_start();
    int32_t rc=prepare_impl(token);
    moraine_host_db_metric_end(DB_PREPARE,start,rc<=0);
    return rc;
}
static struct field_buffer *binding(struct connection *c,int32_t index,enum enum_field_types type){
    if(!c||c->executed||index<1||index>c->params)return NULL;
    int i=index-1;struct field_buffer *v=&c->input[i];MYSQL_BIND *b=&c->in_bind[i];
    wipe(v,sizeof *v);memset(b,0,sizeof *b);
    b->buffer_type=type;b->length=&v->length;b->is_null=&v->null;
    c->bound|=1u<<i;return v;
}
int32_t moraine_mysql_bind_int(int32_t token,int32_t index,int32_t value){
    struct connection *c=lookup(token,true);
    struct field_buffer *v=binding(c,index,MYSQL_TYPE_LONG);if(!v)return INVALID;
    v->small=value;v->length=sizeof value;
    c->in_bind[index-1].buffer=&v->small;c->in_bind[index-1].buffer_length=sizeof value;return 0;
}
int32_t moraine_mysql_bind_i64(int32_t token,int32_t index,int64_t value){
    struct connection *c=lookup(token,true);
    struct field_buffer *v=binding(c,index,MYSQL_TYPE_LONGLONG);if(!v)return INVALID;
    v->integer.signed_value=(long long)value;v->length=sizeof v->integer.signed_value;
    c->in_bind[index-1].buffer=&v->integer.signed_value;
    c->in_bind[index-1].buffer_length=v->length;return 0;
}
int32_t moraine_mysql_bind_u64(int32_t token,int32_t index,uint64_t value){
    struct connection *c=lookup(token,true);
    struct field_buffer *v=binding(c,index,MYSQL_TYPE_LONGLONG);if(!v)return INVALID;
    v->integer.unsigned_value=(unsigned long long)value;v->length=sizeof v->integer.unsigned_value;
    c->in_bind[index-1].buffer=&v->integer.unsigned_value;c->in_bind[index-1].is_unsigned=true;
    c->in_bind[index-1].buffer_length=v->length;return 0;
}
int32_t moraine_mysql_bind_null(int32_t token,int32_t index){
    struct connection *c=lookup(token,true);
    struct field_buffer *v=binding(c,index,MYSQL_TYPE_NULL);if(!v)return INVALID;
    v->null=true;return 0;
}
int32_t moraine_mysql_bind_text(int32_t token,int32_t index){
    struct connection *c=lookup(token,true);
    struct field_buffer *v=binding(c,index,MYSQL_TYPE_STRING);if(!v)return INVALID;
    memcpy(v->bytes,stage,staged);v->length=(unsigned long)staged;
    c->in_bind[index-1].buffer=v->bytes;c->in_bind[index-1].buffer_length=(unsigned long)staged;return 0;
}
static int make_columns(struct connection *c){
    unsigned int n=mysql_stmt_field_count(c->stmt);
    if(!n)return 0;
    if(n>MAX)return LIMIT;
    MYSQL_RES *meta=mysql_stmt_result_metadata(c->stmt);if(!meta)return stmt_error(c);
    MYSQL_FIELD *fields=mysql_fetch_fields(meta);
    int rc=0;
    for(unsigned int i=0;i<n;i++){
        struct field_buffer *v=&c->output[i];MYSQL_BIND *b=&c->out_bind[i];
        b->length=&v->length;b->is_null=&v->null;b->error=&v->error;
        switch(fields[i].type){
            case MYSQL_TYPE_TINY:case MYSQL_TYPE_SHORT:case MYSQL_TYPE_LONG:case MYSQL_TYPE_INT24:case MYSQL_TYPE_LONGLONG:
                v->kind=1;v->unsign=(fields[i].flags&UNSIGNED_FLAG)!=0;
                b->buffer_type=MYSQL_TYPE_LONGLONG;b->buffer=&v->integer;b->buffer_length=sizeof v->integer;b->is_unsigned=v->unsign;break;
            case MYSQL_TYPE_NEWDECIMAL:
                // Preserve DECIMAL digits and scale for SUM and AVG without a floating-point conversion.
                v->kind=3;b->buffer_type=MYSQL_TYPE_STRING;b->buffer=v->bytes;b->buffer_length=CAP;break;
            case MYSQL_TYPE_STRING:case MYSQL_TYPE_VAR_STRING:case MYSQL_TYPE_VARCHAR:
            case MYSQL_TYPE_BLOB:case MYSQL_TYPE_TINY_BLOB:case MYSQL_TYPE_MEDIUM_BLOB:case MYSQL_TYPE_LONG_BLOB:
                if(fields[i].charsetnr==63){rc=LIMIT;break;}
                v->kind=3;b->buffer_type=MYSQL_TYPE_STRING;b->buffer=v->bytes;b->buffer_length=CAP;break;
            default:rc=LIMIT;break;
        }
        if(rc)break;
    }
    mysql_free_result(meta);
    if(rc)return rc;
    if(mysql_stmt_bind_result(c->stmt,c->out_bind))return stmt_error(c);
    c->columns=(int)n;return 0;
}
static int32_t step_impl(int32_t token){
    struct connection *c=lookup(token,true);
    if(!c||c->done||c->bound!=((1u<<c->params)-1))return INVALID;
    c->row=0;
    if(!c->executed){
        c->executed=1;
        if((c->params&&mysql_stmt_bind_param(c->stmt,c->in_bind))||mysql_stmt_execute(c->stmt)){c->done=1;return stmt_error(c);}
        if(!mysql_stmt_field_count(c->stmt)){c->affected=mysql_stmt_affected_rows(c->stmt);c->successful_dml=1;c->done=1;return 0;}
        int rc=make_columns(c);if(rc){c->done=1;return rc;}
    }
    int rc=mysql_stmt_fetch(c->stmt);
    if(rc==MYSQL_NO_DATA){c->done=1;return 0;}
    if(rc||c->rows>=128){c->done=1;return rc==MYSQL_DATA_TRUNCATED||!rc?LIMIT:stmt_error(c);}
    for(int i=0;i<c->columns;i++)if(c->output[i].error){c->done=1;return LIMIT;}
    c->row=1;c->rows++;return 1;
}
int32_t moraine_mysql_step(int32_t token){
    uint64_t start=moraine_host_db_metric_start();
    int32_t rc=step_impl(token);
    moraine_host_db_metric_end(DB_STEP,start,rc<0);
    return rc;
}
int32_t moraine_mysql_finalize(int32_t token){
    struct connection *c=lookup(token,true);
    if(!c)return INVALID;
    MYSQL_STMT *q=c->stmt;c->stmt=NULL;int rc=mysql_stmt_close(q)?INVALID:0;
    clear_stmt(c);return rc;
}
int64_t moraine_mysql_affected(int32_t token){
    struct connection *c=lookup(token,true);
    if(!c||!c->successful_dml||c->affected>INT32_MAX)return INT64_MIN;
    return (int64_t)c->affected;
}
static struct field_buffer *column(int32_t token,int32_t index){
    struct connection *c=lookup(token,true);
    return c&&c->row&&index>=0&&index<c->columns?&c->output[index]:NULL;
}
int32_t moraine_mysql_kind(int32_t token,int32_t index){
    struct field_buffer *v=column(token,index);return v?(v->null?5:v->kind):INVALID;
}
int64_t moraine_mysql_integer(int32_t token,int32_t index){
    struct field_buffer *v=column(token,index);
    if(!v||v->null||v->kind!=1)return INT64_MIN;
    if(v->unsign){if(v->integer.unsigned_value>INT32_MAX)return INT64_MIN;return (int64_t)v->integer.unsigned_value;}
    return (int64_t)v->integer.signed_value;
}
// Separate validity from the numeric bits: both signed MIN and unsigned MAX
// are legitimate database values. Avoid signed/unsigned overflow conversions.
int32_t moraine_mysql_i64_ok(int32_t token,int32_t index){
    struct field_buffer *v=column(token,index);
    return v&&!v->null&&!v->error&&v->kind==1&&(!v->unsign||v->integer.unsigned_value<=INT64_MAX)?1:0;
}
int64_t moraine_mysql_i64_value(int32_t token,int32_t index){
    if(!moraine_mysql_i64_ok(token,index))return 0;
    struct field_buffer *v=column(token,index);
    return v->unsign?(int64_t)v->integer.unsigned_value:(int64_t)v->integer.signed_value;
}
int32_t moraine_mysql_u64_ok(int32_t token,int32_t index){
    struct field_buffer *v=column(token,index);
    return v&&!v->null&&!v->error&&v->kind==1&&(v->unsign||v->integer.signed_value>=0)?1:0;
}
uint64_t moraine_mysql_u64_value(int32_t token,int32_t index){
    if(!moraine_mysql_u64_ok(token,index))return 0;
    struct field_buffer *v=column(token,index);
    return v->unsign?(uint64_t)v->integer.unsigned_value:(uint64_t)v->integer.signed_value;
}
uint64_t moraine_mysql_text_size(int32_t token,int32_t index){
    struct field_buffer *v=column(token,index);
    return v&&!v->null&&v->kind==3&&v->length<=CAP?v->length:UINT64_MAX;
}
uint64_t moraine_mysql_text_byte(int32_t token,int32_t index,uint64_t offset){
    struct field_buffer *v=column(token,index);
    return v&&!v->null&&v->kind==3&&v->length<=CAP&&offset<v->length?v->bytes[offset]:UINT64_MAX;
}
