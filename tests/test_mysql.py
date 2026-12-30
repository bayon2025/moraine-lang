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
            ('SELECT id FROM t WHERE id>=? AND (x<=? OR x>=?) ORDER BY id LIMIT 20 OFFSET ?',4),
            ('SELECT COUNT(id) FROM t WHERE (x=? OR x=? OR y=?) AND (z=? OR z=?) LIMIT 1',5),
            ('SELECT COUNT(id),SUM(stock),AVG(stock),MIN(stock),MAX(stock) FROM products WHERE stock>=? LIMIT 1',1),
            ('SELECT COUNT(id),AVG(stock) FROM products LIMIT 1',0),
            ('SELECT id FROM orders WHERE user_id IN (SELECT id FROM users WHERE name=?) AND amount>=? LIMIT 1',2),
            ('SELECT COUNT(id) FROM users LIMIT 1',0),
            ('SELECT COUNT(id) FROM users WHERE id>=? AND id<=? LIMIT 1',2),
            ('SELECT COUNT(id),SUM(quantity) FROM purchases WHERE user_id=? LIMIT 1',1),
            ('SELECT id FROM t WHERE x>=? AND x<=? ORDER BY x DESC,id ASC LIMIT 20 OFFSET ?',3),
            ('SELECT id FROM t WHERE x>? AND x<? LIMIT 5',2),
            ('SELECT a FROM t WHERE id=? AND value=? ORDER BY id LIMIT 20 OFFSET ?',3),
            ('SELECT a,b FROM items LIMIT 128',0),(' select a FROM t WHERE id=? ORDER BY id DESC LIMIT 1 ',1),
            ('INSERT INTO t(a,b,c) VALUES(?,?,?)',3),('UPDATE t SET x=?,y=? WHERE id=?',3),('UPDATE t SET x=x-? WHERE id=? AND x>=?',3),('UPDATE t SET status=? WHERE id=? AND status=?',3),('DELETE FROM t WHERE id=?',1),('DELETE FROM t WHERE id=? AND team_id=?',2)]
        invalid=['SELECT id FROM t WHERE (x=? OR y=? LIMIT 1',
            'SELECT id FROM t WHERE x IN (SELECT name FROM users WHERE id=?) LIMIT 1',
            'SELECT id FROM t WHERE x IN (SELECT id FROM users WHERE id=7) LIMIT 1',
            'SELECT id FROM t WHERE x IN (SELECT id FROM users WHERE id IN (SELECT id FROM t WHERE id=?)) LIMIT 1',
            'SELECT id FROM t WHERE x=? OR y=? LIMIT 1',
            'SELECT id FROM t WHERE (x=? OR y=?) AND (z=?) LIMIT 1',
            'SELECT id FROM t WHERE (x=? OR y=? OR z=? OR a=? OR b=? OR c=? OR d=? OR e=?) LIMIT 1 OFFSET ?',
            'SELECT COUNT(id),AVG(x+1) FROM t LIMIT 1',
            'SELECT COUNT(id),AVG(x),MIN(x),MAX(x),SUM(x),SUM(y) FROM t LIMIT 1',
            'SELECT COUNT(id),MAX(*) FROM t LIMIT 1','SELECT COUNT(id) FROM users','SELECT COUNT(*) FROM users LIMIT 1',
            'SELECT COUNT(name) FROM users LIMIT 1','SELECT COUNT(id),name FROM users LIMIT 1',
            'SELECT COUNT(id),SUM(x) FROM t','SELECT COUNT(id),SUM(x+1) FROM t LIMIT 1',
            'SELECT id FROM t WHERE x>0 LIMIT 5','SELECT id FROM t ORDER BY x,id ASC,y LIMIT 5',
            'SELECT a FROM t LIMIT 1 OFFSET 20','SELECT a FROM t LIMIT 1 OFFSET ?;','SELECT a FROM t WHERE id=? AND a=1 LIMIT 2','SELECT * FROM t LIMIT 1','SELECT a FROM t','SELECT a FROM t LIMIT 129','SELECT a FROM t LIMIT 0',
            'SELECT a FROM mysql.t LIMIT 1','SELECT LOAD_FILE(?) FROM t LIMIT 1','SELECT a FROM t INTO OUTFILE ? LIMIT 1',
            'SELECT a FROM t WHERE id=? OR 1=1 LIMIT 1','SELECT a FROM t LIMIT 1;','SELECT a FROM t LIMIT 1 --x',
            'SELECT a FROM t LIMIT 1 /*x*/','SELECT a FROM t LIMIT ?','SELECT a FROM t LIMIT 001',
            'INSERT INTO t(a) VALUES(1)','INSERT INTO t(a,b) VALUES(?)','INSERT INTO t(a) VALUES(?) ON DUPLICATE KEY UPDATE a=?',
            'UPDATE t SET x=y-? WHERE id=? AND x>=?', 'UPDATE t SET x=x-? WHERE id=?',
            'UPDATE t SET x=x-? WHERE id=? AND y>=?', 'UPDATE t SET x=x-1 WHERE id=? AND x>=?',
            'UPDATE t SET a=?','UPDATE t SET a=? WHERE x=? OR y=?','UPDATE t SET status=? WHERE id=? AND wrong=?','UPDATE t SET status=? WHERE id=? AND status>=?','UPDATE t SET status=? WHERE owner=? AND status=?','UPDATE t SET id=? WHERE id=? AND id=?','UPDATE t SET status=?,name=? WHERE id=? AND status=?','DELETE FROM t','DELETE FROM t WHERE id=1','DELETE FROM t WHERE id=? OR team_id=?','DELETE FROM t WHERE id=? AND team_id>?',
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
        for _ in range(2):  # Retrying the same replacement must succeed.
            self.assertEqual(self.cmd(binary,socket,'update').stdout,b'updated\n')
        self.assertEqual(self.cmd(binary,socket,'get').stdout,'2147483647\n更新😀\n'.encode())
        self.assertEqual(self.cmd(binary,socket,'delete').stdout,b'deleted\n');self.cmd(binary,socket,'get',code=6)
        self.assertEqual(self.server.query('SELECT COUNT(*) FROM moraine_fixture.records'),b'0\n')
        self.cmd(binary,socket,'update',code=4)  # Deleted row still fails.
        zh=self.install('zh-app',socket)
        result=self.cmd(CLI,'zh','run','--locked','--project',zh,zh/'main.zh')
        self.assertEqual(result.stdout,'27\n中文😀\0\n'.encode())
        self.assertEqual(self.server.query('SELECT id,value,HEX(label),optional IS NULL FROM moraine_fixture.records'),f'3\t27\t{("中文😀"+chr(0)).encode().hex().upper()}\t1\n'.encode())
    def test_zh_http_mysql(self):
        import http.client, selectors
        self.server.query("INSERT INTO moraine_fixture.records(id,value,label) VALUES(81,-17,'api')")
        app=self.root/'api'
        app.mkdir(mode=0o700)
        source=app/'main.zh'
        demo=ROOT/'examples/zh-direct-stdlib/mysql-api.zh'
        source.write_text(demo.read_text().replace('/private/tmp/fixture.sock',str(self.server.sock)))
        (app/'moraine.json').write_text(json.dumps(dict(version=1,name='zhapi',entry='main.mor',
            capabilities=['heap','stdout','stderr','net.loopback','db.mysql.local'])))
        (app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,source).stdout)
        self.cmd(CLI,'project','lock','--project',app)
        self.cmd(CLI,'project','build','--locked','--project',app)
        with subprocess.Popen([app/'.moraine/zhapi'],cwd=app,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
            try:
                with selectors.DefaultSelector() as waiter:
                    waiter.register(proc.stdout,selectors.EVENT_READ)
                    self.assertTrue(waiter.select(timeout=10))
                    port=int(proc.stdout.readline())
                for method,path,status in [('GET','81',200),('GET','82',404),('GET','bad',400),
                                           ('DELETE','81',405),('GET','81',200)]:
                    if method=="DELETE":
                        self.server.stop();self.server.start()
                    client=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
                    try:
                        client.request(method,'/records/'+path)
                        response=client.getresponse()
                        data=response.read()
                        self.assertEqual(response.status,status,data)
                        if status==200:self.assertEqual(json.loads(data),{'数值':-17})
                    finally:client.close()
                self.assertEqual(proc.wait(timeout=5),0)
            finally:
                if proc.poll() is None:proc.terminate()
                self.server.query("DELETE FROM moraine_fixture.records WHERE id=81")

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
    def test_pool_leases_and_transaction_isolation(self):
        self.server.query("INSERT INTO moraine_fixture.records(id,value,label) VALUES(90,10,'a'),(91,11,'b')")
        self.addCleanup(self.server.query,"DELETE FROM moraine_fixture.records WHERE id IN (90,91)")
        source = r'''import db "std:mysql";
fn value(stmt:i32)->i32 {
    if db.step(stmt)!=1 {return -1;}
    match db.read_i32(stmt,0) {ok(n){return n;} err(e){return -2;}}
}
export fn moraine_main(argc:i32)->i32 {
    using socket=string_utf8();using user=string_utf8();using pass=string_utf8();
    if !str_append(socket,"SOCKET") || !str_append(user,"moraine_fixture") || !str_append(pass,"fixture-pass-92"){return 1;}
    let pool:i32=db.pool_open(borrow socket,borrow user,borrow pass,borrow user,2);
    if pool<=0 || db.pool_open(borrow socket,borrow user,borrow pass,borrow user,7)!=-3 {return 2;}
    if db.pool_idle(pool)!=2 {return 31;}
    let a:i32=db.acquire(pool);let b:i32=db.acquire(pool);
    if db.pool_idle(pool)!=0 {return 32;}
    if db.pool_replace(pool,borrow socket,borrow user,borrow pass,borrow user,2)!=-3 {return 34;}
    if a<=0 || b<=0 || a==b || db.acquire(pool)!=-3 || db.pool_close(pool)!=-3 {return 3;}
    if db.close(a)!=-3 || db.release(a,b)>=0 || db.begin(a)!=0 || db.begin(b)!=0 {return 4;}
    using sql=string_utf8();if !str_append(sql,"UPDATE records SET value=? WHERE id=?"){return 5;}
    let x:i32=db.prepare(a,borrow sql);let y:i32=db.prepare(b,borrow sql);
    if x<=0 || y<=0 || db.release(pool,a)!=-3 {return 6;}
    if db.bind_i32(x,1,20)!=0 || db.bind_i32(y,1,21)!=0 || db.bind_i32(y,2,91)!=0 || db.bind_i32(x,2,90)!=0 {return 7;}
    if db.step(y)!=0 || db.step(x)!=0 || db.finalize(x)!=0 || db.finalize(y)!=0 {return 8;}
    if db.commit(b)!=0 {return 9;}
    str_clear(sql);if !str_append(sql,"SELECT value FROM records WHERE id=? LIMIT 1"){return 10;}
    let u:i32=db.prepare(a,borrow sql);let v:i32=db.prepare(b,borrow sql);
    if db.bind_i32(u,1,90)!=0 || db.bind_i32(v,1,90)!=0 {return 11;}
    if value(u)!=20 || value(v)!=10 {return 12;}
    match db.read_i32(u,0){ok(n){if n!=20 {return 13;}}err(e){return 14;}}
    if db.finalize(u)!=0 || db.finalize(v)!=0 || db.release(pool,a)!=0 {return 15;}
    if db.pool_idle(pool)!=1 {return 33;}
    let c:i32=db.acquire(pool);
    if c<=0 || c==a || db.begin(a)>=0 || db.release(pool,a)>=0 || db.step(u)>=0 {return 16;}
    let w:i32=db.prepare(c,borrow sql);
    if db.bind_i32(w,1,90)!=0 || value(w)!=10 || db.finalize(w)!=0 {return 17;}
    str_clear(sql);if !str_append(sql,"SELECT value FROM records WHERE value=? AND id=? ORDER BY id LIMIT 1 OFFSET ?"){return 20;}
    let page:i32=db.prepare(b,borrow sql);
    if db.bind_i32(page,1,21)!=0 || db.bind_i32(page,2,91)!=0 || db.bind_i32(page,3,0)!=0 {return 21;}
    if value(page)!=21 || db.finalize(page)!=0 {return 22;}
    if db.release(pool,c)!=0 || db.release(pool,b)!=0 {return 18;}
    let replacement:i32=db.pool_replace(pool,borrow socket,borrow user,borrow pass,borrow user,2);
    if replacement<=0 || db.pool_idle(replacement)!=2 || db.pool_close(replacement)!=0 {return 35;}
    if db.acquire(pool)>=0 || db.pool_close(pool)>=0 {return 19;}
    return 0;
}'''
        f=self.root/'pool.mor';f.write_text(source.replace("SOCKET",str(self.server.sock)))
        self.cmd(CLI,'build',f,'-o',self.root/'pool')
        self.cmd(self.root/'pool')
        self.assertEqual(self.server.query("SELECT value FROM moraine_fixture.records WHERE id IN (90,91) ORDER BY id"),b'10\n21\n')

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
    let other:i32=db.open(borrow socket,borrow user,borrow pass,borrow schema);
    if other<=0 || other==conn || db.close(other)!=0 {return 2;}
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


class MysqlTlsTests(Base):
    def project(self,host,port,ca):
        source=f'''导入 数据库 "std:mysql"
函数 主() 返回 整数
    设 主机: 文本 = "{host}"
    设 证书: 文本 = "{ca}"
    设 用户: 文本 = "moraine_fixture"
    设 模拟密码: 文本 = "fixture-pass-92"
    常量 连接池: 整数 = 数据库.创建加密连接池(借用 主机, {port}, 借用 证书, 借用 用户, 借用 模拟密码, 借用 用户, 1)
    若 连接池 <= 0
        返回 10
    常量 连接: 整数 = 数据库.借出连接(连接池)
    若 连接 <= 0
        返回 11
    设 命令: 文本 = "SELECT id FROM limits_table WHERE id=? LIMIT 1"
    常量 语句: 整数 = 数据库.预编译(连接, 借用 命令)
    若 语句 <= 0 或 数据库.绑定整数(语句, 1, 1) != 0 或 数据库.执行一步(语句) != 1
        返回 12
    若 数据库.释放语句(语句) != 0 或 数据库.归还连接(连接池, 连接) != 0
        返回 13
    返回 数据库.关闭连接池(连接池)
'''
        app=self.root/'tls';app.mkdir(exist_ok=True)
        zh=app/'main.zh';zh.write_text(source)
        config=dict(version=1,name='tls',entry='main.mor',capabilities=['heap','db.mysql.local','db.mysql.tls'])
        (app/'moraine.json').write_text(json.dumps(config))
        (app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,zh).stdout)
        self.cmd(CLI,'project','lock','--project',app)
        return app

    def test_tls_permission(self):
        app=self.project('localhost',3306,'/tmp/unused.pem')
        args=[CLI,'zh','run','--project',app,'--locked',app/'main.zh']
        self.assertIn(b'--mysql-tls',self.cmd(*args,code=1).stderr)
        cfg=json.loads((app/'moraine.json').read_text())
        cfg['capabilities'].remove('db.mysql.tls')
        (app/'moraine.json').write_text(json.dumps(cfg))
        self.assertIn(b'db.mysql.tls',self.cmd(CLI,'project','lock','--project',app,code=1).stderr)

    @unittest.skipUnless(fixture.installed() and shutil.which('openssl'),'requires MySQL 8 and OpenSSL')
    def test_real_verified_tls(self):
        import socket,time
        # Bootstrap with networking disabled; only enable loopback after credentials exist.
        with fixture.running() as server:
            server.query("""CREATE USER 'moraine_fixture'@'127.0.0.1' IDENTIFIED BY 'fixture-pass-92' REQUIRE SSL;
GRANT SELECT ON moraine_fixture.* TO 'moraine_fixture'@'127.0.0.1';""")
            server.stop()
            ca=self.root/'ca.pem'
            self.cmd('openssl','req','-new','-x509','-newkey','rsa:2048','-nodes','-days','1',
                     '-subj','/CN=MoraineFixtureCA','-keyout','ca.key','-out',ca)
            self.cmd('openssl','req','-new','-newkey','rsa:2048','-nodes','-subj','/CN=localhost',
                     '-keyout','server.key','-out','server.csr')
            (self.root/'ext').write_text('subjectAltName=DNS:localhost\nextendedKeyUsage=serverAuth\n')
            self.cmd('openssl','x509','-req','-in','server.csr','-CA',ca,'-CAkey','ca.key',
                     '-set_serial','2','-days','1','-extfile','ext','-out','server.pem')
            with socket.socket() as listener:
                listener.bind(('127.0.0.1',0))
                port=listener.getsockname()[1]
            opts=[x for x in server.options() if x!='--skip-networking']
            argv=[server.server,*opts,'--bind-address=127.0.0.1',f'--port={port}','--skip-name-resolve',
                  '--require-secure-transport=ON',f'--socket={server.sock}',f'--pid-file={server.pidfile}',
                  f'--ssl-ca={ca}',f'--ssl-cert={self.root}/server.pem',f'--ssl-key={self.root}/server.key',
                  '--secure-file-priv=NULL','--local-infile=OFF','--innodb-buffer-pool-size=32M',
                  f'--log-error={server.root}/tls.log']
            server.proc=subprocess.Popen(argv,cwd=server.root,env=server.env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            until=time.monotonic()+30
            while time.monotonic()<until:
                if server.proc.poll() is not None:self.fail((server.root/'tls.log').read_text()[-1800:])
                try:
                    ready=server.query('SELECT @@port,@@bind_address,@@require_secure_transport')
                except (OSError,RuntimeError):
                    time.sleep(.1)
                    continue
                self.assertEqual(ready,f'{port}\t127.0.0.1\t1\n'.encode())
                break
            else:self.fail('TLS fixture not ready')
            for host,cert,code in [('localhost',ca,0),('127.0.0.1',ca,10),('localhost',server.data/'ca.pem',10)]:
                with self.subTest(host=host,cert=cert):
                    app=self.project(host,port,cert)
                    self.cmd(CLI,'run','--project',app,'--mysql-tls',code=code)
