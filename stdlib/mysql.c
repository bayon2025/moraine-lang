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
static MYSQL *db;
static MYSQL_STMT *stmt;
static int32_t db_token,stmt_token,db_generation,stmt_generation;
static int transaction,executed,row,done,params,columns,rows,successful_dml;
static uint32_t bound;
static my_ulonglong affected;
struct field_buffer {
    union {long long signed_value;unsigned long long unsigned_value;} integer;
    int32_t small;
    unsigned long length;
    bool null,error,unsign;
    int kind;
    unsigned char bytes[CAP];
};
static struct field_buffer input[MAX],output[MAX];
static MYSQL_BIND in_bind[MAX],out_bind[MAX];
static char socket_name[sizeof(((struct sockaddr_un*)0)->sun_path)],user[65],password[129],database[65];
static unsigned char stage[CAP+1];
static size_t ns,nu,np,nd,staged;
static void wipe(void*p,size_t n){volatile unsigned char*b=p;while(n--)*b++=0;}
int32_t moraine_mysql_reset(void){
    wipe(socket_name,sizeof socket_name);wipe(user,sizeof user);wipe(password,sizeof password);wipe(database,sizeof database);wipe(stage,sizeof stage);
    ns=nu=np=nd=staged=0;return 0;
}
int32_t moraine_mysql_byte(int32_t kind,uint64_t b){
    if(b>255)return INVALID;
    if(kind==1&&ns+1<sizeof socket_name&&b){socket_name[ns++]=(char)b;return 0;}
    if(kind==2&&nu+1<sizeof user&&b){user[nu++]=(char)b;return 0;}
    if(kind==3&&np+1<sizeof password&&b){password[np++]=(char)b;return 0;}
    if(kind==4&&nd+1<sizeof database&&b){database[nd++]=(char)b;return 0;}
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
static int32_t db_error(void){return db?(int32_t)(-1000-(int)mysql_errno(db)):INVALID;}
static int32_t stmt_error(void){return stmt?(int32_t)(-1000-(int)mysql_stmt_errno(stmt)):INVALID;}
static int valid_db(int32_t token){return db&&token==db_token;}
static int valid_stmt(int32_t token){return stmt&&token==stmt_token;}
int32_t moraine_mysql_open(void){
    if(db)return BUSY;
    if(!name(user,nu)||!name(database,nd)||!np||db_generation>=INT32_MAX-2)return INVALID;
    for(size_t i=0;i<np;i++)if((unsigned char)password[i]<32||(unsigned char)password[i]>126)return INVALID;
    if(!private_socket())return PATH;
    unsigned int protocol=MYSQL_PROTOCOL_SOCKET,timeout=2,local_infile=0;
    unsigned long packet=1024*1024;
    bool cleartext=false;
    db=mysql_init(NULL);if(!db)return LIMIT;
    if(mysql_options(db,MYSQL_OPT_PROTOCOL,&protocol)||
       mysql_options(db,MYSQL_OPT_CONNECT_TIMEOUT,&timeout)||
       mysql_options(db,MYSQL_OPT_READ_TIMEOUT,&timeout)||
       mysql_options(db,MYSQL_OPT_WRITE_TIMEOUT,&timeout)||
       mysql_options(db,MYSQL_OPT_LOCAL_INFILE,&local_infile)||
       mysql_options(db,MYSQL_ENABLE_CLEARTEXT_PLUGIN,&cleartext)||
       mysql_options(db,MYSQL_DEFAULT_AUTH,"caching_sha2_password")||
       mysql_options(db,MYSQL_OPT_MAX_ALLOWED_PACKET,&packet)||
       mysql_options(db,MYSQL_SET_CHARSET_NAME,"utf8mb4"))goto fail;
    // Explicit socket, credentials and schema. No TCP fallback or client option files.
    if(!mysql_real_connect(db,"localhost",user,password,database,0,socket_name,0))goto fail;
    if(mysql_set_character_set(db,"utf8mb4"))goto fail;
    wipe(password,sizeof password);np=0;
    db_generation+=2;db_token=db_generation-1;transaction=0;return db_token;
fail:{
    int32_t code=db_error();mysql_close(db);db=NULL;wipe(password,sizeof password);np=0;return code;
}}
int32_t moraine_mysql_close(int32_t token){
    if(!valid_db(token))return INVALID;
    if(stmt)return BUSY;
    int32_t status=0;
    if(transaction&&mysql_rollback(db))status=db_error();
    mysql_close(db);db=NULL;db_token=0;transaction=0;return status;
}
int32_t moraine_mysql_begin(int32_t token){
    if(!valid_db(token)||stmt||transaction)return INVALID;
    if(mysql_autocommit(db,0))return db_error();
    transaction=1;return 0;
}
static int32_t end_transaction(int32_t token,int commit){
    if(!valid_db(token)||stmt||!transaction)return INVALID;
    if(commit?mysql_commit(db):mysql_rollback(db))return db_error();
    if(mysql_autocommit(db,1))return db_error();
    transaction=0;return 0;
}
int32_t moraine_mysql_commit(int32_t token){return end_transaction(token,1);}
int32_t moraine_mysql_rollback(int32_t token){return end_transaction(token,0);}
static void clear_stmt(void){
    wipe(input,sizeof input);wipe(output,sizeof output);wipe(in_bind,sizeof in_bind);wipe(out_bind,sizeof out_bind);
    params=columns=executed=row=done=rows=successful_dml=0;bound=0;affected=0;stmt_token=0;
}
int32_t moraine_mysql_prepare(int32_t token){
    if(!valid_db(token))return INVALID;
    if(stmt)return BUSY;
    if(stmt_generation>=INT32_MAX-2)return LIMIT;
    int n=moraine_mysql_sql_params((char*)stage,staged);
    if(n<0)return INVALID;
    stmt=mysql_stmt_init(db);if(!stmt)return LIMIT;
    if(mysql_stmt_prepare(stmt,(char*)stage,(unsigned long)staged)||mysql_stmt_param_count(stmt)!=(unsigned long)n){
        int32_t code=stmt_error();mysql_stmt_close(stmt);stmt=NULL;return code;
    }
    clear_stmt();params=n;stmt_generation+=2;stmt_token=stmt_generation;return stmt_token;
}
static struct field_buffer *binding(int32_t token,int32_t index,enum enum_field_types type){
    if(!valid_stmt(token)||executed||index<1||index>params)return NULL;
    int i=index-1;struct field_buffer *v=&input[i];MYSQL_BIND *b=&in_bind[i];
    wipe(v,sizeof *v);memset(b,0,sizeof *b);
    b->buffer_type=type;b->length=&v->length;b->is_null=&v->null;
    bound|=1u<<i;return v;
}
int32_t moraine_mysql_bind_int(int32_t token,int32_t index,int32_t value){
    struct field_buffer *v=binding(token,index,MYSQL_TYPE_LONG);if(!v)return INVALID;
    v->small=value;v->length=sizeof value;
    in_bind[index-1].buffer=&v->small;in_bind[index-1].buffer_length=sizeof value;return 0;
}
int32_t moraine_mysql_bind_i64(int32_t token,int32_t index,int64_t value){
    struct field_buffer *v=binding(token,index,MYSQL_TYPE_LONGLONG);if(!v)return INVALID;
    v->integer.signed_value=(long long)value;v->length=sizeof v->integer.signed_value;
    in_bind[index-1].buffer=&v->integer.signed_value;
    in_bind[index-1].buffer_length=v->length;return 0;
}
int32_t moraine_mysql_bind_u64(int32_t token,int32_t index,uint64_t value){
    struct field_buffer *v=binding(token,index,MYSQL_TYPE_LONGLONG);if(!v)return INVALID;
    v->integer.unsigned_value=(unsigned long long)value;v->length=sizeof v->integer.unsigned_value;
    in_bind[index-1].buffer=&v->integer.unsigned_value;in_bind[index-1].is_unsigned=true;
    in_bind[index-1].buffer_length=v->length;return 0;
}
int32_t moraine_mysql_bind_null(int32_t token,int32_t index){
    struct field_buffer *v=binding(token,index,MYSQL_TYPE_NULL);if(!v)return INVALID;
    v->null=true;return 0;
}
int32_t moraine_mysql_bind_text(int32_t token,int32_t index){
    struct field_buffer *v=binding(token,index,MYSQL_TYPE_STRING);if(!v)return INVALID;
    memcpy(v->bytes,stage,staged);v->length=(unsigned long)staged;
    in_bind[index-1].buffer=v->bytes;in_bind[index-1].buffer_length=(unsigned long)staged;return 0;
}
static int make_columns(void){
    unsigned int n=mysql_stmt_field_count(stmt);
    if(!n)return 0;
    if(n>MAX)return LIMIT;
    MYSQL_RES *meta=mysql_stmt_result_metadata(stmt);if(!meta)return stmt_error();
    MYSQL_FIELD *fields=mysql_fetch_fields(meta);
    int rc=0;
    for(unsigned int i=0;i<n;i++){
        struct field_buffer *v=&output[i];MYSQL_BIND *b=&out_bind[i];
        b->length=&v->length;b->is_null=&v->null;b->error=&v->error;
        switch(fields[i].type){
            case MYSQL_TYPE_TINY:case MYSQL_TYPE_SHORT:case MYSQL_TYPE_LONG:case MYSQL_TYPE_INT24:case MYSQL_TYPE_LONGLONG:
                v->kind=1;v->unsign=(fields[i].flags&UNSIGNED_FLAG)!=0;
                b->buffer_type=MYSQL_TYPE_LONGLONG;b->buffer=&v->integer;b->buffer_length=sizeof v->integer;b->is_unsigned=v->unsign;break;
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
    if(mysql_stmt_bind_result(stmt,out_bind))return stmt_error();
    columns=(int)n;return 0;
}
int32_t moraine_mysql_step(int32_t token){
    if(!valid_stmt(token)||done||bound!=((1u<<params)-1))return INVALID;
    row=0;
    if(!executed){
        executed=1;
        if((params&&mysql_stmt_bind_param(stmt,in_bind))||mysql_stmt_execute(stmt)){done=1;return stmt_error();}
        if(!mysql_stmt_field_count(stmt)){affected=mysql_stmt_affected_rows(stmt);successful_dml=1;done=1;return 0;}
        int rc=make_columns();if(rc){done=1;return rc;}
    }
    int rc=mysql_stmt_fetch(stmt);
    if(rc==MYSQL_NO_DATA){done=1;return 0;}
    if(rc||rows>=128){done=1;return rc==MYSQL_DATA_TRUNCATED||!rc?LIMIT:stmt_error();}
    for(int i=0;i<columns;i++)if(output[i].error){done=1;return LIMIT;}
    row=1;rows++;return 1;
}
int32_t moraine_mysql_finalize(int32_t token){
    if(!valid_stmt(token))return INVALID;
    MYSQL_STMT *q=stmt;stmt=NULL;int rc=mysql_stmt_close(q)?INVALID:0;
    clear_stmt();return rc;
}
int64_t moraine_mysql_affected(int32_t token){
    if(!valid_stmt(token)||!successful_dml||affected>INT32_MAX)return INT64_MIN;
    return (int64_t)affected;
}
static struct field_buffer *column(int32_t token,int32_t index){
    return valid_stmt(token)&&row&&index>=0&&index<columns?&output[index]:NULL;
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
    uint64_t n=moraine_mysql_text_size(token,index);return n!=UINT64_MAX&&offset<n?output[index].bytes[offset]:UINT64_MAX;
}
