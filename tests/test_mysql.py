"""Pure SQL grammar & capability tests everywhere; real isolated MySQL only with installed Oracle 8.x."""
import importlib.util,json,os,pathlib,shutil,subprocess,tempfile,unittest
from test_lsp import Client,p
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/'moraine';FIX=ROOT/'examples/mysql-records'
spec=importlib.util.spec_from_file_location('mysql_fixture',FIX/'fixture.py');fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
LABEL="你好😀é👩‍💻\0' ; DROP TABLE records;--"
class Base(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
        self.archive=self.root/'mysql.morpkg';self.cmd(CLI,'package','pack','--project',FIX/'provider','-o',self.archive)
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=60)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',r.stderr);return r
    def install(self,name,socket=None):
        app=self.root/name;shutil.copytree(FIX/name,app)
        if name=='zh-app':
            source=app/'main.zh'
            if socket is not None:source.write_text(source.read_text().replace('/private/tmp/fixture.sock',str(socket)))
            (app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,source).stdout)
        self.cmd(CLI,'package','install','--project',app,'--alias','records',self.archive)
        self.cmd(CLI,'project','lock','--project',app)
        return app
class MysqlContractTests(Base):
    def test_actual_sql_guard(self):
        valid=[
            ('SELECT a,b FROM items LIMIT 128',0),(' select a FROM t WHERE id=? ORDER BY id DESC LIMIT 1 ',1),
            ('INSERT INTO t(a,b,c) VALUES(?,?,?)',3),('UPDATE t SET x=?,y=? WHERE id=?',3),('DELETE FROM t WHERE id=?',1)]
        invalid=['SELECT * FROM t LIMIT 1','SELECT a FROM t','SELECT a FROM t LIMIT 129','SELECT a FROM t LIMIT 0',
            'SELECT a FROM mysql.t LIMIT 1','SELECT LOAD_FILE(?) FROM t LIMIT 1','SELECT a FROM t INTO OUTFILE ? LIMIT 1',
            'SELECT a FROM t WHERE id=? OR 1=1 LIMIT 1','SELECT a FROM t LIMIT 1;','SELECT a FROM t LIMIT 1 --x',
            'SELECT a FROM t LIMIT 1 /*x*/','SELECT a FROM t LIMIT ?','SELECT a FROM t LIMIT 001',
            'INSERT INTO t(a) VALUES(1)','INSERT INTO t(a,b) VALUES(?)','INSERT INTO t(a) VALUES(?) ON DUPLICATE KEY UPDATE a=?',
            'UPDATE t SET a=?','UPDATE t SET a=? WHERE x=? OR y=?','DELETE FROM t','DELETE FROM t WHERE id=1',
            'ATTACH foo','CREATE TABLE t(a int)','DROP TABLE t','CALL p()','SELECT a FROM t LIMIT 1\x00','SELECT é FROM t LIMIT 1',
            'SELECT a,b,c,d,e,f,g,h,i FROM t LIMIT 1','INSERT INTO t(a,b,c,d,e,f,g,h,i) VALUES(?,?,?,?,?,?,?,?,?)',
            'UPDATE t SET a=?,b=?,c=?,d=?,e=?,f=?,g=?,h=? WHERE i=?']
        f=self.root/'guard.c'
        # C literals supplied by Python json encoder (NUL explicitly C escape).
        def literal(s):return json.dumps(s,ensure_ascii=False).replace('\\u0000','\\000')
        rows=['#include <string.h>','#include <stdio.h>','#include "mysql_sql.h"','int main(void){']
        for i,(sql,n) in enumerate(valid):
            rows.append(f'if(moraine_mysql_sql_params({literal(sql)},sizeof({literal(sql)})-1)!={n}) return {i+1};')
        for i,sql in enumerate(invalid):
            rows.append(f'if(moraine_mysql_sql_params({literal(sql)},sizeof({literal(sql)})-1)!=-1) {{fprintf(stderr,"invalid {i} accepted\\n");return 100;}}')
        rows.append('return 0;}');f.write_text('\n'.join(rows))
        exe=self.root/'guard';self.cmd('cc','-I'+str(ROOT/'stdlib'),ROOT/'stdlib/mysql_sql.c',f,'-o',exe);self.cmd(exe)
    def test_semantic_lock_and_missing_dependency(self):
        app=self.install('app')
        self.cmd(CLI,'project','check','--locked','--project',app)
        report=json.loads(self.cmd(CLI,'project','capabilities','--project',app).stdout)
        self.assertIn('db.mysql.local',report['required']);self.assertFalse({'ffi','unsafe','db.local'}&set(report['required']))
        if not shutil.which('mysql_config'):
            self.assertIn(b'no automatic installation',self.cmd(CLI,'project','build','--locked','--project',app,code=1).stderr)
        config=json.loads((app/'moraine.json').read_text());config['capabilities'].remove('db.mysql.local');config['capabilities'].append('db.local')
        (app/'moraine.json').write_text(json.dumps(config));self.assertIn(b'db.mysql.local',self.cmd(CLI,'project','lock','--project',app,code=1).stderr)
        del config['capabilities'];(app/'moraine.json').write_text(json.dumps(config));self.assertIn(b'explicit capabilities',self.cmd(CLI,'project','check','--project',app,code=1).stderr)
        zh=self.install('zh-app')
        self.cmd(CLI,'zh','check','--locked','--project',zh,zh/'main.zh')
    def test_lsp_fmt_and_nonhosted(self):
        source='''import db "std:mysql";
export fn moraine_main(argc:i32)->i32 {
    using socket=string_utf8();using user=string_utf8();using pass=string_utf8();using schema=string_utf8();
    let conn:i32=db.open(borrow socket,borrow user,borrow pass,borrow schema);
    if conn<0 {return 1;} return db.close(conn);
}
'''
        f=self.root/'main.mor';f.write_text(source);self.cmd(CLI,'fmt',f);old=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(old,f.read_bytes())
        self.cmd(CLI,'check',f);self.cmd(CLI,'check',f,'--profile','core',code=1)
        c=Client(self.root);self.addCleanup(c.stop);c.init(self.root);c.open(f,source);self.assertEqual(c.diag(f,1),[])
        self.assertIn('open',json.dumps(c.ask('hover',f,p(source,'open',2))['result']))
        c.change(f,2,{'text':source.replace('borrow socket','socket')});self.assertTrue(any('borrow' in d['message'] for d in c.diag(f,2)))

