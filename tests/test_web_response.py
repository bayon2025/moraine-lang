"""Workshop profile, with real SDK package verification and loopback HTTP."""
import http.client
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from moraine_web import ROOT, request, server, shop
from test_mysql import fixture


@unittest.skipUnless(shutil.which("node"), "requires Node for the Workshop template")
class ResponseTests(unittest.TestCase):
    def prepare(self, project):
        subprocess.run(["node", ROOT/"examples/web/response/setup.cjs", ROOT/"moraine"],
                       cwd=project, check=True, timeout=60)
        self.cli(project,"zh","prepare","--project",".","--locked","main.zh")
        self.cli(project,"project","build","--locked")

    def cli(self, project, *args):
        subprocess.run([ROOT/"moraine",*args],cwd=project,check=True,timeout=90)

    def test_web(self):
        with tempfile.TemporaryDirectory() as tmp:
            project=Path(tmp).resolve()/"api"
            self.cli(tmp,"new",project,"--template","zh-web")
            source=project/"main.zh"
            source.write_text(source.read_text().replace('    若 请求.匹配路径("/health")',r'''    若 请求.匹配路径("/business")
        设 提示: 文本 = 文本()
        若 !追加文本(提示, "请先登录")
            返回 请求.错误(503)
        返回 请求.业务错误(401, 10001, 提示)
    若 请求.匹配路径("/raw")
        设 正文: 文本 = 文本()
        若 !追加文本(正文, "{\"custom\":true}")
            返回 请求.错误(503)
        返回 请求.响应(401, 正文)
    若 请求.匹配路径("/health")'''))
            self.prepare(project)
            with server(project/".moraine/server") as port:
                self.assertEqual(request(port,"GET","/health"),(200,dict(code=0,message="成功",data=None)))
                self.assertEqual(request(port,"GET","/raw"),(401,dict(custom=True)))
                self.assertEqual(request(port,"GET","/missing")[1]["code"],404)
                value=dict(姓名='中"文',年龄=20)
                self.assertEqual(request(port,"POST","/users/preview",data=value)[1]["data"],value)
                for path,status,key,expected in [("/business",401,"WWW-Authenticate","Bearer"),
                                                 ("/users/preview",405,"Allow","POST")]:
                    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
                    try:
                        conn.request("GET",path)
                        res=conn.getresponse()
                        self.assertEqual((res.status,res.getheader(key)),(status,expected))
                        body=res.read()
                        self.assertEqual(len(body),int(res.getheader("Content-Length")))
                        self.assertEqual(json.loads(body)["code"],10001 if status==401 else 405)
                    finally:
                        conn.close()

            config=project/"responses.json"
            profile=json.loads(config.read_text())
            profile["fields"]=dict(code="status",message="msg",data="result")
            profile["success"]=dict(code=200,message='已"完成"')
            profile["errors"]["404"]=dict(code=10004,message='未找到"资源"')
            config.write_text(json.dumps(profile))
            subprocess.run(["node",ROOT/"examples/web/response/profile.cjs",ROOT/"moraine"],
                           cwd=project,check=True,timeout=90)
            self.cli(project,"project","build","--locked")
            with server(project/".moraine/server") as port:
                self.assertEqual(request(port,"GET","/health"),(200,dict(status=200,msg='已"完成"',result=None)))
                self.assertEqual(request(port,"GET","/missing"),(404,dict(status=10004,msg='未找到"资源"',result=None)))

    @unittest.skipUnless(fixture.installed(),"requires MySQL")
    def test_admin(self):
        with shop("zh-admin",compile_project=False) as (binary,config,secret,_):
            self.prepare(binary.parent.parent)
            with server(binary,config) as port:
                self.assertEqual(request(port,"GET","/teams"),(401,dict(code=401,message="请先登录",data=None)))
                self.assertEqual(request(port,"GET","/ready")[1]["code"],0)
                session=request(port,"POST","/auth/login",secret,{})[1]["data"]["token"]
                self.assertEqual(request(port,"GET","/auth/me",session)[1]["data"]["role"],"admin")
                self.assertEqual(request(port,"POST","/teams",session,{})[1]["code"],400)
                team=dict(id=1,name="测试",seats=5)
                self.assertEqual(request(port,"POST","/teams",session,team),(201,dict(code=0,message="成功",data=None)))
                self.assertEqual(request(port,"GET","/teams",session)[1]["data"]["items"],[team])
