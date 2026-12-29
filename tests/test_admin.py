"""Exercise Chinese admin routes, checked migrations and actual loopback sessions."""
import json
import secrets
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

    def test_guard_inventory_and_failed_changes(self):
        self.cli("new","api","--template","zh-admin","--port","8766")
        source=self.root/"api/main.zh"
        text=source.read_text()
        self.assertIn("网页.监听(8766)",text)
        self.cli("web","routes","--project","api","--check")
        routes=json.loads(self.cli("web","routes","--project","api","--list").stdout)
        self.assertEqual(len(routes),8)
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