@unittest.skipUnless(fixture.installed(),'requires already installed Oracle MySQL 8.x local server/client ABI; no installation')
class MysqlNativeTests(Base):
    @classmethod
    def setUpClass(cls):
        cls.context=fixture.running();cls.server=cls.context.__enter__()
    @classmethod
    def tearDownClass(cls):cls.context.__exit__(None,None,None)
    def test_real_persistence_and_chinese(self):
        app=self.install('app');self.cmd(CLI,'project','build','--locked','--project',app);binary=app/'.moraine/mormysql'
        socket=self.server.sock
        self.assertEqual(self.cmd(binary,socket,'add').stdout,b'stored\n')
        self.assertEqual(self.cmd(binary,socket,'get').stdout,('-17\n'+LABEL+'\n').encode())
        self.cmd(binary,socket,'add',code=4)
        self.assertEqual(self.cmd(binary,socket,'rollback').stdout,b'rolled back\n')
        self.assertEqual(self.server.query('SELECT id,value,HEX(label),optional IS NULL FROM moraine_fixture.records'),f'1\t-17\t{LABEL.encode().hex().upper()}\t1\n'.encode())
        self.server.stop();self.server.start()
        self.assertEqual(self.cmd(binary,socket,'get').stdout,('-17\n'+LABEL+'\n').encode())
        self.assertEqual(self.cmd(binary,socket,'update').stdout,b'updated\n')
        self.assertEqual(self.cmd(binary,socket,'get').stdout,'2147483647\n更新😀\n'.encode())
        self.assertEqual(self.cmd(binary,socket,'delete').stdout,b'deleted\n');self.cmd(binary,socket,'get',code=6)
        self.assertEqual(self.server.query('SELECT COUNT(*) FROM moraine_fixture.records'),b'0\n')
        zh=self.install('zh-app',socket)
        result=self.cmd(CLI,'zh','run','--locked','--project',zh,zh/'main.zh')
        self.assertEqual(result.stdout,'27\n中文😀\0\n'.encode())
        self.assertEqual(self.server.query('SELECT id,value,HEX(label),optional IS NULL FROM moraine_fixture.records'),f'3\t27\t{("中文😀"+chr(0)).encode().hex().upper()}\t1\n'.encode())
    def test_actual_signed_unsigned_64bit_bind_and_read(self):
        # Only our already isolated fixture, never the user's database.
        self.server.query("CREATE TABLE moraine_fixture.wide_values (id INT PRIMARY KEY, s BIGINT NOT NULL, u BIGINT UNSIGNED NOT NULL, optional BIGINT NULL, label VARCHAR(32))")
        source=r'''import db "std:mysql";import io "std:io";
import writer "std:jsonwrite";import json "std:json";
export fn moraine_main(argc:i32)->i32 {
    using raw=alloc_u8(256u32);let n:u32=io.read_arg(argc,1,borrow mut raw);
    using socket=string_utf8();if !str_append(socket,borrow raw,n) {return 1;}
    using user=string_utf8();using pass=string_utf8();using schema=string_utf8();
    if !str_append(user,"moraine_fixture") || !str_append(pass,"fixture-pass-92") || !str_append(schema,"moraine_fixture") {return 1;}
    let conn:i32=db.open(borrow socket,borrow user,borrow pass,borrow schema);
    if conn<0 {return 2;}
    if db.begin(conn)!=0 {return 3;}
    using q=string_utf8();if !str_append(q,"INSERT INTO wide_values(id,s,u,optional,label) VALUES(?,?,?,?,?)"){return 1;}
    let stmt:i32=db.prepare(conn,borrow q);if stmt<0 {return 4;}
    if db.bind_i32(stmt,1,1)!=0 || db.bind_i64(stmt,2,-9223372036854775808i64)!=0 || db.bind_u64(stmt,3,18446744073709551615u64)!=0 {return 5;}
    using label=string_utf8();if !str_append(label,"宽数值"){return 1;}
    if db.bind_null(stmt,4)!=0 || db.bind_text(stmt,5,borrow label)!=0 {return 6;}
    if db.step(stmt)!=0 || db.finalize(stmt)!=0 || db.commit(conn)!=0 {return 7;}
    str_clear(q);if !str_append(q,"SELECT s,u,optional,label FROM wide_values WHERE id=? LIMIT 1"){return 1;}
    let select:i32=db.prepare(conn,borrow q);if select<0 {return 8;}
    if db.bind_i32(select,1,1)!=0 || db.step(select)!=1 {return 9;}
    match db.read_i64(select,0) {
        ok(n){if n!=-9223372036854775808i64{return 10;}}err(e){return 11;}
    }
    match db.read_u64(select,1) {
        ok(n){
            if n!=18446744073709551615u64 {return 12;}
            using encoded=writer.integer_u64(n);
            match move encoded {
                ok(value){
                    match json.integer_u64(borrow value,0u32,len(value)) {
                        ok(parsed){if parsed!=n{return 13;}}err(e){return 14;}
                    }
                }
                err(e){return 15;}
            }
        }
        err(e){return 16;}
    }
    match db.read_i64(select,1){ok(n){return 17;}err(e){if e!=1u8{return 18;}}}
    match db.read_u64(select,0){ok(n){return 19;}err(e){}}
    match db.read_i64(select,2){ok(n){return 20;}err(e){}}
    match db.read_u64(select,3){ok(n){return 21;}err(e){}}
    match db.read_i32(select,1){ok(n){return 22;}err(e){}}
    if db.step(select)!=0 {return 23;}
    match db.read_u64(select,1){ok(n){return 24;}err(e){}}
    if db.finalize(select)!=0 || db.close(conn)!=0 {return 25;}
    return 0;
}'''
        f=self.root/'wide.mor';f.write_text(source);exe=self.root/'wide'
        self.cmd(CLI,'build',f,'-o',exe)
        self.cmd(exe,self.server.sock)
        self.assertEqual(self.server.query("SELECT s,u,optional IS NULL,HEX(label) FROM moraine_fixture.wide_values"),
                         ("-9223372036854775808\t18446744073709551615\t1\t"+'宽数值'.encode().hex().upper()+"\n").encode())
    def test_actual_handles_path_and_type_errors(self):
        # Each scenario uses ONLY the exact isolated server socket. No existing DB is probed.
        source='''import db "std:mysql";import io "std:io";
export fn moraine_main(argc:i32)->i32 {
    using raw=alloc_u8(256u32);let n:u32=io.read_arg(argc,1,borrow mut raw);
    using socket=string_utf8();if !str_append(socket,borrow raw,n) {return 1;}
    using user=string_utf8();using pass=string_utf8();using schema=string_utf8();
    if !str_append(user,"moraine_fixture") {return 1;}
    if !str_append(pass,"fixture-pass-92") {return 1;}
    if !str_append(schema,"moraine_fixture") {return 1;}
    let conn:i32=db.open(borrow socket,borrow user,borrow pass,borrow schema);
    if conn<0 {return 10;}
    if db.open(borrow socket,borrow user,borrow pass,borrow schema)>=0 {return 2;}
    using sql=string_utf8();if !str_append(sql,"SELECT value,label FROM limits_table WHERE id=? LIMIT 1") {return 1;}
    let stmt:i32=db.prepare(conn,borrow sql);if stmt<0 {return 3;}
    if db.prepare(conn,borrow sql)>=0 {return 4;}
    if db.close(conn)>=0 {return 5;}
    if db.step(stmt)>=0 {return 6;}
    if db.bind_i32(stmt,1,1)!=0 {return 7;}
    if db.step(stmt)!=1 {return 8;}
    match db.read_i32(stmt,0) {ok(n) {return 9;} err(e) {}}
    if db.kind(stmt,0)!=1 {return 11;}
    using empty=alloc_u8(0u32);
    match db.read_text(stmt,1,borrow mut empty) {ok(n) {return 12;} err(e) {if e!=2u8 {return 13;}}}
    if db.step(stmt)!=0 {return 14;}
    if db.step(stmt)>=0 {return 15;}
    if db.finalize(stmt)!=0 {return 16;}
    if db.finalize(stmt)>=0 {return 17;}
    str_clear(sql);if !str_append(sql,"SELECT LOAD_FILE(?) FROM records LIMIT 1") {return 1;}
    if db.prepare(conn,borrow sql)>=0 {return 18;}
    if db.begin(conn)!=0 {return 19;}
    str_clear(sql);if !str_append(sql,"INSERT INTO records(id,value,label,optional) VALUES(?,?,?,?)") {return 1;}
    let t:i32=db.prepare(conn,borrow sql);if t<0 {return 20;}
    if db.step(stmt)>=0 {return 21;}
    using label=string_utf8();if !str_append(label,"temp") {return 1;}
    if db.bind_i32(t,1,99)!=0 {return 22;}
    if db.bind_i32(t,2,-2147483648)!=0 {return 23;}
    if db.bind_text(t,3,borrow label)!=0 {return 24;}
    if db.bind_null(t,4)!=0 {return 25;}
    if db.step(t)!=0 {return 26;}
    match db.affected(t) {ok(n) {if n!=1 {return 27;}} err(e) {return 28;}}
    if db.finalize(t)!=0 {return 29;}
    if db.close(conn)!=0 {return 30;} // implicit rollback
    let next:i32=db.open(borrow socket,borrow user,borrow pass,borrow schema);
    if next<0 {return 31;}
    if db.prepare(conn,borrow sql)>=0 {return 32;}
    return db.close(next);
}
'''
        f=self.root/'test.mor';f.write_text(source);exe=self.root/'probe'
        self.cmd(CLI,'build',f,'-o',exe)
        self.cmd(exe,self.server.sock)
        self.assertEqual(self.server.query('SELECT COUNT(*) FROM moraine_fixture.records WHERE id=99'),b'0\n')
        bad=self.root/'alias.sock';bad.symlink_to(self.server.sock)
        self.cmd(exe,bad,code=10)
        self.cmd(exe,'../fixture.sock',code=10)
