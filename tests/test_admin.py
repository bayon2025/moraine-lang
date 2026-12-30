"""Exercise Chinese admin routes, checked migrations and actual loopback sessions."""
import json
import hashlib
import socket
import http.client
import os
import signal
import secrets
import time
import select
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import shutil
from unittest.mock import patch
import tempfile
import unittest

from test_mysql import fixture
from moraine_web import ROOT, request, server, shop
from moraine_orm import validate, migration


class AdminTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def cli(self,*args,code=0):
        result = subprocess.run([ROOT/"moraine",*args],cwd=self.root,text=True,capture_output=True,timeout=120)
        self.assertEqual(result.returncode,code,result.stdout+result.stderr)
        self.assertNotIn("Traceback",result.stderr)
        return result

    def test_account_revisions(self):
        config=self.root/"input.json"
        initial={"password":"hidden","accounts":[dict(id=1,role="admin",token_sha256="a"*64)]}
        config.write_text(json.dumps(initial))
        config.chmod(0o600)
        def change(op,src,*args,code=0):
            return self.cli("web","accounts",op,"--config",src,*args,code=code).stdout
        self.assertEqual(json.loads(change("list",config)),dict(accounts=[dict(id=1,role="admin")],retired_ids=[]))
        change("remove",config,"--id","1","-o","no.json",code=1)
        self.assertFalse((self.root/"no.json").exists())
        added=json.loads(change("add",config,"--role","reader","--id","2","-o","added.json"))
        path=self.root/"added.json"
        self.assertEqual(path.stat().st_mode & 0o777,0o600)
        self.assertNotIn(added["login_token"],path.read_text())
        self.assertEqual(json.loads(path.read_text())["accounts"][1]["token_sha256"],
                         hashlib.sha256(added["login_token"].encode()).hexdigest())
        change("rotate",path,"--id","2","-o",config,code=1)
        self.assertEqual(json.loads(config.read_text()),initial)
        change("add",path,"--id","2","--role","admin","-o","bad.json",code=1)
        change("remove",path,"--id","2","-o","removed.json")
        change("add","removed.json","--id","2","--role","reader","-o","bad.json",code=1)
        path.chmod(0o644)
        change("list",path,code=1)
        self.assertFalse((self.root/"bad.json").exists())

    @unittest.skipUnless(fixture.installed(),"requires Oracle MySQL 8")
    def test_account_rotation_native(self):
        with shop("zh-office") as (binary,config,_,db):
            data=json.loads(config.read_text())
            del data["token"]
            data["accounts"]=[dict(id=1,role="admin",token_sha256="a"*64)]
            config.write_text(json.dumps(data))
            def issue(op,src,dest,*opts):
                result=self.cli("web","accounts",op,"--config",src,"--id","2","-o",dest,*opts)
                return json.loads(result.stdout).get("login_token")
            v2,v3,v4=[self.root/f"v{i}.json" for i in (2,3,4)]
            first=issue("add",config,v2,"--role","reader")
            updated=issue("rotate",v2,v3)
            with server(binary,v3) as port:
                self.assertEqual(request(port,"POST","/auth/login",first,{})[0],401)
                code,session=request(port,"POST","/auth/login",updated,{})
                self.assertEqual(code,200)
                self.assertEqual(request(port,"GET","/auth/me",session["token"])[1],dict(account_id=2,role="reader"))
            issue("remove",v3,v4)
            with server(binary,v4) as port:
                self.assertEqual(request(port,"POST","/auth/login",updated,{})[0],401)
                self.assertEqual(request(port,"GET","/auth/me",session["token"])[0],401)

    def test_guard_inventory_and_failed_changes(self):
        self.cli("new","api","--template","zh-admin","--port","8766")
        source=self.root/"api/main.zh"
        text=source.read_text()
        self.assertIn("网页.监听(8766)",text)
        self.cli("web","routes","--project","api","--check")
        routes=json.loads(self.cli("web","routes","--project","api","--list").stdout)
        self.assertEqual(len(routes),8)
        route_file=self.root/"api/routes.json"
        original_routes=route_file.read_bytes()
        declared=json.loads(original_routes)
        route_file.write_text(json.dumps(declared+[["GET","/ready","团队列表"]]))
        self.assertIn("/ready 已保留",self.cli("web","routes","--project","api","--check",code=1).stderr)
        route_file.write_bytes(original_routes)
        for row in routes:
            self.assertEqual(row["guards"],["登录验证",'权限验证("团队查看")' if row["method"]=="GET" else "管理员验证"])
        for old,new,error in [
            ("整数范围(1, 500)","整数范围(2, 1)","下限"),
            ("整数范围(1, 500)","整数范围(1, 2147483648)","超出"),
            ("字节范围(1, 64)","整数范围(1, 10)","整数范围需要"),
            ("使用 登录验证\n    使用 管理员验证","使用 管理员验证","前需要"),
            ("使用 管理员验证","使用 管理员验证\n    使用 管理员验证","重复"),
            ("借用 可变 会话表","借用 可变 只读权限","可变借用")]:
            with self.subTest(new=new):
                source.write_text(text.replace(old,new,1))
                out=self.cli("web","routes","--project","api","--check",code=1)
                self.assertIn(error,out.stderr)

    def test_index_validation(self):
        path=ROOT/"examples/web/admin/models.json"
        current=json.loads(path.read_text())
        for change in ({"indexes":{"idx_bad":["name"]}},{"indexes":{"idx_bad":["id","id"]}},
                       {"indexes":{"idx_bad;":["team_id"]}},{"belongs_to":["id"]}):
            doc=json.loads(path.read_text())
            doc["models"][1].update(change)
            with self.assertRaises(ValueError):validate(doc)
        newer=json.loads(path.read_text())
        newer["version"]="0.15.0"
        newer["models"][1].pop("indexes")
        with self.assertRaisesRegex(ValueError,"dropping an index"):
            migration(current,newer,validate(newer))

    @unittest.skipUnless(fixture.installed(),"Oracle MySQL 8 required")
    def test_real_additive_index_migration(self):
        path=ROOT/"examples/web/admin/models.json"
        previous=json.loads(path.read_text())
        previous["models"][1].pop("indexes")
        previous["version"]="0.13.0"
        (self.root/"old.json").write_text(json.dumps(previous))
        self.cli("orm","generate","old.json","-o","old")
        self.cli("orm","generate",path,"--from-schema","old.json","-o","new")
        script=(self.root/"new/migration.sql").read_text()
        self.assertEqual(script.strip(),"ALTER TABLE team_members ADD INDEX idx_team_member (team_id,id);")
        with fixture.running() as db:
            db.query("USE moraine_fixture;"+(self.root/"old/schema.sql").read_text()+script)
            self.assertEqual(db.query("SELECT COLUMN_NAME FROM information_schema.statistics WHERE table_schema='moraine_fixture' AND table_name='team_members' AND index_name='idx_team_member' ORDER BY seq_in_index;"),b"team_id\nid\n")

    @unittest.skipUnless(fixture.installed(),"Oracle MySQL 8 required")
    def test_expired_session(self):
        # Build a separate SDK fixture with elapsed sessions; do not modify an
        # installed provider or bypass package checksum and lock verification.
        sdk=self.root/"sdk"
        shutil.copytree(ROOT,sdk,ignore=shutil.ignore_patterns(".git","dist","node_modules","__pycache__",".moraine",".DS_Store"))
        provider=sdk/"examples/web/provider/web.mor"
        text=provider.read_text()
        self.assertIn("return now+900000u64;",text)
        provider.write_text(text.replace("return now+900000u64;","return 1u64;"))
        with patch("moraine_web.ROOT",sdk), shop("zh-admin") as (binary,config,secret,_):
            with server(binary,config) as port:
                status,result=request(port,"POST","/auth/login",secret,{})
                self.assertEqual(status,200)
                self.assertEqual(request(port,"GET","/auth/me",result["token"]),(401,{"ok":False,"error":401}))
            data=json.loads(config.read_text())
            del data["token"]
            config.write_text(json.dumps(dict(data,accounts=[dict(id=1,role="admin",token=secret)])))
            with server(binary,config) as port:
                # Expired slots are reclaimed rather than exhausting the four-device limit.
                for _ in range(5):
                    status,result=request(port,"POST","/auth/login",secret,{})
                    self.assertEqual(status,200)
                    self.assertEqual(request(port,"GET","/auth/me",result["token"]),(401,{"ok":False,"error":401}))

    @unittest.skipUnless(fixture.installed(),"Oracle MySQL 8 required")
    def test_real_admin_api(self):
        result=self.cli("web","admin-demo")
        self.assertIn("会话、权限、关联、事务和分页检查通过",result.stdout)
        self.assertNotIn("token",result.stdout)


    @unittest.skipUnless(fixture.installed(),"Oracle MySQL 8 required")
    def test_named_accounts_devices(self):
        with shop("zh-admin") as (binary,config,secret,db):
            credentials=[dict(id=id,role=role,token=secrets.token_urlsafe(32))
                         for id,role in [(1,"admin"),(2,"admin"),(255,"reader"),(4,"reader")]]
            base=json.loads(config.read_text())
            del base["token"]
            def invalid(rows, **extra):
                config.write_text(json.dumps(dict(base,accounts=rows,**extra)))
                result=subprocess.run([binary,config],capture_output=True,timeout=5)
                self.assertEqual((result.returncode,result.stdout,result.stderr),(3,b"",b""))
            first=credentials[0]
            for row in (dict(first,id=0),dict(first,id=256),dict(first,id="1"),
                        dict(first,role="owner"),dict(first,token="x"*31),
                        dict(first,token="x"*129),dict(first,token=123),
                        dict(first,token="a"*31+" "),dict(first,token="a"*31+"\n"),
                        dict(first,token="a"*31+"中"),dict(first,unknown=1)):
                invalid([row])
            invalid([])
            invalid(None)
            invalid([first,dict(credentials[1],id=first["id"])])
            invalid([first,dict(credentials[1],token=first["token"])])
            invalid([dict(first,id=i,token=secrets.token_urlsafe(32)) for i in range(1,18)])
            invalid(credentials,token=secret)
            invalid(credentials,reader_token=secret)
            config.write_text(json.dumps(dict(base,accounts=credentials)))
            with server(binary,config) as port:
                def check(method,path,status,key=None,data=None):
                    actual,body=request(port,method,path,key,data)
                    self.assertEqual(actual,status,path)
                    if status>=400:self.assertEqual(body,{"ok":False,"error":status})
                    return body
                def login(row):
                    data=check("POST","/auth/login",200,row["token"],{})
                    self.assertRegex(data["token"],r"^[0-9a-f]{64}$")
                    self.assertEqual(data["expires_in"],900)
                    return data["token"]
                a1,a2,a3,a4=(login(first) for _ in range(4))
                b=login(credentials[1])
                r1,r2=login(credentials[2]),login(credentials[2])
                s=login(credentials[3])
                self.assertEqual(len({a1,a2,a3,a4,b,r1,r2,s}),8)
                check("POST","/auth/login",409,first["token"],{})
                check("GET","/auth/me",401,first["token"])
                check("POST","/auth/login",401,a1,{})
                check("POST","/auth/logout-all",401,first["token"],{})
                check("POST","/auth/login",401,secret,{})
                for token,id,role in [(a1,1,"admin"),(a2,1,"admin"),(b,2,"admin"),(r1,255,"reader"),(s,4,"reader")]:
                    self.assertEqual(check("GET","/auth/me",200,token),{"role":role,"account_id":id})
                team={"id":1,"name":"测试组","seats":3}
                check("POST","/teams",201,a2,team)
                check("POST","/teams",403,r1,dict(team,id=2))
                self.assertEqual(check("GET","/teams",200,r2)["items"],[team])
                check("GET","/auth/logout",405,a1)
                check("POST","/auth/logout",200,a1,{})
                check("GET","/teams",401,a1)
                check("GET","/teams",200,a2)
                a5=login(first)
                check("POST","/auth/logout-all",200,a3,{})
                for token in (a1,a2,a3,a4,a5):check("GET","/teams",401,token)
                check("GET","/teams",200,b)
                check("POST","/auth/logout-all",200,r1,{})
                check("GET","/teams",401,r2)
                check("GET","/teams",200,s)
                check("GET","/teams",200,b)
                fresh=login(first)
            with server(binary,config) as port:
                self.assertEqual(request(port,"GET","/teams",fresh)[0],401)
                self.assertEqual(request(port,"GET","/teams",b)[0],401)


    @unittest.skipUnless(fixture.installed(),"Oracle MySQL 8 required")
    def test_bounded_parallel_business(self):
        with shop("zh-admin") as (binary,config,secret,db):
            base=json.loads(config.read_text())
            del base["token"]
            reader=secrets.token_urlsafe(32)
            config.write_text(json.dumps(dict(base,accounts=[
                dict(id=1,role="admin",token=secret),dict(id=2,role="reader",token=reader)])))
            with server(binary,config) as port:
                a=request(port,"POST","/auth/login",secret,{})[1]["token"]
                r=request(port,"POST","/auth/login",reader,{})[1]["token"]
                # No parent DB connection before or after a request.
                count="SELECT COUNT(*) FROM information_schema.processlist WHERE USER='moraine_fixture';"
                self.assertEqual(db.query(count),b"0\n")
                team=dict(id=1,name="并发",seats=2)
                self.assertEqual(request(port,"POST","/teams",a,team)[0],201)
                # Own, isolated MySQL client holds a write lock; both HTTP queries
                # must reach actual MySQL before it is released.
                argv=[str(db.mysql),"--no-defaults","--protocol=SOCKET",f"--socket={db.sock}",
                      "--user=root","--skip-password","--batch","--raw","--skip-column-names","--unbuffered"]
                with subprocess.Popen(argv,cwd=db.root,env=db.env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE,text=True) as lock:
                    try:
                        lock.stdin.write("LOCK TABLES moraine_fixture.teams WRITE; SELECT 'locked';\n")
                        lock.stdin.flush()
                        self.assertTrue(select.select([lock.stdout],[],[],3)[0])
                        self.assertEqual(lock.stdout.readline().strip(),"locked")
                        with ThreadPoolExecutor(max_workers=2) as pool:
                            # One write and one read run in independent database sessions.
                            first=pool.submit(request,port,"POST","/teams",a,dict(team,id=2))
                            second=pool.submit(request,port,"GET","/teams",r)
                            try:
                                deadline=time.monotonic()+1.2
                                while time.monotonic()<deadline:
                                    blocked=db.query("SELECT COUNT(*) FROM information_schema.processlist WHERE USER='moraine_fixture' AND COMMAND!='Sleep';")
                                    if blocked==b"2\n":break
                                    time.sleep(.02)
                                self.assertEqual(blocked,b"2\n","both admitted SQL operations must overlap")
                                self.assertFalse(first.done() or second.done())
                                self.assertEqual(request(port,"GET","/health")[0],200)
                                self.assertEqual(request(port,"GET","/auth/me",r)[1]["account_id"],2)
                                self.assertEqual(request(port,"GET","/teams",a)[0],503)
                                self.assertEqual(request(port,"POST","/auth/logout-all",a,{})[0],200)
                                self.assertEqual(request(port,"GET","/teams",a)[0],401)
                            finally:
                                lock.stdin.write("UNLOCK TABLES; SELECT 'released';\n")
                                lock.stdin.flush()
                            self.assertEqual(first.result(timeout=5)[0],201)
                            self.assertEqual(second.result(timeout=5)[0],200)
                        self.assertTrue(select.select([lock.stdout],[],[],3)[0])
                        self.assertEqual(lock.stdout.readline().strip(),"released")
                    finally:
                        lock.stdin.close()
                        lock.wait(timeout=5)
                deadline=time.monotonic()+3
                while time.monotonic()<deadline and db.query(count)!=b"0\n":time.sleep(.03)
                self.assertEqual(db.query(count),b"0\n")
                self.assertEqual(request(port,"POST","/teams",r,dict(team,id=3))[0],403)
                self.assertEqual(request(port,"GET","/teams",r)[1]["total"],2)
                self.assertEqual(request(port,"GET","/teams",a)[0],401)
                fresh=request(port,"POST","/auth/login",secret,{})[1]["token"]
                # SQL conflict only rolls back its own request.
                self.assertEqual(request(port,"POST","/members",fresh,dict(id=7,team_id=1,name="甲"))[0],201)
                self.assertEqual(request(port,"POST","/members",fresh,dict(id=7,team_id=1,name="乙"))[0],409)
                self.assertEqual(db.query("SELECT seats FROM moraine_fixture.teams WHERE id=1;"),b"1\n")


    @unittest.skipUnless(fixture.installed(),"Oracle MySQL 8 required")
    def test_worker_queue_reauth_timeout_and_capacity(self):
        with shop("zh-admin") as (binary,config,secret,db):
            env=dict(os.environ,MORAINE_WORKER_QUEUE="1",MORAINE_WORKER_METRICS="1")
            with subprocess.Popen([binary,config],env=env,stdout=subprocess.PIPE,bufsize=0) as proc:
                def event(name):
                    until=time.monotonic()+3
                    while time.monotonic()<until:
                        if not select.select([proc.stdout],[],[],max(0,until-time.monotonic()))[0]:break
                        line=proc.stdout.readline()
                        if not line:break
                        if json.loads(line).get("metric")==name:return
                    self.fail("missing "+name)
                try:
                    port=int(proc.stdout.readline())
                    token=request(port,"POST","/auth/login",secret,{})[1]["token"]
                    argv=[str(db.mysql),"--no-defaults","--protocol=SOCKET",f"--socket={db.sock}",
                          "--user=root","--skip-password","--batch","--raw","--skip-column-names","--unbuffered"]
                    with subprocess.Popen(argv,cwd=db.root,env=db.env,stdin=subprocess.PIPE,
                                          stdout=subprocess.PIPE,text=True) as lock:
                        lock.stdin.write("LOCK TABLES moraine_fixture.teams WRITE; SELECT 'locked';\n")
                        lock.stdin.flush()
                        self.assertEqual(lock.stdout.readline().strip(),"locked")
                        with ThreadPoolExecutor(max_workers=7) as pool:
                            try:
                                active=[pool.submit(request,port,"GET","/teams",token) for _ in range(2)]
                                until=time.monotonic()+1.5
                                while time.monotonic()<until:
                                    if db.query("SELECT COUNT(*) FROM information_schema.processlist WHERE USER='moraine_fixture' AND COMMAND!='Sleep'")==b"2\n":break
                                else:self.fail("workers did not overlap")
                                def submit(i):
                                    return pool.submit(request,port,"POST","/teams",token,dict(id=i,name="候补",seats=1))
                                waiting=[submit(i) for i in range(1,5)]
                                for _ in waiting:event("queue_enter")
                                self.assertEqual(submit(5).result(2)[0],503)
                                event("queue_full")
                                self.assertEqual(request(port,"GET","/health")[0],200)
                                for future in waiting:self.assertEqual(future.result(2)[0],503)
                                for _ in waiting:event("queue_timeout")
                                revoked=submit(6)
                                event("queue_enter")
                                self.assertEqual(request(port,"POST","/auth/logout-all",token,{})[0],200)
                            finally:
                                lock.stdin.write("UNLOCK TABLES;\n")
                                lock.stdin.close()
                                lock.wait(timeout=5)
                            for future in active:self.assertEqual(future.result(3)[0],200)
                            self.assertEqual(revoked.result(3)[0],401)
                            self.assertEqual(db.query("SELECT COUNT(*) FROM moraine_fixture.teams"),b"0\n")
                finally:
                    proc.terminate()
                    proc.wait(timeout=8)

    @unittest.skipUnless(fixture.installed(),"Oracle MySQL 8 required")
    @patch.dict(os.environ, MORAINE_WORKER_REUSE="1", MORAINE_WORKER_QUEUE="1")
    def test_reuse_disconnect_session_and_restore(self):
        with shop("zh-admin") as (binary,config,secret,db):
            with server(binary,config) as port:
                token=request(port,"POST","/auth/login",secret,{})[1]["token"]
                team=dict(id=33,name="恢复测试",seats=5)
                self.assertEqual(request(port,"POST","/teams",token,team)[0],201)
                def connection():
                    time.sleep(.04)
                    return int(db.query("SELECT ID FROM information_schema.processlist WHERE USER='moraine_fixture'"))
                original=connection()
                self.assertEqual(request(port,"GET","/teams",token)[1]["items"],[team])
                self.assertEqual(connection(),original)
                db.query(f"KILL CONNECTION {original}")
                self.assertEqual(request(port,"POST","/teams",token,dict(team,id=34))[0],503)
                self.assertEqual(request(port,"GET","/teams",token)[1]["items"],[team])
                self.assertNotEqual(connection(),original)
                self.assertEqual(request(port,"POST","/auth/logout",token,{})[0],200)
                self.assertEqual(request(port,"GET","/teams",token)[0],401)
                token=request(port,"POST","/auth/login",secret,{})[1]["token"]
                self.assertEqual(request(port,"GET","/teams",token)[0],200)
                db.stop()
                self.assertEqual(request(port,"GET","/ready")[0],503)
                db.start()
                self.assertEqual(request(port,"GET","/teams",token)[1]["items"],[team])
            opts=["--no-defaults","--protocol=SOCKET",f"--socket={db.sock}","--user=root","--skip-password"]
            dump=subprocess.run([db.mysql.with_name("mysqldump"),*opts,"--single-transaction","--set-gtid-purged=OFF",
                "moraine_fixture","teams","team_members"],env=db.env,cwd=db.root,capture_output=True,check=True,timeout=15)
            db.query("CREATE DATABASE restore_check CHARACTER SET utf8mb4")
            subprocess.run([db.mysql,*opts,"restore_check"],input=dump.stdout,env=db.env,cwd=db.root,
                           capture_output=True,check=True,timeout=15)
            self.assertEqual(db.query("SELECT * FROM restore_check.teams"),db.query("SELECT * FROM moraine_fixture.teams"))

    @unittest.skipUnless(fixture.installed(),"Oracle MySQL 8 required")
    def test_worker_database_offline_start(self):
        with shop("zh-admin") as (binary,config,secret,db):
            db.stop()
            with server(binary,config) as port:
                self.assertEqual(request(port,"GET","/health"),(200,{"ok":True}))
                token=request(port,"POST","/auth/login",secret,{})[1]["token"]
                self.assertEqual(request(port,"POST","/teams",token,dict(id=9,name="不重试",seats=1)),
                                 (503,{"ok":False,"error":503}))
                db.start()
                self.assertEqual(request(port,"GET","/teams",token)[1]["total"],0)
                self.assertEqual(request(port,"POST","/teams",token,dict(id=9,name="恢复",seats=1))[0],201)


    @unittest.skipUnless(fixture.installed(),"Oracle MySQL 8 required")
    def test_worker_shutdown_drains(self):
        with shop("zh-admin") as (binary,config,secret,db):
            with subprocess.Popen([binary,config],stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                  start_new_session=True) as proc:
                try:
                    self.assertTrue(select.select([proc.stdout],[],[],5)[0])
                    port=int(proc.stdout.readline())
                    token=request(port,"POST","/auth/login",secret,{})[1]["token"]
                    argv=[str(db.mysql),"--no-defaults","--protocol=SOCKET",f"--socket={db.sock}",
                          "--user=root","--skip-password","--batch","--raw","--skip-column-names","--unbuffered"]
                    with subprocess.Popen(argv,cwd=db.root,env=db.env,stdin=subprocess.PIPE,
                                          stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) as lock:
                        try:
                            lock.stdin.write("LOCK TABLES moraine_fixture.teams WRITE; SELECT 'locked';\n")
                            lock.stdin.flush()
                            self.assertTrue(select.select([lock.stdout],[],[],3)[0])
                            self.assertEqual(lock.stdout.readline().strip(),"locked")
                            with ThreadPoolExecutor(max_workers=1) as pool:
                                active=pool.submit(request,port,"POST","/teams",token,dict(id=1,name="停机",seats=1))
                                try:
                                    deadline=time.monotonic()+1.2
                                    while time.monotonic()<deadline:
                                        clients=db.query("SELECT COUNT(*) FROM information_schema.processlist WHERE USER='moraine_fixture' AND COMMAND!='Sleep';")
                                        if clients==b"1\n":break
                                        time.sleep(.02)
                                    self.assertEqual(clients,b"1\n")
                                    rows=subprocess.check_output(["ps","-axo","pid=,ppid="],text=True).splitlines()
                                    children=[int(row.split()[0]) for row in rows if len(row.split())==2 and int(row.split()[1])==proc.pid]
                                    self.assertEqual(len(children),1)
                                    proc.terminate()
                                    self.assertIsNone(proc.poll())
                                finally:
                                    lock.stdin.write("UNLOCK TABLES;\n")
                                    lock.stdin.flush()
                                self.assertEqual(active.result(timeout=5)[0],201)
                        finally:
                            lock.stdin.close()
                            lock.wait(timeout=5)
                    self.assertEqual(proc.wait(timeout=7),0,proc.stderr.read())
                    for child in children:
                        with self.assertRaises(ProcessLookupError):os.kill(child,0)
                    self.assertEqual(db.query("SELECT COUNT(*) FROM moraine_fixture.teams;"),b"1\n")
                    self.assertEqual(db.query("SELECT COUNT(*) FROM information_schema.processlist WHERE USER='moraine_fixture';"),b"0\n")
                finally:
                    if proc.poll() is None:
                        os.killpg(proc.pid,signal.SIGKILL)
                        proc.wait()


    @unittest.skipUnless(fixture.installed(),"Oracle MySQL 8 required")
    def test_digest_account_migration_and_replay(self):
        raw=self.cli("web","account-token","--id","11","--role","admin")
        issue=json.loads(raw.stdout)
        login=issue["login_token"]; descriptor=issue["account"]
        self.assertRegex(login,r"^[0-9a-f]{64}$")
        self.assertEqual(descriptor,dict(id=11,role="admin",token_sha256=hashlib.sha256(login.encode("ascii")).hexdigest()))
        self.assertNotEqual(login,descriptor["token_sha256"])
        another=json.loads(self.cli("web","account-token","--id","12","--role","reader").stdout)
        self.assertNotEqual(login,another["login_token"])
        self.cli("web","account-token","--id","0","--role","admin",code=1)
        with shop("zh-admin") as (binary,config,secret,db):
            data=json.loads(config.read_text())
            del data["token"]
            legacy=dict(id=13,role="admin",token="x"*32)
            def invalid(accounts,**top):
                config.write_text(json.dumps(dict(data,accounts=accounts,**top)))
                result=subprocess.run([binary,config],capture_output=True,timeout=5)
                self.assertEqual((result.returncode,result.stdout,result.stderr),(3,b"",b""))
            for value in (descriptor["token_sha256"].upper(),"x"*64,"0"*63,"0"*65,123,None):
                invalid([dict(descriptor,token_sha256=value)])
            invalid([dict(descriptor,token=login)])
            invalid([descriptor,dict(id=22,role="reader",token=login)])
            pasted=dict(id=22,role="reader",token=descriptor["token_sha256"])
            invalid([descriptor,pasted])
            invalid([pasted,descriptor])
            invalid([descriptor,dict(id=22,role="reader",token_sha256=hashlib.sha256(descriptor["token_sha256"].encode("ascii")).hexdigest())])
            invalid([descriptor,dict(descriptor,id=22)])
            invalid([descriptor],token_sha256=descriptor["token_sha256"])
            invalid([descriptor],reader_token_sha256=descriptor["token_sha256"])
            config.write_text(json.dumps(dict(data,token=secret,token_sha256=descriptor["token_sha256"])))
            result=subprocess.run([binary,config],capture_output=True,timeout=5)
            self.assertEqual((result.returncode,result.stdout,result.stderr),(3,b"",b""))
            config.write_text(json.dumps(dict(data,accounts=[descriptor,another["account"],legacy])))
            self.assertNotIn(login,config.read_text())
            with server(binary,config) as port:
                def check(method,path,status,key=None,body=None):
                    observed,result=request(port,method,path,key,body)
                    self.assertEqual(observed,status,path)
                    if status>=400:self.assertEqual(result,{"ok":False,"error":status})
                    return result
                check("POST","/auth/login",401,descriptor["token_sha256"],{})
                check("POST","/auth/login",401,login[:-1]+"x",{})
                check("POST","/auth/login",401,secret,{})
                # Real direct-native HTTP parser must not normalize away duplicates.
                with socket.create_connection(("127.0.0.1",port),timeout=3) as sock:
                    sock.sendall((f"POST /auth/login HTTP/1.1\r\nHost: localhost\r\nAuthorization: Bearer {login}\r\nAuthorization: Bearer bogus\r\nContent-Type: application/json\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{{}}").encode())
                    response=http.client.HTTPResponse(sock);response.begin()
                    self.assertIn(response.status,(400,401));response.read()
                a1=check("POST","/auth/login",200,login,{})["token"]
                a2=check("POST","/auth/login",200,login,{})["token"]
                r=check("POST","/auth/login",200,another["login_token"],{})["token"]
                old=check("POST","/auth/login",200,legacy["token"],{})["token"]
                check("POST","/auth/login",401,a1,{})
                check("GET","/auth/me",401,login)
                check("GET","/auth/me",401,hashlib.sha256(a1.encode("ascii")).hexdigest())
                self.assertEqual(check("GET","/auth/me",200,a1),dict(role="admin",account_id=11))
                self.assertEqual(check("GET","/auth/me",200,r),dict(role="reader",account_id=12))
                team=dict(id=1,name="摘要会话",seats=1)
                check("POST","/teams",403,r,team)
                check("POST","/teams",201,a1,team)
                self.assertEqual(check("GET","/teams",200,r)["items"],[team])
                check("POST","/auth/logout",200,a1,{})
                check("GET","/auth/me",401,a1)
                check("GET","/auth/me",200,a2)
                check("POST","/auth/logout-all",200,a2,{})
                check("GET","/teams",401,a2)
                check("GET","/teams",200,old)
                check("GET","/teams",200,r)
                fresh=check("POST","/auth/login",200,login,{})["token"]
            with server(binary,config) as port:
                self.assertEqual(request(port,"GET","/teams",fresh)[0],401)
