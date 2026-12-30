"""Exercise the SDK alone, including locked Chinese helpers and actual HTTP bytes."""
import http.client
import json
from pathlib import Path
import secrets
import subprocess
import tempfile
import unittest

from moraine_web import ROOT, request, server
from test_mysql import fixture


class SDKResponses(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root=Path(work.name).resolve()
        self.app=self.root/"api"

    def cli(self,*args,fail=False,output=False):
        proc=subprocess.run([ROOT/"moraine",*args],cwd=self.root,text=True,
                            capture_output=True,timeout=120)
        self.assertNotIn("Traceback",proc.stderr)
        self.assertEqual(proc.returncode!=0,fail,proc.stdout+proc.stderr)
        return proc.stdout if output else proc.stderr

    def prepare(self,fail=False):
        return self.cli("zh","prepare","--locked","--project","api","api/main.zh",fail=fail)

    def build(self):
        self.cli("project","build","--locked","--project","api")

    def test_custom_json_and_hooks(self):
        self.cli("new","api","--template","zh-web","--responses")
        source=self.app/"main.zh"
        source.write_text(source.read_text().replace('    若 请求.匹配路径("/demo")',r'''    若 请求.匹配路径("/custom")
        设 提示: 文本 = 文本()
        若 !追加文本(提示, "拒绝\"访问\n")
            返回 请求.错误(503)
        返回 请求.JSON响应(403, {
            "reason": 提示,
            "values": [真, 假, 空, {"id": -2}]
        })
    若 请求.匹配路径("/direct")
        返回 成功响应(请求, {"id": 2})
    若 请求.匹配路径("/invalid")
        返回 成功响应(请求, "1,2")
    若 请求.匹配路径("/failure")
        返回 请求.JSON响应(500, {"why": "未完成"})
    若 请求.匹配路径("/demo")'''))
        self.prepare()
        self.build()
        with server(self.app/".moraine/server") as port:
            self.assertEqual(request(port,"GET","/demo"),(200,dict(code=0,message="成功",data=dict(id=1,name="张三"))))
            self.assertEqual(request(port,"GET","/custom"),(403,dict(reason='拒绝"访问\n',values=[True,False,None,dict(id=-2)])))
            self.assertEqual(request(port,"GET","/direct")[1]["data"],dict(id=2))
            self.assertEqual(request(port,"GET","/invalid")[0],503)
            self.assertEqual(request(port,"GET","/failure"),(500,{"why":"未完成"}))
            self.assertEqual(request(port,"GET","/missing")[1]["code"],404)
            self.assertEqual(request(port,"GET","/health")[1]["data"],None)
            for path,status,header,expected in [("/denied",401,"WWW-Authenticate","Bearer"),("/users/preview",405,"Allow","POST")]:
                conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
                try:
                    conn.request("GET",path)
                    res=conn.getresponse()
                    self.assertEqual((res.status,res.getheader(header)),(status,expected))
                    body=res.read()
                    self.assertEqual(len(body),int(res.getheader("Content-Length")))
                    if status==401:self.assertEqual(json.loads(body),dict(code=10001,message="请先登录",data=None))
                    else:self.assertEqual(json.loads(body)["code"],405)
                finally:conn.close()

    def test_includes_and_lock(self):
        self.cli("new","api","--template","zh-web","--responses")
        helper=self.app/"公共/响应.zh"
        original=helper.read_text()
        def snapshot():return [(self.app/n).read_bytes() for n in ("main.mor","moraine.lock")]
        old=snapshot()
        files=self.cli("zh","diagnose","--locked","--project","api","--checked-sources","api/main.zh",output=True)
        self.assertEqual(json.loads(files),{"sources":["main.zh","公共/响应.zh"]})
        helper.write_text(original.replace("函数 统一响应(状态: 整数","函数 统一响应(状态: 字节"))
        self.prepare(fail=True)
        self.assertEqual(snapshot(),old)
        for bad in [original.replace('"code": 0','"data": 0'),original.replace('"code": 0','"code": 未定义')]:
            helper.write_text(bad)
            self.assertIn("公共/响应.zh",self.prepare(fail=True))
            self.assertEqual(snapshot(),old)
        helper.unlink()
        helper.symlink_to(self.app/"main.zh")
        self.prepare(fail=True)
        helper.unlink()
        helper.write_text(original.replace('"message":','"msg":'))
        self.cli("zh","check","--locked","--project","api","api/main.zh",fail=True)
        self.prepare()
        self.assertNotEqual(snapshot(),old)
        self.build()
        with server(self.app/".moraine/server") as port:
            self.assertEqual(request(port,"GET","/denied")[1]["msg"],"请先登录")
        source=self.app/"main.zh"
        source.write_text(source.read_text().replace("公共/响应.zh","../outside.zh"))
        self.prepare(fail=True)

    @unittest.skipUnless(fixture.installed(),"requires Oracle MySQL")
    def test_admin(self):
        self.cli("new","api","--template","zh-admin","--responses","--mysql-tls")
        self.build()
        with fixture.running() as db:
            db.query("USE moraine_fixture;\n"+(self.app/"schema.sql").read_text())
            cfg=self.root/"private.json"
            cfg.touch(mode=0o600)
            secret=secrets.token_urlsafe(32)
            cfg.write_text(json.dumps(dict(socket=str(db.sock),user="moraine_fixture",
                password="fixture-pass-92",schema="moraine_fixture",token=secret)))
            with server(self.app/".moraine/admin",cfg) as port:
                self.assertEqual(request(port,"GET","/teams"),(401,dict(code=10001,message="请先登录",data=None)))
                self.assertEqual(request(port,"GET","/ready")[1]["code"],0)
                token=request(port,"POST","/auth/login",secret,{})[1]["data"]["token"]
                self.assertEqual(request(port,"GET","/auth/me",token)[1]["data"]["role"],"admin")
                self.assertEqual(request(port,"POST","/teams",token,{})[1]["code"],400)
                team=dict(id=1,name="示例",seats=5)
                self.assertEqual(request(port,"POST","/teams",token,team),(201,dict(code=0,message="成功",data=None)))
                self.assertEqual(request(port,"GET","/teams",token)[1]["data"]["items"],[team])
