"""Native loopback API and temporary socket-only database integration."""
from concurrent.futures import ThreadPoolExecutor
import http.client
import socket
import secrets
import time
import json
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import quote
import subprocess
import tempfile
import unittest

from test_mysql import fixture
from moraine_web import ROOT, build, request, server, shop


class WebTests(unittest.TestCase):
    def test_package_and_port(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()

            def cli(*args):
                return subprocess.check_output([ROOT / "moraine", *args], cwd=root, timeout=60)

            cli("new", "app", "--zh")
            self.assertIn(b"net.loopback", cli("add", "web", "--dry-run", "--project", "app"))
            cli("add", "web", "--project", "app")
            self.assertIn(b"web@0.14.0", cli("list", "--project", "app"))
            cli("quickstart", "export", "web", "exports")
            self.assertIn(b"u8[]", cli("package", "interface", "exports/web.morpkg"))
            cli("new", "custom", "--template", "zh-web", "--port", "8766")
            self.assertIn("网页.监听(8766)", (root / "custom/main.zh").read_text())

    def test_method_alias_and_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            app = root / "custom"
            subprocess.run([ROOT / "moraine", "new", app, "--template", "zh-web"], check=True)
            path = app / "main.zh"
            source = path.read_text().replace("网页", "服务包")
            path.write_text(source)
            cmd = [ROOT / "moraine", "zh", "lower", "--project", app, path]
            lowered = subprocess.check_output(cmd)
            self.assertIn(b"borrow zh_", lowered)
            subprocess.run([ROOT / "moraine", "zh", "prepare", "--locked", "--project", app, path], check=True)
            path.write_text(source.replace("请求.匹配路径", "请求.不存在"))
            result = subprocess.run([ROOT / "moraine", "zh", "prepare", "--locked", "--project", app, path],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("main.zh:4:", result.stderr)
            self.assertEqual((app / "main.mor").read_bytes(), lowered)

    def test_middleware_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=Path(tmp).resolve()/"shop"
            subprocess.check_output([ROOT/"moraine","new",app,"--template","zh-shop"],timeout=60)
            path=app/"main.zh"
            src=path.read_text()
            guards='使用 登录验证\n    使用 权限验证("用户查看")'
            self.assertIn(guards,src)
            before=[(app/file).read_bytes() for file in ("main.mor","moraine.lock")]
            for replacement,error in [
                ('使用 权限验证("用户查看")',"前需要"),
                ('使用 未知验证',"接口中间件"),
                ('使用 登录验证\n    使用 登录验证',"不能重复"),
                (guards+'\n    使用 权限验证("用户查看")',"不能重复"),
                ('使用 登录验证\n    使用 权限验证("")',"权限名"),
                ('使用 登录验证\n    使用 权限验证("用户 查看")',"权限名")]:
                with self.subTest(replacement=replacement):
                    path.write_text(src.replace(guards,replacement,1))
                    result=subprocess.run([ROOT/"moraine","zh","prepare","--locked","--project",app,path],
                                          capture_output=True,text=True,timeout=30)
                    self.assertEqual(result.returncode,1)
                    self.assertIn(error,result.stderr)
                    self.assertEqual(before,[(app/file).read_bytes() for file in ("main.mor","moraine.lock")])

    @unittest.skipUnless(fixture.installed(),"Oracle MySQL 8.x required")
    def test_reader_middleware(self):
        with shop() as (binary,config,admin,db):
            data=json.loads(config.read_text())
            reader=secrets.token_urlsafe(32)
            valid=json.dumps(dict(data,reader_token=reader))
            for ambiguous in (dict(data,accounts=[]),dict(data,token_sha256="0"*64),dict(data,reader_token_sha256="0"*64)):
                config.write_text(json.dumps(ambiguous))
                proc=subprocess.run([binary,config],capture_output=True,timeout=5)
                self.assertEqual((proc.returncode,proc.stdout,proc.stderr),(3,b"",b""))
            for bad in [json.dumps(dict(data,reader_token=x)) for x in ("short",admin,123,"x"*129)]+[
                    valid[:-1]+r', "reader_\u0074oken":"duplicate"}']:
                config.write_text(bad)
                proc=subprocess.run([binary,config],capture_output=True,timeout=5)
                self.assertEqual((proc.returncode,proc.stdout,proc.stderr),(3,b"",b""))
            config.write_text(valid)
            with server(binary,config) as port:
                user=dict(id=1,name="用户甲")
                self.assertEqual(request(port,"GET","/health")[0],200)
                self.assertEqual(request(port,"GET","/users")[0],401)
                self.assertEqual(request(port,"GET","/users",reader[:-1])[0],401)
                self.assertEqual(request(port,"POST","/users",admin,user)[0],201)
                self.assertEqual(request(port,"GET","/users",reader),(200,[user]))
                self.assertEqual(request(port,"GET","/users/1",reader),(200,user))
                self.assertEqual(request(port,"GET","/users/page?limit=1",reader)[1]["items"],[user])
                for method,path,body in [("POST","/users",dict(id=2,name="乙")),
                        ("PUT","/users/1",dict(name="乙")),("DELETE","/users/1",None),
                        ("GET","/orders",None),("GET","/users/with-orders/page",None),
                        ("GET","/products",None),("GET","/users/count",None)]:
                    self.assertEqual(request(port,method,path,reader,body)[0],403,path)
                self.assertEqual(request(port,"GET","/users",admin),(200,[user]))
            app=binary.parents[1]
            path=app/"main.zh"
            path.write_text(path.read_text().replace('使用 权限验证("用户查看")','使用 权限验证("用户管理")',1))
            subprocess.check_output([ROOT/"moraine","zh","prepare","--project",app,"--locked",path],timeout=60)
            subprocess.check_output([ROOT/"moraine","project","build","--project",app,"--locked"],timeout=60)
            with server(binary,config) as port:
                self.assertEqual(request(port,"GET","/users",reader)[0],403)
                self.assertEqual(request(port,"GET","/users",admin)[0],200)
                self.assertEqual(request(port,"GET","/users/1",reader)[0],200)

    def test_route_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            app = root / "shop"
            subprocess.run([ROOT / "moraine", "new", app, "--template", "zh-shop"], check=True)
            def route(*args, expected=0):
                result = subprocess.run([ROOT / "moraine", "web", "routes", *args],
                                        cwd=app, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, expected, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                return result.stdout
            route("--check")
            path = app / "main.zh"
            original = path.read_bytes()
            legacy = original.decode().replace("返回 下单(请求, 连接)", "返回 下单(借用 请求, 连接)")
            path.write_text(legacy)
            route("--check", expected=1)
            start, end = original.decode().split("# moraine web routes begin")
            block, rest = end.split("# moraine web routes end")
            path.write_text(start+"# moraine web routes begin"+block.replace("(请求, 连接", "(借用 请求, 连接")+"# moraine web routes end"+rest)
            route("--check")
            self.assertIn("设 商品 = 尝试 模型.查询商品", original.decode())
            path.write_text(original.decode().replace("设 商品 = 尝试", "设 商品: 模型.Product = 尝试"))
            route("--check")
            path.write_text(original.decode().replace("设 商品 = 尝试", "设 商品: 模型.User = 尝试"))
            route("--check", expected=1)
            path.write_bytes(original)
            table = app / "routes.json"
            rows = json.loads(table.read_text())
            for bad in ('接口 获取 "/users/:id" 用户列表', '接口 获取 "/bad/:key" 用户列表',
                        '接口 获取 "/health" 用户列表', '接口 读取 "/members" 用户列表',
                        '接口 提交 "/members" 用户列表', '接口 获取 "/members/:id" 用户列表'):
                invalid = original.decode().replace('接口 获取 "/users" 用户列表', bad)
                path.write_text(invalid)
                route("--write", expected=1)
                self.assertEqual(path.read_text(), invalid)
            added = original.decode() + '\n接口 获取 "/people" 人员列表：\n    # 分页\n    返回 分页 用户资料\n'
            path.write_text(added)
            self.assertIn('请求.匹配路径("/people")', route())
            route("--check", expected=1)
            route("--write")
            route("--check")
            self.assertIn("返回 人员列表(请求, 连接)", path.read_text())
            path.write_bytes(original)
            for extra in (rows[0], ["GET", "/users", "用户列表"], ["GET", "/health", "用户列表"], ["GET", "/test", "缺失"],
                          ["GET", "/test", "查询用户"], ["GET", "/bad/:name", "查询用户"]):
                table.write_text(json.dumps(rows+[extra]))
                route("--write", expected=1)
                self.assertEqual(path.read_bytes(), original)
            table.write_text(json.dumps(rows+[["GET", "/members/:id", "查询用户"]]))
            self.assertIn('请求.路径编号("/members/")', route())
            route("--check", expected=1)
            self.assertEqual(path.read_bytes(), original)
            route("--write")
            route("--check")
            self.assertIn('请求.路径编号("/members/")', path.read_text())
            subprocess.run([ROOT / "moraine", "zh", "prepare", "--project", app,
                            "--locked", path], check=True)

    def test_object_mapping_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=Path(tmp).resolve()/"shop"
            subprocess.run([ROOT/"moraine","new",app,"--template","zh-shop"],check=True)
            path=app/"main.zh"
            src=path.read_text()
            cmd=[ROOT/"moraine","zh","prepare","--locked","--project",app,path]
            for old,new in [('条件组()', '或者(库存 == 1)'),
                            ('条件组()', '条件组().条件组()'),
                            ('条件组()', '条件组().结束组()'),
                            ('或者(库存 >= 高位)', '条件(库存 >= 高位)'),
                            ('结束组()', '排序(编号, 升序)'),
                            ('条件(库存 <= 低位)', '或者(库存 <= 低位)'),
                            ('统计(库存)','统计(名称)'),('统计(库存)','平均值(未知)'),
                            ('统计(库存)','限制(1).求和(库存)'),('统计(库存)','统计()'),
                            ('查询().计数()', '查询().限制(1).计数()'),
                            ('查询().计数()', '查询().偏移(0).计数()'),
                            ('查询().计数()', '查询().排序(编号, 升序).计数()'),
                            ('查询().计数()', '查询().计数(编号)'),
                            ('条件(编号 >= 起点)', '条件(编号 >= 起点)'+'.条件(编号 < 100)'*7),
                            ('条件(编号 >= 起点)', '条件(编号 >= 起点).条件(姓名 == 起点)'),
                            ('条件(编号 >= 起点)', '条件(编号 >= 起点).条件(年龄 > 1)'),
                            ('条件(编号 >= 起点)','条件(年龄 >= 起点)'),
                            ('条件(编号 >= 起点)','条件(编号 != 起点)'),
                            ('排序(编号, 降序)','排序(编号, 逆序)'),
                            ('限制(条数)','限制(129)'),('限制(条数)','限制(0)'),
                            ('限制(条数)','限制(2).限制(3)'),('获取全部()','获取(1)'),
                            ('条件(编号 >= 起点)','条件(姓名 == 起点)'),
                            ('接口 修改 "/users/:id"', '接口 修改 "/users"'),
                            ('接口 删除 "/users/:id"', '接口 补丁 "/users/:id"'),
                            ('用户资料.删除(编号)', '用户资料.删除(1)'),
                            ('用户资料.更新(编号, 用户)', '用户资料.更新(连接, 用户)'),
                            ('用户资料.更新(编号, 用户)', '用户资料.更新(编号, 连接)'),
                            ('借用 订单.标题','借用 订单.金额'),
                            ('校验 正数','校验 字节范围(1, 5)'),
                            ('字节范围(1, 48)','正数'),('字节范围(1, 48)','字节范围(49, 48)'),
                            ('字节范围(1, 48)','字节范围(0, 1025)'),
                            ('解析为<用户资料>', '解析为<未知>'),
                            ('接口 提交 "/users"', '接口 修改 "/users"'),
                            ('返回 用户资料.创建(用户)', '返回 用户资料.创建(连接)'),
                            ('映射 "name"','映射 "typo"'),('映射 "name"','映射 "id"'),
                            ('编号: 整数 映射','编号: 长整数 映射'),('映射 模型.User','映射 模型.Order')]:
                self.assertIn(old,src)
                path.write_text(src.replace(old,new))
                result=subprocess.run(cmd,capture_output=True,text=True)
                self.assertNotEqual(result.returncode,0)
                self.assertIn("main.zh:",result.stderr)
                self.assertNotIn("Traceback",result.stderr)
            fields='    编号: 整数 映射 "id" 校验 正数\n    姓名: 文本 映射 "name" 校验 字节范围(1, 48)'
            self.assertIn(fields, src)
            reordered=src.replace(fields,'\n'.join(reversed(fields.splitlines())))
            for op in ("求和","平均值","最小值","最大值"):
                reordered+=f"""
函数 测试{op}(连接: 整数) 返回 结果<文本, 字节>
    设 数据 = 商品资料.查询().{op}(库存)
    返回 成功(移动 数据)
"""
            path.write_text(reordered + """
函数 按姓名查找(连接: 整数, 名字: 借用 文本) 返回 结果<文本, 字节>
    设 用户们 = 尝试 用户资料.查询(连接).条件(姓名 == 名字).排序(姓名, 升序).获取全部()
    设 正文 = JSON.序列化(用户们)
    返回 成功(移动 正文)

函数 七个条件(连接: 整数, 名字: 借用 文本) 返回 结果<文本, 字节>
    设 名单 = 用户资料.查询(连接)
        .条件(编号 > 0).条件(编号 <= 100).条件(姓名 == 名字)
        .条件(编号 >= 5).条件(编号 < 50).条件(编号 > 8).条件(编号 == 9)
        .限制(1).获取全部()
    设 正文 = JSON.序列化(名单)
    返回 成功(移动 正文)

函数 分组计数(连接: 整数) 返回 结果<长整数, 字节>
    设 总数 = 用户资料.查询().条件组().条件(编号 == 1).或者(编号 == 2).或者(编号 == 3).结束组().计数()
    返回 成功(总数)

函数 分组汇总(连接: 整数) 返回 结果<文本, 字节>
    设 数据 = 商品资料.查询()
        .条件组().条件(库存 < 3).或者(库存 > 9).结束组()
        .条件组().条件(编号 == 1).或者(编号 == 2).结束组()
        .统计(库存)
    返回 成功(移动 数据)

函数 默认查询(连接: 整数) 返回 结果<文本, 字节>
    设 名单 = 用户资料.查询().获取全部()
    设 正文 = JSON.序列化(名单)
    返回 成功(移动 正文)

函数 检查名单(连接: 整数, 偏移: 整数) 返回 结果<文本, 字节>
    设 名单 = 尝试 用户资料.分页查询(连接, 偏移)
    遍历 成员 于 名单
        若 成员.编号 <= 0
            返回 失败(1u8)
    设 正文 = JSON.序列化(名单)
    返回 成功(移动 正文)
""")
            subprocess.run(cmd,check=True)

    @unittest.skipUnless(fixture.installed(), "Oracle MySQL 8.x required")
    def test_object_pages(self):
        with shop() as (binary,config,token,db), server(binary,config) as port:
            rows=[dict(id=i,name=f'茶杯"{i}"😀\n') for i in range(1,22)]
            def count(path):
                return request(port,"GET",path,token)
            self.assertEqual(count("/users/count"),(200,{"count":0}))
            for row in reversed(rows):
                self.assertEqual(request(port,"POST","/users",token,row)[0],201)
            self.assertEqual(request(port,"GET","/users",token),(200,rows[:20]))
            self.assertEqual(request(port,"GET","/users?offset=20",token),(200,rows[20:]))
            self.assertEqual(request(port,"GET","/users/21",token),(200,rows[-1]))
            self.assertEqual(request(port,"GET","/users?offset=21",token),(200,[]))
            def search(query):
                return request(port,"GET","/users/search?"+query,token)
            self.assertEqual(count("/users/count"),(200,{"count":21}))
            self.assertEqual(count("/users/search/count?min_id=18"),(200,{"count":4}))
            self.assertEqual(count("/users/search/count?min_id=22"),(200,{"count":0}))
            self.assertEqual(count("/users/search/count?min_id=0")[0],400)
            self.assertEqual(request(port,"GET","/users/count")[0],401)
            self.assertEqual(search("min_id=18&limit=2"),(200,[rows[20],rows[19]]))
            self.assertEqual(search("min_id=18&limit=3&offset=2"),(200,[rows[18],rows[17]]))
            self.assertEqual(search("min_id=22&limit=1"),(200,[]))
            self.assertEqual(search("min_id=1&limit=20&offset=21"),(200,[]))
            for query in ("min_id=0&limit=1","min_id=1&limit=21","min_id=1&limit=0",
                          "min_id=1&limit=1&offset=-1","limit=2","min_id=1"):
                self.assertEqual(search(query)[0],400,query)
            for data in ({"id":22,"name":None},{"id":22,"name":"人"*17},{"id":22}):
                self.assertEqual(request(port,"POST","/users",token,data)[0],400)
            self.assertEqual(request(port,"GET","/users/22",token)[0],404)
            for amount,status in ((-1,400),(0,201)):
                order=dict(id=31,user_id=1,title="茶",amount=amount)
                self.assertEqual(request(port,"POST","/orders",token,order)[0],status)
            self.assertEqual(request(port,"GET","/orders?user_id=1",token),(200,[order]))
            for invalid in ({"id":-1,"name":"小雨"}, {"id":22,"name":"😀"*12+"a"},
                            {"id":22,"name":""}, {"id":"22","name":"有效"}):
                self.assertEqual(request(port,"POST","/users",token,invalid)[0],400)
            self.assertEqual(request(port,"GET","/users?offset=21",token),(200,[]))
            for uid,name in [(22,"😀"*12),(23,"a")]:
                data={"id":uid,"name":name}
                self.assertEqual(request(port,"POST","/users",token,data)[0],201)
                self.assertEqual(request(port,"GET",f"/users/{uid}",token),(200,data))

    @unittest.skipUnless(fixture.installed(), "Oracle MySQL 8.x required")
    def test_text_query(self):
        with shop() as (binary,config,token,db), server(binary,config) as port:
            name="小林'&+😀"
            rows=[dict(id=i,name=name) for i in (1,3)]
            for row in [rows[1],dict(id=2,name="不同"),rows[0]]:
                self.assertEqual(request(port,"POST","/users",token,row)[0],201)
            def search(query):
                return request(port,"GET","/users/by-name?"+query,token)
            self.assertEqual(search("name="+quote(name)),(200,rows))
            self.assertEqual(search("name="+quote(name)+"&offset=1"),(200,rows[1:]))
            self.assertEqual(search("name="+quote("小林")),(200,[]))
            for query in ("name=", "name="+quote("茶"*17), "offset=1"):
                self.assertEqual(search(query)[0],400)

    @unittest.skipUnless(fixture.installed(), "Oracle MySQL 8.x required")
    def test_path_bound_writes(self):
        with shop() as (binary,config,token,db), server(binary,config) as port:
            def call(method, uid, data=None):
                return request(port,method,f"/users/{uid}",token,data)
            for uid in (1,2):
                self.assertEqual(request(port,"POST","/users",token,dict(id=uid,name="原名"))[0],201)
            for data in ({"name":"改名","id":2}, {"name":"改名","id":"1"},
                         {"name":"改名","id":None}, b'{"id":1,"id":1,"name":"x"}',
                         {}, {"name":""}, {"name":"人"*17}, {"name":123}):
                self.assertEqual(call("PUT",1,data)[0],400,data)
            for uid in (1,2):
                self.assertEqual(call("GET",uid),(200,dict(id=uid,name="原名")))
            self.assertEqual(call("PUT",1,{"name":"人"*16})[0],200)
            self.assertEqual(call("GET",1),(200,dict(id=1,name="人"*16)))
            for _ in range(2):
                self.assertEqual(call("PUT",1,{"id":1,"name":"同号"})[0],200)
            self.assertEqual(call("GET",1),(200,dict(id=1,name="同号")))
            self.assertEqual(call("DELETE",1)[0],200)
            self.assertEqual(call("DELETE",1)[0],404)
            self.assertEqual(call("PUT",1,{"name":"已删除"})[0],404)
            self.assertEqual(call("GET",2),(200,dict(id=2,name="原名")))

    def test_json_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = build(Path(tmp).resolve(), "zh-web", "server")
            with server(binary) as port:
                path="/users/preview"
                self.assertEqual(request(port,"GET",path)[0],405)
                for invalid in ({"姓名":None,"年龄":1},{"年龄":2},{"姓名":"甲","年龄":-1},
                                {"姓名":"甲","年龄":2**31},{"姓名":"甲","年龄":True},
                                '{"姓名":"甲","年龄":1,"年龄":2}'.encode(),b'{'):
                    self.assertEqual(request(port,"POST",path,data=invalid)[0],400,invalid)
                user={"姓名":'小"明😀\n',"年龄":18}
                self.assertEqual(request(port,"POST",path,data={**user,"extra":1}),(200,user))

    def test_plain_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = build(Path(tmp).resolve(), "zh-web", "server")
            with server(binary) as port:
                self.assertEqual(request(port, "GET", "/other")[0], 404)
                self.assertEqual(request(port, "POST", "/health", data={})[0], 405)
                with ThreadPoolExecutor(4) as pool:
                    replies = list(pool.map(lambda _: request(port, "GET", "/health"), range(24)))
                self.assertEqual(replies, [(200, {"ok": True})] * 24)

    def test_partial_and_overload(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = build(Path(tmp).resolve(), "zh-web", "server")
            with server(binary) as port, ExitStack() as stack:
                def connect():
                    return stack.enter_context(socket.create_connection(("127.0.0.1", port), timeout=5))
                header = connect()
                header.sendall(b"GET /health HTTP/1.1\r\n")
                body = connect()
                body.sendall(b"POST /health HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n{")
                self.assertEqual(request(port, "GET", "/health")[0], 200)
                body.sendall(b"}")
                self.assertIn(b"405", body.recv(128))
                header.sendall(b"Host: localhost\r\n\r\n")
                self.assertIn(b"200", header.recv(128))
                waiting = [connect() for _ in range(6)]
                busy = connect()
                busy.sendall(b"GET /health HTTP/1.1\r\nHost: localhost\r\n\r\n")
                headers = busy.makefile("rb")
                with headers:
                    self.assertIn(b"503", headers.readline())
                    self.assertIn(b"Retry-After: 1\r\n", list(headers))
                self.assertIn(b"408", waiting[0].recv(128))
                self.assertEqual(request(port, "GET", "/health")[0], 200)

    def test_rate_and_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = build(Path(tmp).resolve(), "zh-web", "server")
            with subprocess.Popen([binary], stdout=subprocess.PIPE) as proc:
                try:
                    port = int(proc.stdout.readline())
                    for n in range(65):
                        status, _ = request(port, "GET", "/health", "sensitive")
                        self.assertEqual(status, 200 if n < 64 else 429)
                        self.assertEqual(json.loads(proc.stdout.readline()),
                                         {"method_code": 1 if n < 64 else 0, "status": status})
                    time.sleep(1.05)
                    self.assertEqual(request(port, "GET", "/health")[0], 200)
                finally:
                    proc.terminate()
                    proc.communicate(timeout=5)

    @unittest.skipUnless(fixture.installed(), "Oracle MySQL 8.x required")
    def test_stock_and_purchase_reports(self):
        with shop() as (binary, config, token, db), server(binary, config) as port:
            def get(path):
                return request(port, "GET", path, token)
            def post(path, **data):
                self.assertEqual(request(port, "POST", path, token, data)[0], 201)
            for uid in (1, 2):
                post("/users", id=uid, name="用户"+str(uid))
            for key, stock in [(1,0),(8,5),(4,5),(2,2),(9,12)]:
                post("/products", id=key, name="商品", stock=stock)
            stats="/products/stats?min=0&max=5"
            self.assertEqual(get(stats),(200,dict(count=4,sum=12,avg=3,min=0,max=5)))
            self.assertEqual(get("/products/stats?min=0&max=0"),(200,dict(count=1,sum=0,avg=0,min=0,max=0)))
            self.assertEqual(get("/products/stats?min=6&max=8"),(200,dict(count=0,sum=None,avg=None,min=None,max=None)))
            self.assertEqual(get("/products/stats?min=6&max=5")[0],400)
            self.assertEqual(request(port,"GET",stats)[0],401)
            path="/products/range?min=2&max=5"
            self.assertEqual([x["id"] for x in get(path)[1]], [4,8,2])
            self.assertEqual([x["id"] for x in get(path+"&offset=1")[1]], [8,2])
            self.assertEqual(get("/products/range?min=6&max=5")[0], 400)
            post("/products", id=10, name="其他", stock=3)
            self.assertEqual(get("/products/stats?min=2&max=5"),(200,dict(count=4,sum=15,avg=3.75,min=2,max=5)))
            available="/products/available?name="+quote("商品")
            for query,ids in [("&min=0&max=5",[2,4,8]), ("&min=5&max=5",[4,8]),
                              ("&min=0&max=5&offset=2",[8]), ("&min=0&max=0",[])]:
                status,rows=get(available+query)
                self.assertEqual(status,200)
                self.assertEqual([x["id"] for x in rows],ids)
            self.assertEqual(get(available+"&min=6&max=5")[0],400)
            self.assertEqual(get("/products/available?min=0&max=5")[0],400)
            self.assertEqual(request(port,"GET",available+"&min=0&max=5")[0],401)
            counts="/products/available/count?name="+quote("商品")
            self.assertEqual(get(counts+"&min=0&max=5"),(200,{"count":3}))
            self.assertEqual(get(counts+"&min=5&max=5"),(200,{"count":2}))
            self.assertEqual(get(counts+"&min=0&max=0"),(200,{"count":0}))
            self.assertEqual(get(counts+"&min=6&max=5")[0],400)
            post("/products",id=3,name="排除",stock=12)
            alerts="/products/alerts?min_id=4&low=3&high=12"
            self.assertEqual([row["id"] for row in get(alerts)[1]],[9,10])
            self.assertEqual([row["id"] for row in get(alerts+"&offset=1")[1]],[10])
            self.assertEqual(get(alerts+"&offset=2"),(200,[]))
            self.assertEqual(get("/products/alerts?min_id=1&low=4&high=4")[0],400)
            self.assertEqual(request(port,"GET",alerts)[0],401)
            summary="/purchases/summary?user_id=1"
            self.assertEqual(get(summary), (200,dict(count=0,sum=0)))
            self.assertEqual(get("/users/purchases/1"), (200,[]))
            self.assertEqual(get("/users/purchases/3")[0],404)
            for key, uid, quantity in [(1,1,3),(2,2,1),(3,1,4)]:
                post("/purchases", id=key, user_id=uid, product_id=9, quantity=quantity)
            self.assertEqual(get(summary), (200,dict(count=2,sum=7)))
            self.assertEqual([x["id"] for x in get("/users/purchases/1")[1]], [1,3])
            self.assertEqual(request(port,"GET",summary)[0],401)

    @unittest.skipUnless(fixture.installed(), "Oracle MySQL 8.x required")
    def test_purchase_search(self):
        with shop() as (binary, config, token, db), server(binary, config) as port:
            def post(path, **data):
                self.assertEqual(request(port, "POST", path, token, data)[0], 201)
            for n in (1, 2):
                post("/users", id=n, name="顾客"+str(n))
                post("/products", id=n+6, name="商品"+str(n), stock=10)
            for n, buyer, product in [(4,1,7),(8,2,7),(6,1,8),(2,1,7),(9,1,7)]:
                post("/purchases", id=n, user_id=buyer, product_id=product, quantity=1)
            endpoint = "/purchases/search?"
            query = endpoint+"user_id=1&product_id=7&limit=2"
            self.assertEqual(request(port, "GET", query)[0], 401)
            for suffix, ids in [("", [9,4]), ("&offset=2", [2]), ("&offset=3", [])]:
                status, rows = request(port, "GET", query+suffix, token)
                self.assertEqual(status, 200)
                self.assertEqual([row["id"] for row in rows], ids)
            for args in ("user_id=1&limit=2", "product_id=7&limit=1", "user_id=1&product_id=7",
                         "user_id=1&product_id=7&limit=21", "user_id=1&product_id=7&limit=0",
                         "user_id=1&product_id=7&limit=1&offset=-1"):
                self.assertEqual(request(port, "GET", endpoint+args, token)[0], 400, args)

    @unittest.skipUnless(fixture.installed(), "Oracle MySQL 8.x required")
    def test_product_responses(self):
        with shop() as (binary, config, token, db), server(binary, config) as port:
            def get(path):
                return request(port, "GET", path, token)
            self.assertEqual(request(port, "GET", "/products")[0], 401)
            self.assertEqual(get("/products"), (200, []))
            self.assertEqual(get("/products/1")[0], 404)
            for path in ("/products?offset=-1", "/orders?user_id=0", "/purchases?user_id=0"):
                self.assertEqual(get(path)[0], 400)
            self.assertEqual(request(port, "POST", "/orders", token,
                                     dict(id=1, user_id=1, amount=-1, title="茶"))[0], 400)
            rows = [dict(id=n, name=f"茶杯{n}", stock=0) for n in range(1, 22)]
            for product in reversed(rows):
                self.assertEqual(request(port, "POST", "/products", token, product)[0], 201)
            self.assertEqual(get("/products"), (200, rows[:20]))
            self.assertEqual(get("/products?offset=20"), (200, rows[20:]))
            self.assertEqual(get("/products/21"), (200, rows[-1]))
            db.query("USE moraine_fixture; RENAME TABLE products TO products_offline")
            self.assertEqual(get("/products")[0], 503)
            self.assertEqual(get("/products/21")[0], 503)
            db.query("USE moraine_fixture; RENAME TABLE products_offline TO products")
            self.assertEqual(get("/products/21"), (200, rows[-1]))

    @unittest.skipUnless(fixture.installed(), "Oracle MySQL 8.x required")
    def test_purchase_transaction(self):
        with shop() as (binary, config, token, db), server(binary, config) as a, server(binary, config) as b:
            product = dict(id=7, name="茶杯", stock=3)
            order = dict(id=10, user_id=1, product_id=7, quantity=1)
            def post(path, data, port=a):
                return request(port, "POST", path, token, data)[0]
            self.assertEqual(post("/users", dict(id=1, name="小雨")), 201)
            self.assertEqual(post("/products", dict(product, stock=-1)), 400)
            self.assertEqual(post("/products", product), 201)
            self.assertEqual(post("/purchases", dict(order, quantity=0)), 400)
            self.assertEqual(post("/purchases", dict(order, quantity=4)), 409)
            self.assertEqual(post("/purchases", dict(order, user_id=2)), 409)
            self.assertEqual(post("/purchases", dict(order, product_id=8)), 409)
            self.assertEqual(post("/purchases", order), 201)
            self.assertEqual(post("/purchases", order), 409)
            self.assertEqual(request(b, "GET", "/products/7", token), (200, dict(product, stock=2)))
            self.assertEqual(request(b, "GET", "/purchases?user_id=1", token),
                             (200, [dict(order, title="茶杯")]))
            self.assertEqual(post("/purchases", dict(order, id=11)), 201)
            with ThreadPoolExecutor(2) as pool:
                replies = list(pool.map(lambda port, key: post("/purchases", dict(order, id=key), port),
                                        [a, b], [12, 13]))
            self.assertEqual(sorted(replies), [201, 409])
            self.assertEqual(request(a, "GET", "/products/7", token), (200, dict(product, stock=0)))
            self.assertEqual(db.query("USE moraine_fixture; SELECT COUNT(*),SUM(quantity) FROM purchases;"),
                             b"3\t3\n")

    @unittest.skipUnless(fixture.installed(), "Oracle MySQL 8.x required")
    def test_shop_restart(self):
        with shop() as (binary, config, token, db):
            config.chmod(0o644)
            result = subprocess.run([binary, config], capture_output=True, timeout=5)
            self.assertEqual((result.returncode, result.stdout), (2, b""))
            config.chmod(0o600)
            with server(binary, config) as port:
                def check(status, method, path, data=None):
                    actual, body = request(port, method, path, token, data)
                    self.assertEqual(actual, status, (method, path, body))
                    return body

                for key in (None, token[:-1], token + "x", "X" * len(token)):
                    self.assertEqual(request(port, "GET", "/users", key)[0], 401)
                client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                try:
                    client.putrequest("GET", "/users")
                    for _ in range(2):
                        client.putheader("Authorization", "Bearer " + token)
                    client.endheaders()
                    self.assertEqual(client.getresponse().status, 400)
                finally:
                    client.close()
                check(400, "POST", "/users", b'{"id":1,"id":2,"name":"x"}')
                check(400, "POST", "/users", {"id": 0, "name": "x"})
                check(400, "POST", "/users", {"id": 1, "name": "x" * 49})
                check(400, "GET", "/users?offset=abc")
                check(400, "GET", "/users/0")
                check(404, "GET", "/users/1")
                check(405, "DELETE", "/users")
                check(400, "GET", "/users/2147483648")
                check(400, "POST", "/users", {"id": 1, "name": ""})
                check(404, "GET", "/unknown")
                for path, allow in [("/users", "GET, POST"), ("/users/1", "GET, PUT, DELETE")]:
                    client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    try:
                        client.request("PATCH", path, b"{}", {"Authorization": "Bearer "+token,
                                                              "Content-Type": "application/json"})
                        reply = client.getresponse()
                        self.assertEqual((reply.status, reply.getheader("Allow")), (405, allow))
                    finally:
                        client.close()
                self.assertEqual(check(200, "GET", "/users"), [])
                user = {"id": 1, "name": "林夏"}
                check(201, "POST", "/users", user)
                check(409, "POST", "/users", user)
                check(200, "PUT", "/users/1", {"name": "小雨"})
                self.assertEqual(check(200, "GET", "/users/1"), {"id": 1, "name": "小雨"})
                self.assertEqual(check(200, "GET", "/users?offset=1"), [])
                check(200, "DELETE", "/users/1")
                check(404, "DELETE", "/users/1")
                order = {"id": 2, "user_id": 1, "title": '茶杯"蓝色"😀', "amount": 2**35}
                check(409, "POST", "/orders", order)
                check(201, "POST", "/users", user)
                check(201, "POST", "/orders", order)
                check(409, "DELETE", "/users/1")
                db.stop()
                check(503, "POST", "/users", {"id": 9, "name": "离线"})
                check(503, "GET", "/users")
                self.assertEqual(request(port, "GET", "/health")[0], 200)
                db.start()
                check(404, "GET", "/users/9")
                check(400, "GET", "/orders")
                self.assertEqual(check(200, "GET", "/orders?user_id=2&offset=0"), [])
            with server(binary, config) as port:
                self.assertEqual(request(port, "GET", "/orders?user_id=1", token), (200, [order]))
