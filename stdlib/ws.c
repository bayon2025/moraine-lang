/* RFC 6455 server upgrade for local binary tools. No HTTP body or extensions. */
#include <stdint.h>
#include <string.h>
#include <strings.h>
#include <stdio.h>
#ifdef __APPLE__
#include <CommonCrypto/CommonDigest.h>
#else
#include <openssl/sha.h>
#endif

extern uint64_t moraine_net_read_byte(int32_t,uint64_t);
extern int32_t moraine_net_write_text(int32_t,const char *,uint64_t);

static int next_line(int32_t fd,uint64_t until,char *line,int *left) {
    int n=0;
    while (*left>=2 && n<1024) {
        uint64_t c=moraine_net_read_byte(fd,until);
        --*left;
        if (c=='\r') {
            --*left;
            line[n]=0;
            return moraine_net_read_byte(fd,until)=='\n' ? n : -1;
        }
        if (c<32 || c>126) return -1;
        line[n++]=(char)c;
    }
    return -1;
}
static const char alphabet[]="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
static int make_accept(const char *key,char *out) {
    if (strlen(key)!=24 || strcmp(key+22,"==") || !strchr("AQgw",key[21])) return 0;
    for (int i=0;i<22;i++) if (!strchr(alphabet,key[i])) return 0;
    char input[61];
    snprintf(input,sizeof input,"%s258EAFA5-E914-47DA-95CA-C5AB0DC85B11",key);
    unsigned char hash[21]={0};
#ifdef __APPLE__
    if (!CC_SHA1(input,60,hash)) return 0;
#else
    if (!SHA1((const unsigned char *)input,60,hash)) return 0;
#endif
    for (int i=0;i<21;i+=3) {
        unsigned bits=((unsigned)hash[i]<<16)|((unsigned)hash[i+1]<<8)|hash[i+2];
        for (int shift=18;shift>=0;shift-=6) *out++=alphabet[(bits>>shift)&63];
    }
    out[-1]='=';*out=0;
    return 1;
}
int32_t moraine_ws_upgrade(int32_t fd,int32_t port,uint64_t until) {
    char line[1025],host[32],accept[29],reply[192];
    int left=8192,seen=0;
    if (port<=0 || port>65535) return -1;
    snprintf(host,sizeof host,"127.0.0.1:%d",port);
    if (next_line(fd,until,line,&left)<0 || strcmp(line,"GET / HTTP/1.1")) return -1;
    for (;;) {
        int n=next_line(fd,until,line,&left);
        if (n<0) return -1;
        if (!n) break;
        char *value=strchr(line,':');
        if (!value || value==line) return -1;
        *value++=0;
        if (strspn(line,"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-")!=strlen(line)) return -1;
        while (*value==' ') value++;
        int bit=0;
        if (!strcasecmp(line,"Host")) {
            if (strcmp(host,value)) return -1;
            bit=1;
        } else if (!strcasecmp(line,"Upgrade")) {
            if (strcasecmp(value,"websocket")) return -1;
            bit=2;
        } else if (!strcasecmp(line,"Connection")) {
            if (strcasecmp(value,"upgrade")) return -1;
            bit=4;
        } else if (!strcasecmp(line,"Sec-WebSocket-Version")) {
            if (strcmp(value,"13")) return -1;
            bit=8;
        } else if (!strcasecmp(line,"Sec-WebSocket-Key")) {
            if (!make_accept(value,accept)) return -1;
            bit=16;
        } else if (!strcasecmp(line,"Origin") || !strcasecmp(line,"Content-Length") ||
                   !strcasecmp(line,"Transfer-Encoding")) return -1;
        if (seen&bit) return -1;
        seen|=bit;
    }
    if (seen!=31) return -1;
    snprintf(reply,sizeof reply,"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
             "Connection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n",accept);
    return moraine_net_write_text(fd,reply,until);
}
