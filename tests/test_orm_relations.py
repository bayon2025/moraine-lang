"""Batch 28: real foreign-key associations, bounded nested serialization and diagnostics."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_mysql import fixture
from moraine_web import ROOT, request, server, shop

class RelationshipTests(unittest.TestCase):
    def test_relations_compile_and_rejections(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=Path(tmp).resolve()/"shop"
            cli=ROOT/"moraine"
            subprocess.run([cli,"new",app,"--template","zh-shop"],check=True,timeout=60)
            path=app/"main.zh"
            original=path.read_text()
            cmd=[cli,"zh","prepare","--locked","--project",app,path]
            subprocess.run(cmd,check=True,timeout=60)
            baseline=(app/"main.mor").read_bytes()
            variants=[
                ("用户.关联查询(订单资料)", "用户.关联查询(商品资料)"),
                ("用户.关联查询(订单资料)", "用户.关联查询(订单资料, 编号)"),
                ("包含(订单资料, \"orders\")", "包含(订单资料, \"id\")"),
                ("包含(订单资料, \"orders\")", "包含(商品资料)"),
                ("包含(订单资料, \"orders\")", "包含(订单资料).包含(订单资料)"),
                ('.包含(订单资料, "orders")\n        .获取全部()', '.包含(订单资料, "orders")\n        .计数()'),
                ("设 正文 = JSON.序列化(名单)\n    返回 成功(移动 正文)\n\n接口 获取 \"/users/orders", "名单.清空()\n    设 正文 = JSON.序列化(名单)\n    返回 成功(移动 正文)\n\n接口 获取 \"/users/orders"),
            ]
            for old,new in variants:
                self.assertIn(old,original)
                path.write_text(original.replace(old,new,1))
                got=subprocess.run(cmd,capture_output=True,text=True,timeout=60)
                self.assertNotEqual(got.returncode,0,(old,new,got.stdout))
                self.assertIn("main.zh:",got.stderr)
                self.assertNotIn("Traceback",got.stderr)
                self.assertEqual((app/"main.mor").read_bytes(),baseline)
            path.write_text(original.replace("用户.关联查询(订单资料)","用户.关联查询(订单资料, 用户编号)",1)
                .replace('包含(订单资料, "orders")','包含(订单资料, 用户编号, "orders")',1))
            subprocess.run(cmd,check=True,timeout=60)

    @unittest.skipUnless(fixture.installed(),"Oracle MySQL 8.x required")
    def test_actual_mysql_relations(self):
        with shop() as (binary,config,token,db),server(binary,config) as port:
            def get(url,key=token):return request(port,"GET",url,key)
            users=[dict(id=1,name="林夏😀"),dict(id=2,name="李四"),dict(id=3,name="无订单")]
            orders=[dict(id=10,user_id=1,title='茶杯"甲"😀',amount=400),dict(id=12,user_id=1,title="乙",amount=900),
                    dict(id=13,user_id=2,title="他人订单",amount=500)]
            for user in users:self.assertEqual(request(port,"POST","/users",token,user)[0],201)
            for order in orders:self.assertEqual(request(port,"POST","/orders",token,order)[0],201)
            self.assertEqual(get("/users/orders?user_id=1&limit=10"),(200,[orders[1],orders[0]]))
            self.assertEqual(get("/users/orders?user_id=1&limit=1&offset=1"),(200,[orders[0]]))
            self.assertEqual(get("/users/orders?user_id=2&limit=10"),(200,[orders[2]]))
            self.assertEqual(get("/users/orders?user_id=3&limit=10"),(200,[]))
            self.assertEqual(get("/users/orders?user_id=4&limit=10")[0],404)
            self.assertEqual(get("/users/orders?user_id=1&limit=0")[0],400)
            self.assertEqual(get("/users/orders?user_id=1&limit=10",None)[0],401)
            expected=[dict(users[0],orders=orders[:2]),dict(users[1],orders=[orders[2]]),dict(users[2],orders=[])]
            self.assertEqual(get("/users/with-orders?limit=20"),(200,expected))
            self.assertEqual(get("/users/with-orders?limit=1&offset=2"),(200,expected[2:]))
            self.assertEqual(get("/users/with-orders?limit=20&offset=20"),(200,[]))
            # Fixture-only data: overflow must fail rather than silently truncate.
            rows=",".join(f"({100+i},3,'x',1)" for i in range(127))
            db.query("INSERT INTO moraine_fixture.orders(id,user_id,title,amount) VALUES "+rows)
            status,body=get("/users/with-orders?limit=1&offset=2")
            self.assertEqual(status,200)
            self.assertEqual(len(body[0]["orders"]),127)
            db.query("INSERT INTO moraine_fixture.orders(id,user_id,title,amount) VALUES (227,3,'x',1)")
            self.assertEqual(get("/users/with-orders?limit=1&offset=2")[0],503)
            self.assertEqual(get("/users/orders?user_id=3&limit=1")[0],200)
            # An error must not poison the connection or unrelated parent.
            self.assertEqual(get("/users/with-orders?limit=1"),(200,expected[:1]))
            db.query("DELETE FROM moraine_fixture.orders WHERE user_id=3")
            rows=",".join(f"({100+i},3,REPEAT('x',500),1)" for i in range(20))
            db.query("INSERT INTO moraine_fixture.orders(id,user_id,title,amount) VALUES "+rows)
            self.assertEqual(get("/users/with-orders?limit=1&offset=2")[0],503)
            self.assertEqual(get("/users/orders?user_id=3&limit=20")[0],503)
            self.assertEqual(get("/users/orders?user_id=3&limit=1")[0],200)
