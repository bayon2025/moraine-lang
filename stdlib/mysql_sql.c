#include "mysql_sql.h"
#include <strings.h>
#include <stdint.h>

// Only simple parameterized CRUD, no arbitrary server SQL or filesystem functions.
enum { END=0, IDENT=256, NUMBER, BAD };
struct scan { const char *sql;size_t len,pos,start,n;int kind; };
static int letter(unsigned char c){return (c>='A'&&c<='Z')||(c>='a'&&c<='z')||c=='_';}
static int digit(unsigned char c){return c>='0'&&c<='9';}
static void next(struct scan *s){
    while(s->pos<s->len){char c=s->sql[s->pos];if(c!=' '&&c!='\t'&&c!='\r'&&c!='\n')break;s->pos++;}
    s->start=s->pos;s->n=0;
    if(s->pos==s->len){s->kind=END;return;}
    unsigned char c=(unsigned char)s->sql[s->pos++];
    if(letter(c)){s->kind=IDENT;while(s->pos<s->len){c=(unsigned char)s->sql[s->pos];if(!letter(c)&&!digit(c))break;s->pos++;}}
    else if(digit(c)){s->kind=NUMBER;while(s->pos<s->len&&digit((unsigned char)s->sql[s->pos]))s->pos++;}
    else if(c=='?'||c=='='||c==','||c=='('||c==')')s->kind=c;
    else s->kind=BAD;
    s->n=s->pos-s->start;
    if(s->n>64)s->kind=BAD;
}
static int kw(struct scan *s,const char *word,size_t n){
    if(s->kind!=IDENT||s->n!=n||strncasecmp(s->sql+s->start,word,n))return 0;
    next(s);return 1;
}
#define KW(s,literal) kw((s),(literal),sizeof(literal)-1)
static int take(struct scan *s,int token){if(s->kind!=token)return 0;next(s);return 1;}
static int list(struct scan *s,int token){
    int count=0;
    do{if(++count>8||!take(s,token))return -1;}while(take(s,','));
    return count;
}
static int where(struct scan *s){return KW(s,"WHERE")&&take(s,IDENT)&&take(s,'=')&&take(s,'?');}
static int limit(struct scan *s){
    if(!KW(s,"LIMIT")||s->kind!=NUMBER||s->n>3)return 0;
    if(s->sql[s->start]=='0')return 0;
    unsigned n=0;for(size_t i=0;i<s->n;i++)n=n*10+(unsigned)(s->sql[s->start+i]-'0');
    next(s);return n>=1&&n<=128;
}
int moraine_mysql_sql_params(const char *sql,size_t len){
    if(!sql||!len||len>4096)return -1;
    struct scan s={.sql=sql,.len=len};next(&s);
    int params=0;
    if(KW(&s,"SELECT")){
        if(list(&s,IDENT)<0||!KW(&s,"FROM")||!take(&s,IDENT))return -1;
        if(KW(&s,"WHERE")){if(!take(&s,IDENT)||!take(&s,'=')||!take(&s,'?'))return -1;params=1;}
        if(KW(&s,"ORDER")){
            if(!KW(&s,"BY")||!take(&s,IDENT))return -1;
            if(!KW(&s,"ASC"))KW(&s,"DESC");
        }
        if(!limit(&s))return -1;
    }else if(KW(&s,"INSERT")){
        if(!KW(&s,"INTO")||!take(&s,IDENT)||!take(&s,'('))return -1;
        int cols=list(&s,IDENT);
        if(cols<0||!take(&s,')')||!KW(&s,"VALUES")||!take(&s,'('))return -1;
        params=list(&s,'?');if(params!=cols||!take(&s,')'))return -1;
    }else if(KW(&s,"UPDATE")){
        if(!take(&s,IDENT)||!KW(&s,"SET"))return -1;
        do{if(++params>=8||!take(&s,IDENT)||!take(&s,'=')||!take(&s,'?'))return -1;}while(take(&s,','));
        if(!where(&s))return -1;
        params++;
    }else if(KW(&s,"DELETE")){
        if(!KW(&s,"FROM")||!take(&s,IDENT)||!where(&s))return -1;
        params=1;
    }else return -1;
    return s.kind==END?params:-1;
}
