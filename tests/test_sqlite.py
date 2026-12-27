"""Native system SQLite, parameter binding, persistent locked package and bounded handles."""
import json,pathlib,shutil,sqlite3,subprocess,sys,tempfile,unittest
from test_lsp import Client,p
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/'moraine';FIX=ROOT/'examples/sqlite-records'
LABEL="你好😀é👩‍💻' ; DROP TABLE records;--"
class SqliteTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0,cwd=None):
        r=subprocess.run(list(map(str,args)),cwd=cwd or self.root,capture_output=True,timeout=60)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',r.stderr);return r
    def install(self,name):
        app=self.root/name;shutil.copytree(FIX/name,app);app.chmod(0o700)
        archive=self.root/'recorddb.morpkg'
        self.cmd(CLI,'package','pack','--project',FIX/'provider','-o',archive)
        if name=='zh-app':(app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,app/'main.zh').stdout)
        self.cmd(CLI,'package','install','--project',app,'--alias','records',archive)
        self.cmd(CLI,'project','lock','--project',app)
        return app
    def test_persistent_native_transaction_and_capability(self):
        app=self.install('app');self.cmd(CLI,'project','build','--locked','--project',app)
        binary=app/'.moraine/morrecordsdb'
        self.assertEqual(self.cmd(binary,'add',cwd=app).stdout,b'stored\n')
        self.assertEqual(self.cmd(binary,'get',cwd=app).stdout,b'-17\n')
        self.assertEqual(self.cmd(binary,'rollback',cwd=app).stdout,b'rolled back\n')
        self.cmd(binary,'add',cwd=app,code=4) # duplicate unique key rolls back
        self.assertEqual(self.cmd(binary,'get',cwd=app).stdout,b'-17\n')
        path=app/'records.db';self.assertEqual(path.stat().st_mode&0o777,0o600)
        with sqlite3.connect(path) as conn:
            self.assertEqual(conn.execute('SELECT label,value,optional FROM records').fetchall(),[(LABEL,-17,None)])
        self.assertFalse((app/'records.db-journal').exists())
        report=json.loads(self.cmd(CLI,'project','capabilities','--project',app).stdout)
        self.assertIn('db.local',report['required']);self.assertNotIn('ffi',report['required']);self.assertNotIn('unsafe',report['required'])
        config=json.loads((app/'moraine.json').read_text());config['capabilities'].remove('db.local')
        (app/'moraine.json').write_text(json.dumps(config))
        self.assertIn(b'missing capabilities: db.local',self.cmd(CLI,'project','lock','--project',app,code=1).stderr)
        del config['capabilities'];(app/'moraine.json').write_text(json.dumps(config))
        self.assertIn(b'explicit capabilities',self.cmd(CLI,'project','check','--project',app,code=1).stderr)
    def test_chinese_locked_and_ephemeral(self):
        app=self.install('zh-app');source=app/'main.zh'
        command=[CLI,'zh','run','--project',app,'--locked',source]
        self.assertEqual(self.cmd(*command).stdout,b'27\n')
        self.assertEqual(self.cmd(*command).stdout,b'27\n')
        self.assertFalse((app/'records.db').exists())
        config=json.loads((app/'moraine.json').read_text());config['capabilities'].remove('db.local')
        (app/'moraine.json').write_text(json.dumps(config))
        self.cmd(*command,code=1)
    def test_actual_runtime_handles_and_invalid_sql_path(self):
        c=self.root/'probe.c'
        c.write_text(r'''
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <sys/stat.h>
int32_t moraine_db_stage_reset(void),moraine_db_stage_byte(uint64_t),moraine_db_open(void),moraine_db_close(int32_t),moraine_db_prepare(int32_t);
int32_t moraine_db_bind_int(int32_t,int32_t,int32_t),moraine_db_bind_null(int32_t,int32_t),moraine_db_bind_text(int32_t,int32_t),moraine_db_step(int32_t),moraine_db_finalize(int32_t),moraine_db_kind(int32_t,int32_t);
int64_t moraine_db_integer(int32_t,int32_t);
uint64_t moraine_db_text_size(int32_t,int32_t),moraine_db_text_byte(int32_t,int32_t,uint64_t);
#define C(x) do{if(!(x)){fprintf(stderr,"failed at %d\n",__LINE__);return 1;}}while(0)
void stage(const char*s,size_t n){moraine_db_stage_reset();for(size_t i=0;i<n;i++)moraine_db_stage_byte((unsigned char)s[i]);}
int open_db(const char*s){stage(s,strlen(s));return moraine_db_open();}
int prepare(int d,const char*s){stage(s,strlen(s));return moraine_db_prepare(d);}
int exec(int d,const char*s){int q=prepare(d,s);if(q<0)return q;int r=moraine_db_step(q),f=moraine_db_finalize(q);return r?r:f;}
int main(void){
 C(open_db("../escape.db")<0);C(open_db("/abs.db")<0);C(open_db("file:bad.db")<0);C(open_db("x/y.db")<0);
 C(symlink("target.db","link.db")==0);C(open_db("link.db")<0);
 FILE*f=fopen("side.db-journal","wb");C(f!=NULL);fclose(f);C(open_db("side.db")<0);
 f=fopen("target.db","wb");C(f!=NULL);fclose(f);C(chmod("target.db",0600)==0);C(link("target.db","hard.db")==0);C(open_db("hard.db")<0);
C(chmod(".",0755)==0);C(open_db("wide.db")<0);C(chmod(".",0700)==0);
 int d=open_db("safe.db");C(d>0);C(open_db("other.db")<0);
 C(exec(d,"CREATE TABLE t(v INTEGER PRIMARY KEY, label TEXT, optional TEXT)")==0);
 C(prepare(d,"ATTACH 'escape.db' AS bad")<0);C(prepare(d,"PRAGMA writable_schema=1")<0);C(prepare(d,"SELECT load_extension('test')")<0);
 C(prepare(d,"CREATE TEMP TABLE tmp(x)")<0);C(prepare(d,"CREATE TRIGGER trig AFTER INSERT ON t BEGIN SELECT 1; END")<0);
 C(prepare(d,"INSERT INTO t VALUES(99,'x',NULL); DELETE FROM t")<0);
 C(prepare(d,"SELECT ?1")<0);C(prepare(d,"SELECT :x")<0);
 int q=prepare(d,"INSERT INTO t VALUES(?,?,?)");C(q>0);C(moraine_db_step(q)<0);C(moraine_db_close(d)<0);
 C(moraine_db_bind_int(q,0,1)<0);C(moraine_db_bind_int(q,1,-2147483647-1)==0);
 char payload[]={'a',0,'\'', ';',(char)0xe4,(char)0xb8,(char)0xad};
 stage(payload,sizeof payload);C(moraine_db_bind_text(q,2)==0);C(moraine_db_bind_null(q,3)==0);
 stage("different",9);C(moraine_db_step(q)==0);C(moraine_db_step(q)<0);C(moraine_db_bind_null(q,2)<0);
 C(moraine_db_finalize(q)==0);C(moraine_db_finalize(q)<0);
 int old=q;q=prepare(d,"SELECT v,label,optional FROM t");C(q>0&&q!=old);C(moraine_db_step(old)<0);C(moraine_db_kind(q,0)<0);
 C(moraine_db_step(q)==1);C(moraine_db_kind(q,0)==1);C(moraine_db_integer(q,0)==-2147483647-1);C(moraine_db_kind(q,2)==5);
 C(moraine_db_text_size(q,1)==sizeof payload);for(unsigned i=0;i<sizeof payload;i++)C(moraine_db_text_byte(q,1,i)==(unsigned char)payload[i]);
 C(moraine_db_text_size(q,2)==UINT64_MAX);C(moraine_db_text_byte(q,1,sizeof payload)==UINT64_MAX);
 C(moraine_db_step(q)==0);C(moraine_db_kind(q,0)<0);C(moraine_db_finalize(q)==0);
 int a[8];for(int i=0;i<8;i++){a[i]=prepare(d,"SELECT 1");C(a[i]>0);}
 C(prepare(d,"SELECT 2")<0);for(int i=0;i<8;i++)C(moraine_db_finalize(a[i])==0);
 C(exec(d,"BEGIN IMMEDIATE")==0);C(exec(d,"INSERT INTO t VALUES(7,'rollback',NULL)")==0);C(moraine_db_close(d)==0);
 int d2=open_db("safe.db");C(d2>0&&d2!=d);C(prepare(d,"SELECT 1")<0);q=prepare(d2,"SELECT count(*) FROM t");C(q>0);C(moraine_db_step(q)==1);C(moraine_db_integer(q,0)==1);C(moraine_db_finalize(q)==0);C(moraine_db_close(d2)==0);
 C(access("escape.db",F_OK)<0);C(access("safe.db-journal",F_OK)<0);
 return 0;
}
''')
        binary=self.root/'bridge';link='-lsqlite3' if sys.platform=='darwin' else '-Wl,-l:libsqlite3.so.0'
        self.cmd('cc',ROOT/'stdlib/sqlite.c',c,link,'-o',binary)
        self.cmd(binary)
        with sqlite3.connect(self.root/'safe.db') as conn:self.assertEqual(conn.execute('SELECT v,label,optional FROM t').fetchall(),[(-2147483648,"a\0';中",None)])
    def test_exact_signed_64bit_parameters_and_json(self):
        source=r'''import db "std:sqlite";
import json "std:json";
import writer "std:jsonwrite";
import text "std:text";
fn sql(conn:i32,source:borrow [u8])->i32 {
    let stmt:i32=db.prepare(conn,borrow source);
    if stmt<0 {return -1;}
    let status:i32=db.step(stmt);
    let done:i32=db.finalize(stmt);
    if status!=0 || done!=0 {return -2;}
    return 0;
}
export fn moraine_main(argc:i32)->i32 {
    using name=string_utf8();if !str_append(name,"wide.db"){return 1;}
    let conn:i32=db.open(borrow name);if conn<0 {return 2;}
    using q=string_utf8();
    if !str_append(q,"CREATE TABLE wide(id INTEGER PRIMARY KEY, value INTEGER, optional INTEGER, label TEXT)") {return 1;}
    if sql(conn,borrow q)!=0 {return 3;}
    str_clear(q);if !str_append(q,"INSERT INTO wide VALUES(?,?,?,?)") {return 1;}
    let insert:i32=db.prepare(conn,borrow q);if insert<0 {return 4;}
    if db.bind_i64(insert,1,9223372036854775807i64)!=0 {return 5;}
    if db.bind_i64(insert,2,-9223372036854775808i64)!=0 {return 6;}
    if db.bind_null(insert,3)!=0 {return 7;}
    using label=string_utf8();if !str_append(label,"长整型"){return 1;}
    if db.bind_text(insert,4,borrow label)!=0 || db.step(insert)!=0 || db.finalize(insert)!=0 {return 8;}
    str_clear(q);if !str_append(q,"SELECT id,value,optional,label FROM wide WHERE id=?"){return 1;}
    let stmt:i32=db.prepare(conn,borrow q);if stmt<0 {return 9;}
    if db.bind_i64(stmt,1,9223372036854775807i64)!=0 || db.step(stmt)!=1 {return 10;}
    match db.read_i64(stmt,0) {
        ok(n) {if n!=9223372036854775807i64{return 11;}}
        err(e) {return 12;}
    }
    match db.read_i64(stmt,1) {
        ok(n) {
            if n!=-9223372036854775808i64 {return 13;}
            using encoded=writer.integer_i64(n);
            match move encoded {
                ok(wire) {
                    match json.integer_i64(borrow wire,0u32,len(wire)) {
                        ok(parsed) {if parsed!=n {return 14;}}err(e){return 15;}
                    }
                }
                err(e){return 16;}
            }
        }
        err(e){return 17;}
    }
    match db.read_i64(stmt,2) {ok(n){return 18;}err(e){if e!=1u8{return 19;}}}
    match db.read_i64(stmt,3) {ok(n){return 20;}err(e){}}
    match db.read_i32(stmt,1) {ok(n){return 21;}err(e){}}
    if db.step(stmt)!=0 {return 22;}
    match db.read_i64(stmt,0) {ok(n){return 23;}err(e){}}
    if db.finalize(stmt)!=0 || db.close(conn)!=0 {return 24;}
    return 0;
}'''
        f=self.root/'wide.mor';f.write_text(source);exe=self.root/'wide'
        self.cmd(CLI,'build',f,'-o',exe)
        self.cmd(exe)
        with sqlite3.connect(self.root/'wide.db') as conn:
            self.assertEqual(conn.execute('SELECT id,value,optional,label FROM wide').fetchall(),
                             [(9223372036854775807,-9223372036854775808,None,'长整型')])

    def test_lsp_fmt_and_module_contract(self):
        f=self.root/'main.mor';source='''import db "std:sqlite";
export fn moraine_main(argc:i32)->i32 {
    using text=string_utf8();
    if !str_append(text,"demo.db") {return 1;}
    let conn:i32=db.open(borrow text);
    if conn<0 {return 2;}
    return db.close(conn);
}
'''
        f.write_text(source);self.cmd(CLI,'fmt',f);before=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(f.read_bytes(),before)
        self.cmd(CLI,'check',f);self.cmd(CLI,'check',f,'--profile','core',code=1)
        c=Client(self.root);self.addCleanup(c.stop);c.init(self.root);c.open(f,source);self.assertEqual(c.diag(f,1),[])
        self.assertIn('open',json.dumps(c.ask('hover',f,p(source,'open',2))['result']))
        c.change(f,2,{'text':source.replace('borrow text','text')})
        self.assertTrue(any('borrow' in d['message'] for d in c.diag(f,2)))
