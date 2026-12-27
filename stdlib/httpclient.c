#define _GNU_SOURCE
#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif
#include <curl/curl.h>
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
#include <limits.h>
#include <time.h>
#include <pthread.h>
#if defined(__linux__)
#include <unistd.h>
#include <sys/syscall.h>
#endif

enum { PATH_CAP=256, BODY_CAP=8192, CA_CAP=16384, HEADER_CAP=4096, TOKEN_CAP=512 };
struct payload {
    char path[PATH_CAP+1],ca[CA_CAP+1],token[TOKEN_CAP+1];
    unsigned char body[BODY_CAP];
    size_t path_len,body_len,ca_len,token_len;
};
struct transfer {
    size_t headers,fields,length,received;
    int status,has_length,has_type,complete,error,port;
    unsigned char response[BODY_CAP];
};
struct request {
    struct payload data;
    struct transfer flow;
    CURL *easy;
    struct curl_slist *resolve,*headers,*authnode;
};
enum { SLOT_COUNT=2, CANCELLED=-8, PENDING=0, STALE=-10, CAPACITY=-11 };
struct slot { struct request request; int32_t generation,state,result; uint64_t deadline; };
static struct payload stage;
static struct transfer sync_reply;
static int32_t sync_status;
static struct slot slots[SLOT_COUNT];
static CURLM *multi;
static int initialized;
static void wipe(void *p,size_t n) {
    volatile unsigned char *buf=p;
    while(n--) *buf++=0;
}
static int main_thread(void) {
#if defined(__APPLE__)
    return pthread_main_np()!=0;
#elif defined(__linux__)
    return syscall(SYS_gettid)==getpid();
#else
    return 0;
#endif
}
int32_t moraine_client_reset(void) {
    if(!main_thread())return STALE;
    wipe(&stage,sizeof stage);wipe(&sync_reply,sizeof sync_reply);sync_status=0;
    return 0;
}
int32_t moraine_client_byte(int32_t kind,uint64_t b) {
    if(!main_thread()||b>255)return -1;
    if(kind==1 && stage.path_len<PATH_CAP && b){stage.path[stage.path_len++]=(char)b;return 0;}
    if(kind==2 && stage.body_len<BODY_CAP){stage.body[stage.body_len++]=(unsigned char)b;return 0;}
    if(kind==3 && stage.ca_len<CA_CAP && b){stage.ca[stage.ca_len++]=(char)b;return 0;}
    if(kind==4 && stage.token_len<TOKEN_CAP && b){stage.token[stage.token_len++]=(char)b;return 0;}
    return -5;
}
static int alpha_digit(unsigned char c) {
    return (c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9');
}
static int valid_token(const struct payload *p) {
    int padding=0;
    for(size_t i=0;i<p->token_len;i++){
        unsigned char c=(unsigned char)p->token[i];
        if(c=='='){if(!i)return 0;padding=1;continue;}
        if(padding||(!alpha_digit(c)&&!strchr("-._~+/",c)))return 0;
    }
    return 1;
}
static int valid_path(const struct payload *p) {
    if(!p->path_len||p->path[0]!='/'||(p->path_len>1&&p->path[1]=='/'))return 0;
    for(size_t i=0;i<p->path_len;i++){
        unsigned char c=(unsigned char)p->path[i];
        if(!alpha_digit(c)&&!strchr("/-_.~?=&",c))return 0;
        // No alternate dot segments or double slash.
        if(c=='.'&&(i==0||p->path[i-1]=='/')&&(i+1==p->path_len||p->path[i+1]=='.'||p->path[i+1]=='/'||p->path[i+1]=='?'))return 0;
        if(c=='/'&&i&&p->path[i-1]=='/')return 0;
    }
    return 1;
}
static int equal(const char *s,size_t n,const char *lit) {
    return n==strlen(lit)&&!strncasecmp(s,lit,n);
}
static size_t reject(struct transfer *t,int code){t->error=code;return 0;}
static size_t header(char *p,size_t size,size_t nmemb,void *ctx) {
    struct transfer *t=ctx;
    if(size && nmemb>SIZE_MAX/size)return reject(t,-5);
    size_t n=size*nmemb;
    if(n>HEADER_CAP-t->headers)return reject(t,-5);
    t->headers+=n;
    if(n<2||p[n-2]!='\r'||p[n-1]!='\n'||t->complete)return reject(t,-1);
    size_t end=n-2;
    if(!t->status){
        if(end<13 || (memcmp(p,"HTTP/1.1 ",9)&&memcmp(p,"HTTP/1.0 ",9)) ||
           p[9]<'2'||p[9]>'5'||p[10]<'0'||p[10]>'9'||p[11]<'0'||p[11]>'9'||p[12]!=' ')return reject(t,-1);
        t->status=(p[9]-'0')*100+(p[10]-'0')*10+p[11]-'0';
        if(t->status>=300&&t->status<400)return reject(t,-1);
        for(size_t i=13;i<end;i++)if((unsigned char)p[i]<32||(unsigned char)p[i]>126)return reject(t,-1);
        return n;
    }
    if(!end){
        if(!t->has_length||!t->has_type||!t->length)return reject(t,-1);
        t->complete=1;return n;
    }
    if(++t->fields>32)return reject(t,-5);
    size_t colon=0;
    while(colon<end&&p[colon]!=':'){
        if(!alpha_digit((unsigned char)p[colon])&&p[colon]!='-')return reject(t,-1);
        colon++;
    }
    if(!colon||colon==end)return reject(t,-1);
    for(size_t i=colon+1;i<end;i++)if(((unsigned char)p[i]<32&&p[i]!='\t')||(unsigned char)p[i]>126)return reject(t,-1);
    size_t start=colon+1,stop=end;
    while(start<stop&&(p[start]==' '||p[start]=='\t'))start++;
    while(stop>start&&(p[stop-1]==' '||p[stop-1]=='\t'))stop--;
    if(equal(p,colon,"Content-Length")){
        if(t->has_length||start==stop)return reject(t,-1);
        if(stop-start>1&&p[start]=='0')return reject(t,-1);
        size_t value=0;
        for(size_t i=start;i<stop;i++){
            if(p[i]<'0'||p[i]>'9')return reject(t,-1);
            if(value>(BODY_CAP-(size_t)(p[i]-'0'))/10)return reject(t,-5);
            value=value*10+(size_t)(p[i]-'0');
        }
        t->length=value;t->has_length=1;
    }else if(equal(p,colon,"Content-Type")){
        if(t->has_type||(!equal(p+start,stop-start,"application/json")&&!equal(p+start,stop-start,"application/json; charset=utf-8")))return reject(t,-1);
        t->has_type=1;
    }else if(equal(p,colon,"Transfer-Encoding")||equal(p,colon,"Content-Encoding"))return reject(t,-1);
    return n;
}
static size_t write_body(char *p,size_t size,size_t nmemb,void *ctx){
    struct transfer *t=ctx;
    if(size&&nmemb>SIZE_MAX/size)return reject(t,-5);
    size_t n=size*nmemb;
    if(!t->complete||n>t->length-t->received)return reject(t,-1);
    if(n>BODY_CAP-t->received)return reject(t,-5);
    memcpy(t->response+t->received,p,n);t->received+=n;return n;
}
// Actual connection cannot leave 127.0.0.1, even if underlying resolver behavior changes.
static curl_socket_t open_socket(void *ctx,curlsocktype purpose,struct curl_sockaddr *addr){
    struct transfer *t=ctx;
    if(purpose!=CURLSOCKTYPE_IPCXN||addr->family!=AF_INET||addr->socktype!=SOCK_STREAM||addr->addrlen<sizeof(struct sockaddr_in))return CURL_SOCKET_BAD;
    struct sockaddr_in target;memcpy(&target,&addr->addr,sizeof target);
    if(target.sin_family!=AF_INET||target.sin_addr.s_addr!=htonl(INADDR_LOOPBACK)||target.sin_port!=htons((uint16_t)t->port))return CURL_SOCKET_BAD;
    return socket(addr->family,addr->socktype,addr->protocol);
}
/* Identical transport configuration for synchronous and multi requests.
 * One main-thread event owner, no background user worker or escaped borrow. */
static void cleanup_request(struct request *r) {
    if(r->easy)curl_easy_cleanup(r->easy);
    if(r->resolve)curl_slist_free_all(r->resolve);
    if(r->authnode)wipe(r->authnode->data,strlen(r->authnode->data));
    if(r->headers)curl_slist_free_all(r->headers);
    r->easy=NULL;r->resolve=r->headers=r->authnode=NULL;
    wipe(&r->data,sizeof r->data);
}
static void cleanup_process(void) {
    if(multi) {
        for(unsigned i=0;i<SLOT_COUNT;i++)if(slots[i].request.easy)
            curl_multi_remove_handle(multi,slots[i].request.easy);
        curl_multi_cleanup(multi);multi=NULL;
    }
    for(unsigned i=0;i<SLOT_COUNT;i++){cleanup_request(&slots[i].request);wipe(&slots[i],sizeof slots[i]);}
    wipe(&stage,sizeof stage);wipe(&sync_reply,sizeof sync_reply);
    if(initialized)curl_global_cleanup();
    initialized=0;
}
static int ensure_curl(void) {
    if(initialized)return 1;
    if(curl_global_init(CURL_GLOBAL_DEFAULT)!=CURLE_OK)return 0;
    if(atexit(cleanup_process)){curl_global_cleanup();return 0;}
    initialized=1;return 1;
}
static int32_t configure(struct request *r,int32_t tls,int32_t post,int32_t port) {
    struct payload *p=&r->data;
    if((tls!=0&&tls!=1)||(post!=0&&post!=1)||port<1||port>65535||!valid_path(p)||
       (post?!p->body_len:p->body_len!=0)||(tls?!p->ca_len:p->ca_len!=0)||
       (p->token_len&&(!tls||!post||!valid_token(p))))return -1;
    // Never permit ambient TLS session key logging.
    if(getenv("SSLKEYLOGFILE"))return -1;
    if(!ensure_curl())return -4;
    r->easy=curl_easy_init();
    CURL *easy=r->easy;
    r->flow.port=port;
    struct transfer *t=&r->flow;
    int32_t result=-4;
    char url[PATH_CAP+64],address[64],authline[TOKEN_CAP+32]={0};
    if(!easy)goto done;
    snprintf(url,sizeof url,"%s://localhost:%d%s",tls?"https":"http",port,p->path);
    snprintf(address,sizeof address,"localhost:%d:127.0.0.1",port);
    r->resolve=curl_slist_append(NULL,address);
    r->headers=curl_slist_append(NULL,"Accept: application/json");
    if(!r->resolve||!r->headers)goto done;
    if(post){
        struct curl_slist *h=curl_slist_append(r->headers,"Content-Type: application/json");
        if(!h)goto done;
        r->headers=h;
        h=curl_slist_append(r->headers,"Expect:");
        if(!h)goto done;
        r->headers=h;
    }
    if(p->token_len){
        snprintf(authline,sizeof authline,"Authorization: Bearer %s",p->token);
        struct curl_slist *h=curl_slist_append(r->headers,authline);
        wipe(authline,sizeof authline);
        if(!h)goto done;
        r->headers=h;r->authnode=r->headers;
        while(r->authnode->next)r->authnode=r->authnode->next;
    }
#define SET(opt,value) do{if(curl_easy_setopt(easy,opt,value)!=CURLE_OK)goto done;}while(0)
    SET(CURLOPT_URL,url);SET(CURLOPT_RESOLVE,r->resolve);
    SET(CURLOPT_PROXY,"");SET(CURLOPT_NOPROXY,"*");
    SET(CURLOPT_NETRC,(long)CURL_NETRC_IGNORED);
    SET(CURLOPT_FOLLOWLOCATION,0L);SET(CURLOPT_MAXREDIRS,0L);
    SET(CURLOPT_PROTOCOLS_STR,tls?"https":"http");
    SET(CURLOPT_REDIR_PROTOCOLS_STR,tls?"https":"http");
    SET(CURLOPT_IPRESOLVE,(long)CURL_IPRESOLVE_V4);
    SET(CURLOPT_OPENSOCKETFUNCTION,open_socket);SET(CURLOPT_OPENSOCKETDATA,t);
    SET(CURLOPT_HTTP_VERSION,(long)CURL_HTTP_VERSION_1_1);
    SET(CURLOPT_NOSIGNAL,1L);SET(CURLOPT_CONNECTTIMEOUT_MS,1500L);SET(CURLOPT_TIMEOUT_MS,3000L);
    SET(CURLOPT_FORBID_REUSE,1L);SET(CURLOPT_FRESH_CONNECT,1L);
    SET(CURLOPT_HTTP_CONTENT_DECODING,0L);
    SET(CURLOPT_HTTPHEADER,r->headers);
    SET(CURLOPT_HEADERFUNCTION,header);SET(CURLOPT_HEADERDATA,t);
    SET(CURLOPT_WRITEFUNCTION,write_body);SET(CURLOPT_WRITEDATA,t);
    struct curl_blob bundle={p->ca,p->ca_len,CURL_BLOB_COPY};
    if(tls){
        result=-2;
        SET(CURLOPT_SSL_VERIFYPEER,1L);SET(CURLOPT_SSL_VERIFYHOST,2L);
        SET(CURLOPT_SSLVERSION,(long)CURL_SSLVERSION_TLSv1_2);
        SET(CURLOPT_SSL_SESSIONID_CACHE,0L);
        SET(CURLOPT_CAINFO_BLOB,&bundle);
    }
    if(post){
        SET(CURLOPT_POST,1L);SET(CURLOPT_POSTFIELDS,(char*)p->body);SET(CURLOPT_POSTFIELDSIZE,(long)p->body_len);
    }
    result=0;
#undef SET
done:
    wipe(authline,sizeof authline);wipe(p->token,sizeof p->token);p->token_len=0;
    return result;
}
static int32_t finish(struct request *r,CURLcode rc) {
    struct transfer *t=&r->flow;
    int32_t result;
    if(t->error)result=t->error;
    else if(rc==CURLE_OPERATION_TIMEDOUT)result=-3;
    else if(rc==CURLE_PEER_FAILED_VERIFICATION||rc==CURLE_SSL_CACERT_BADFILE||rc==CURLE_SSL_CONNECT_ERROR||rc==CURLE_SSL_CERTPROBLEM)result=-2;
    else if(rc==CURLE_PARTIAL_FILE||rc==CURLE_WEIRD_SERVER_REPLY)result=-1;
    else if(rc!=CURLE_OK)result=-4;
    else if(!t->complete||t->received!=t->length)result=-1;
    else result=t->status;
    if(result<0){wipe(t->response,sizeof t->response);t->received=0;}
    return result;
}
int32_t moraine_client_request(int32_t tls,int32_t post,int32_t port) {
    if(!main_thread())return STALE;
    struct request r={0};r.data=stage;wipe(&stage,sizeof stage);
    wipe(&sync_reply,sizeof sync_reply);sync_status=0;
    int32_t result=configure(&r,tls,post,port);
    if(!result)result=finish(&r,curl_easy_perform(r.easy));
    if(result>0){sync_reply=r.flow;sync_status=result;}
    cleanup_request(&r);wipe(&r,sizeof r);
    return result;
}
uint64_t moraine_client_size(void){return main_thread()&&sync_status>0?sync_reply.received:UINT64_MAX;}
uint64_t moraine_client_read(uint64_t i){return main_thread()&&sync_status>0&&i<sync_reply.received?sync_reply.response[i]:UINT64_MAX;}
/* Main-thread-only multi slots; terminal slots retain only bounded response
 * until taken/closed. Two tasks, no hidden queue, no worker threads. */
static struct slot *lookup(int32_t handle) {
    if(!main_thread()||handle<SLOT_COUNT)return NULL;
    struct slot *s=&slots[handle%SLOT_COUNT];
    return s->state&&s->generation==handle/SLOT_COUNT?s:NULL;
}
static void fail_multi(void) {
    if(multi) {
        for(unsigned i=0;i<SLOT_COUNT;i++)if(slots[i].state==1&&slots[i].request.easy)
            curl_multi_remove_handle(multi,slots[i].request.easy);
        curl_multi_cleanup(multi);multi=NULL;
    }
    for(unsigned i=0;i<SLOT_COUNT;i++)if(slots[i].state==1){
        cleanup_request(&slots[i].request);wipe(&slots[i].request.flow,sizeof slots[i].request.flow);
        slots[i].result=-4;slots[i].state=2;
    }
}
static void maybe_close_multi(void) {
    if(!multi)return;
    for(unsigned i=0;i<SLOT_COUNT;i++)if(slots[i].state==1)return;
    curl_multi_cleanup(multi);multi=NULL;
}
static int detach(struct slot *s,int32_t result) {
    if(!multi||curl_multi_remove_handle(multi,s->request.easy)!=CURLM_OK){fail_multi();return 0;}
    cleanup_request(&s->request);
    if(result<0)wipe(&s->request.flow,sizeof s->request.flow);
    s->result=result;s->state=2;
    return 1;
}
static uint64_t monotonic_ms(void) {
    struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t)!=0||t.tv_sec<0)return UINT64_MAX;
    if((uint64_t)t.tv_sec>(UINT64_MAX-4000u)/1000u)return UINT64_MAX;
    return (uint64_t)t.tv_sec*1000u+(uint64_t)t.tv_nsec/1000000u;
}
static void drive(void) {
    if(!multi)return;
    uint64_t now=monotonic_ms();
    if(now==UINT64_MAX){fail_multi();return;}
    for(unsigned i=0;i<SLOT_COUNT;i++)if(slots[i].state==1&&now>=slots[i].deadline)
        if(!detach(&slots[i],-3))return;
    maybe_close_multi();if(!multi)return;
    int running=0;
    CURLMcode code=CURLM_CALL_MULTI_PERFORM;
    for(unsigned i=0;i<4&&code==CURLM_CALL_MULTI_PERFORM;i++)code=curl_multi_perform(multi,&running);
    if(code!=CURLM_OK&&code!=CURLM_CALL_MULTI_PERFORM){fail_multi();return;}
    int left=0;CURLMsg *msg;
    while((msg=curl_multi_info_read(multi,&left))){
        if(msg->msg!=CURLMSG_DONE)continue;
        struct slot *s=NULL;
        for(unsigned i=0;i<SLOT_COUNT;i++)if(slots[i].state==1&&slots[i].request.easy==msg->easy_handle)s=&slots[i];
        if(!s){fail_multi();return;}
        int32_t result=finish(&s->request,msg->data.result);
        if(!detach(s,result))return;
    }
    maybe_close_multi();
}
int32_t moraine_client_async_start(int32_t tls,int32_t post,int32_t port) {
    if(!main_thread())return STALE;
    struct slot *s=NULL;unsigned index=0;
    for(unsigned i=0;i<SLOT_COUNT;i++)if(!slots[i].state&&slots[i].generation<(INT32_MAX-SLOT_COUNT)/SLOT_COUNT){s=&slots[i];index=i;break;}
    if(!s){wipe(&stage,sizeof stage);return CAPACITY;}
    wipe(&s->request,sizeof s->request);s->request.data=stage;wipe(&stage,sizeof stage);
    int32_t status=configure(&s->request,tls,post,port);
    if(status){cleanup_request(&s->request);wipe(&s->request,sizeof s->request);return status;}
    uint64_t now=monotonic_ms();
    if(now==UINT64_MAX){cleanup_request(&s->request);wipe(&s->request,sizeof s->request);return -4;}
    if(!multi)multi=curl_multi_init();
    if(!multi||curl_multi_add_handle(multi,s->request.easy)!=CURLM_OK){
        cleanup_request(&s->request);wipe(&s->request,sizeof s->request);maybe_close_multi();return -4;
    }
    ++s->generation;s->state=1;s->result=0;s->deadline=now+3000u;
    return s->generation*SLOT_COUNT+(int32_t)index;
}
int32_t moraine_client_async_poll(int32_t handle,int32_t wait_ms) {
    struct slot *s=lookup(handle);
    if(!s||wait_ms<0||wait_ms>250)return STALE;
    if(s->state==2)return 1;
    drive();
    if(s->state==1&&wait_ms){
        int ready=0;
        if(!multi||curl_multi_poll(multi,NULL,0,wait_ms,&ready)!=CURLM_OK)fail_multi();
        else drive();
    }
    return s->state==2?1:0;
}
int32_t moraine_client_async_cancel(int32_t handle) {
    struct slot *s=lookup(handle);if(!s)return STALE;
    if(s->state==2)return s->result==CANCELLED?0:STALE;
    int ok=detach(s,CANCELLED);maybe_close_multi();return ok?0:-4;
}
int32_t moraine_client_async_close(int32_t handle) {
    struct slot *s=lookup(handle);if(!s)return STALE;
    int status=0;
    if(s->state==1&&!detach(s,CANCELLED))status=-4;
    maybe_close_multi();wipe(&s->request,sizeof s->request);s->result=0;s->state=0;s->deadline=0;
    return status;
}
int32_t moraine_client_async_result(int32_t handle) {
    struct slot *s=lookup(handle);return !s?STALE:s->state==1?PENDING:s->result;
}
uint64_t moraine_client_async_size(int32_t handle) {
    struct slot *s=lookup(handle);return s&&s->state==2&&s->result>0?s->request.flow.received:UINT64_MAX;
}
uint64_t moraine_client_async_read(int32_t handle,uint64_t i) {
    struct slot *s=lookup(handle);return s&&s->state==2&&s->result>0&&i<s->request.flow.received?s->request.flow.response[i]:UINT64_MAX;
}
