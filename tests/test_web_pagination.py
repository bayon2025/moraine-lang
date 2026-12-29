"""Independent Web pagination contract and real authenticated business APIs."""
import json
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from urllib.parse import quote

from test_mysql import fixture
from moraine_web import ROOT,request,server,shop

class PaginationTests(unittest.TestCase):
    def cli(self,*args,expected=0):
        got=subprocess.run([ROOT/"moraine",*args],capture_output=True,text=True,timeout=60)
        self.assertEqual(got.returncode,expected,got.stderr)
        self.assertNotIn("Traceback",got.stderr)
        return got.stdout

    def test_package_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=Path(tmp).resolve()/"native"
            self.cli("new",app)
            cfg=app/"moraine.json"
            data=json.loads(cfg.read_text())
            data["capabilities"]=["heap","net.loopback","stdout","stderr"]
            cfg.write_text(json.dumps(data))
            self.cli("project","lock","--project",app)
            self.cli("add","web","--project",app)
            path=app/"main.mor"
            path.write_text('''import web "pkg:web";
import io "std:io";
export fn moraine_main(argc:i32)->i32 {
    using items=string_utf8();
    if !str_append(items,"[1,2]"){return 1;}
    using valid=web.page_data(9223372036854775807i64,1,2,borrow items);
    match move valid {ok(value){match io.write_chunk(1,borrow value,len(value)){ok(n){}err(e){return 2;}}}err(e){return 3;}}
    using mismatch=web.page_data(1i64,1,2,borrow items);
    match move mismatch {ok(value){return 4;}err(e){}}
    using bad=string_utf8();if !str_append(bad,"{}"){return 5;}
    using malformed=web.page_data(0i64,1,2,borrow bad);
    match move malformed {ok(value){return 6;}err(e){}}
    using negative=web.page_data(-1i64,1,2,borrow items);
    match move negative {ok(value){return 7;}err(e){}}
    match web.page_start(2147483647,20){ok(n){return 8;}err(e){}}
    match web.page_start(2147483647,1){ok(n){if n!=2147483646{return 9;}}err(e){return 10;}}
    return 0;
}''')
            self.cli("project","lock","--project",app)
            self.assertEqual(json.loads(self.cli("run","--project",app)),
                             dict(total=9223372036854775807,page=1,limit=2,offset=0,items=[1,2]))

    def test_chain_page_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=Path(tmp).resolve()/"shop"
            self.cli("new",app,"--template","zh-shop")
            path=app/"main.zh"
            header=path.read_text().split("结构 采购资料")[0]
            program=header+"""
函数 查询一页(连接: 整数, 页码: 整数, 条数: 整数) 返回 结果<整数, 字节>
    设 名单 = 用户资料.查询().分页(页码, 条数).获取()
    返回 成功(1)

函数 检查(页码: 整数, 条数: 整数) 返回 整数
    匹配 查询一页(0, 页码, 条数)
        成功 数量
            返回 1
        失败 原因
            若 原因 == 75u8
                返回 0
            返回 2
函数 主() 返回 整数
    返回 检查(0, 1) + 检查(1, 0) + 检查(1, 129) + 检查(2147483647, 2)
"""
            cmd=["zh","prepare","--locked","--project",app,path]
            baseline=[(app/name).read_bytes() for name in ("main.mor","moraine.lock")]
            for chain,error in [
                ("分页(0, 1).获取()","页码应为"),
                ("分页(-1, 2).获取()","页码应为"),
                ("分页(1, -1).获取()","每页条数"),
                ("分页(1, 129).获取()","每页条数"),
                ("分页(1, 21).包含(订单资料).获取()","1 到 20"),
                ("分页(2147483647, 2).获取()","偏移超出"),
                ("分页(1, 2).限制(1).获取()","不能与"),
                ("偏移(0).分页(1, 2).获取()","不能与"),
                ("分页(1, 2).分页(2, 3).获取()","不能重复"),
                ("分页(1, 2).计数()","请移除分页"),
                ("分页(1, 2).求和(编号)","请移除分页"),
            ]:
                with self.subTest(chain=chain):
                    path.write_text(program.replace("分页(页码, 条数).获取()",chain))
                    result=subprocess.run([ROOT/"moraine",*cmd],capture_output=True,text=True,timeout=30)
                    self.assertEqual(result.returncode,1)
                    self.assertIn(error,result.stderr)
                    self.assertNotIn("Traceback",result.stderr)
                    self.assertEqual(baseline,[(app/name).read_bytes() for name in ("main.mor","moraine.lock")])
            path.write_text(program)
            self.cli(*cmd)
            self.cli("project","run","--project",app,"--locked")

    def test_uniform_shorthand_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=Path(tmp).resolve()/"shop"
            self.cli("new",app,"--template","zh-shop")
            p=app/"main.zh";original=p.read_text();baseline=(app/"main.mor").read_bytes()
            for old,new in [
                ('返回 统一分页 用户资料','返回 统一分页 新订单'),
                ('返回 统一分页 用户资料','返回 统一分页 用户资料\n    返回 成功(200)'),
                ('接口 获取 "/users/page"','接口 提交 "/users/page"'),
            ]:
                p.write_text(original.replace(old,new,1))
                got=subprocess.run([ROOT/"moraine","zh","prepare","--locked","--project",app,p],
                    capture_output=True,text=True,timeout=60)
                self.assertNotEqual(got.returncode,0)
                self.assertIn("main.zh:",got.stderr)
                self.assertNotIn("Traceback",got.stderr)
                self.assertEqual((app/"main.mor").read_bytes(),baseline)

    @unittest.skipUnless(fixture.installed(),"Oracle MySQL 8.x required")
    def test_business_pagination(self):
        with shop() as (binary,config,token,db),server(binary,config) as port:
            def call(method,path,data=None,auth=token):return request(port,method,path,auth,data)
            def get(path):return call("GET",path)
            def post(path,data):self.assertEqual(call("POST",path,data)[0],201)
            def page(total,number,limit,items):return 200,dict(total=total,page=number,limit=limit,offset=(number-1)*limit,items=items)
            self.assertEqual(get("/users/page"),page(0,1,20,[]))
            users=[dict(id=i,name=f"用户{i}😀") for i in (1,2,3)]
            for user in reversed(users):post("/users",user)
            self.assertEqual(get("/users/page"),page(3,1,20,users))
            self.assertEqual(get("/users/page?page=2&limit=2&offset=2"),page(3,2,2,users[2:]))
            self.assertEqual(get("/users/page?page=3&limit=2"),page(3,3,2,[]))
            self.assertEqual(get("/users"),(200,users)) # legacy raw array
            for query in ("page=0","page=-1","page=1&page=2","limit=0","limit=21","limit=2&limit=3","page=x",
                          "page=2147483647&limit=20","page=2&limit=2&offset=0","offset=1","offset=0&offset=0"):
                self.assertEqual(get("/users/page?"+query)[0],400,query)
            self.assertEqual(call("GET","/users/page",auth=None)[0],401)
            self.assertEqual(call("GET","/users/page",auth="wrong")[0],401)
            self.assertEqual(call("POST","/users/page",{})[0],405)
            products=[dict(id=11,name="茶杯",stock=8),dict(id=12,name="茶杯",stock=5),dict(id=13,name="其它",stock=2)]
            for item in products:post("/products",item)
            self.assertEqual(get("/products/page?limit=2"),page(3,1,2,products[:2]))
            target=products[2]
            for extra in (dict(stcok=999),dict(id=13,extra={"nested":[1]})):
                self.assertEqual(call("PUT","/products/13",dict(name="误写",stock=4,**extra))[0],400)
                self.assertEqual(get("/products/13"),(200,target))
            self.assertEqual(call("PUT","/users/1",dict(name="错误",other=1))[0],400)
            self.assertEqual(get("/users/1"),(200,users[0]))
            self.assertEqual(call("PUT","/products/13",{"name":"修改","stock":3})[0],200)
            self.assertEqual(get("/products/13"),(200,dict(target,name="修改",stock=3)))
            self.assertEqual(call("PUT","/products/13",{"id":12,"name":"错误","stock":3})[0],400)
            self.assertEqual(call("PUT","/products/13",{"name":"错误","stock":-1})[0],400)
            self.assertEqual(call("DELETE","/products/13")[0],200)
            self.assertEqual(get("/products/13")[0],404)
            self.assertEqual(get("/products/page?limit=2"),page(2,1,2,products[:2]))
            orders=[dict(id=21,user_id=1,title='甲"😀',amount=10),dict(id=22,user_id=1,title="乙",amount=20),
                    dict(id=23,user_id=2,title="他人",amount=30)]
            for item in orders:post("/orders",item)
            self.assertEqual(get("/orders/page?user_id=1&limit=1"),page(2,1,1,[orders[1]]))
            self.assertEqual(get("/orders/page?user_id=1&page=2&limit=1"),page(2,2,1,[orders[0]]))
            self.assertEqual(get("/orders/page?user_id=3"),page(0,1,20,[]))
            self.assertEqual(get("/orders/page?user_id=4")[0],404)
            self.assertEqual(get("/orders/21"),(200,orders[0]))
            self.assertEqual(call("PUT","/orders/21",dict(user_id=1,title="错误",amount=51,extra=1))[0],400)
            self.assertEqual(get("/orders/21"),(200,orders[0]))
            time.sleep(1.05)
            self.assertEqual(call("PUT","/orders/21",dict(user_id=1,title="更新",amount=51))[0],200)
            orders[0]=dict(orders[0],title="更新",amount=51)
            self.assertEqual(get("/orders/21"),(200,orders[0]))
            self.assertEqual(call("PUT","/orders/21",dict(user_id=999,title="错误",amount=1))[0],409)
            self.assertEqual(get("/orders/21"),(200,orders[0]))
            self.assertEqual(call("PUT","/orders/21",dict(id=22,user_id=1,title="错误",amount=1))[0],400)
            self.assertEqual(get("/users/with-orders/page?limit=2"),
                             page(3,1,2,[dict(users[0],orders=orders[:2]),dict(users[1],orders=orders[2:])]))
            self.assertEqual(get("/users/with-orders/page?limit=2&page=2"),
                             page(3,2,2,[dict(users[2],orders=[])]))
            self.assertEqual(call("DELETE","/orders/22")[0],200)
            self.assertEqual(get("/orders/22")[0],404)
            self.assertEqual(get("/orders/page?user_id=1"),page(1,1,20,[orders[0]]))
            self.assertEqual(call("DELETE","/users/1")[0],409)
            purchases=[dict(id=31,user_id=1,product_id=11,quantity=2),dict(id=32,user_id=1,product_id=12,quantity=1),
                       dict(id=33,user_id=2,product_id=11,quantity=1)]
            for item in purchases:post("/purchases",item)
            rows=[dict(x,title="茶杯") for x in purchases]
            self.assertEqual(get("/purchases/page?user_id=1&limit=1"),page(2,1,1,[rows[1]]))
            self.assertEqual(get("/purchases/search/page?user_id=1&product_id=11"),page(1,1,20,[rows[0]]))
            self.assertEqual(get("/purchases/search/page?user_id=1&product_id=99"),page(0,1,20,[]))
            self.assertEqual(get("/purchases/page?user_id=3"),page(0,1,20,[]))
            self.assertEqual(get("/purchases/page?user_id=4")[0],404)
            self.assertEqual(get("/purchases/31"),(200,rows[0]))
            self.assertEqual(call("DELETE","/purchases/31")[0],405)
            self.assertEqual(call("DELETE","/products/11")[0],409)
            actual=[dict(products[0],stock=5),dict(products[1],stock=4)]
            q="/products/available/page?name="+quote("茶杯")+"&min=0&max=10&limit=1&page=2"
            self.assertEqual(get(q),page(2,2,1,actual[:1]))
            self.assertEqual(get("/products/page"),page(2,1,20,actual))
            self.assertEqual(db.query("SELECT COUNT(*) FROM moraine_fixture.purchases"),b"3\n")
            # The fixture retains the existing 64-per-second rate limit.
            time.sleep(1.05)
            rows=",".join(f"({100+i},3,'x',1)" for i in range(128))
            db.query("INSERT INTO moraine_fixture.orders(id,user_id,title,amount) VALUES "+rows)
            self.assertEqual(get("/users/with-orders/page?page=3&limit=1")[0],503)
            self.assertEqual(get("/orders/page?user_id=3&limit=1"),
                             page(128,1,1,[dict(id=227,user_id=3,title="x",amount=1)]))
            self.assertEqual(get("/users/page?page=3&limit=1"),page(3,3,1,users[2:]))
            db.query("USE moraine_fixture; RENAME TABLE products TO products_offline")
            self.assertEqual(get("/products/page")[0],503)
            db.query("USE moraine_fixture; RENAME TABLE products_offline TO products")
            self.assertEqual(get("/products/page"),page(2,1,20,actual))
