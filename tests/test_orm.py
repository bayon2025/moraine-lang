"""Exercise generated packages as independent installed consumers."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_mysql import fixture

ROOT=Path(__file__).resolve().parents[1]
CLI=ROOT/"moraine"
SAMPLE=ROOT/"examples/orm"


class OrmTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root=Path(td.name).resolve()

    def cli(self,*args,code=0):
        result=subprocess.run([CLI,*args],cwd=self.root,capture_output=True,text=True,timeout=60)
        self.assertEqual(result.returncode,code,result.stderr)
        self.assertNotIn("Traceback",result.stderr)
        return result.stdout

    def test_offline_install_and_custom_schema(self):
        self.cli("new","shop","--zh")
        self.assertIn("db.mysql.local",self.cli("add","orm","--project","shop"))
        self.assertIn("orm@0.1.0",self.cli("list","--project","shop"))
        self.cli("new","sample","--template","zh-orm")
        self.cli("project","check","--locked","--project","sample")
        self.assertEqual((self.root/"shop/vendor/orm/orm.mor").read_bytes(),
                         (self.root/"sample/vendor/orm/orm.mor").read_bytes())
        schema={"version":"1.2.0","models":[{"name":"Book","table":"books","zh":"书籍",
                 "fields":[{"name":"title","type":"text","zh":"书名"}]}]}
        path=self.root/"book.json"
        path.write_text(json.dumps(schema))
        self.cli("orm","generate",path,"-o","books")
        self.cli("orm","generate",path,"-o","books",code=1)
        self.cli("new","library","--zh")
        self.cli("add","books/orm.morpkg","--alias","store","--project","library")
        self.assertIn("store -> orm@1.2.0",self.cli("list","--project","library"))
        self.assertIn("Book_create",(self.root/"library/vendor/orm/orm.mor").read_text())
        for change in ({"objects":1},{"summary":{"by":"name","sum":"id"}},{"relations":["name"]},{"find_json":"true"},{"table":"books; DROP TABLE users"},{"fields":[{"name":"id","zh":"主键","type":"text"}]},
                       {"fields":[{"name":"owner","zh":"作者","type":"i32","references":"Unknown"},
                                  {"name":"title","type":"text","zh":"书名"}]}):
            path.write_text(json.dumps({**schema,"models":[{**schema["models"][0],**change}]}))
            self.cli("orm","generate",path,"-o","bad",code=1)
            self.assertFalse((self.root/"bad").exists())

    def test_chinese_query_builder(self):
        base=["orm","query",SAMPLE/"models.json","--model","订单","--name","range_by_user",
              "--zh","查询用户订单区间","--version","0.2.0"]
        doc=self.cli(*base,"--where","用户编号","--where","金额分>=","--where","amount<",
                     "--sort","金额分","--order","降序","--relation","用户编号")
        schema=self.root/"extended.json"
        schema.write_text(doc)
        self.cli("orm","generate",schema,"-o","result")
        source=(self.root/"result/orm.mor").read_text()
        self.assertIn("WHERE user_id=? AND amount>=? AND amount<? ORDER BY amount DESC,id ASC LIMIT ",source)
        self.assertIn("Order_parent_user_id",source)
        self.assertIn("Order_for_user_id",source)
        for args in (["--any","金额分"],["--any","用户编号.姓名","--any","标题"],["--where","金额分>=1"],["--where","title OR id"],["--relation","标题"],
                     ["--where","用户编号.缺失"],["--where","标题.姓名"],["--sort","缺失"],["--where","金额分","--where","amount="]):
            self.cli(*base,*args,code=1)

    def test_named_queries(self):
        schema=json.loads((SAMPLE/"models.json").read_text())
        model=schema["models"][1]
        query=dict(name="filter",zh="筛选订单",where=["title","amount","user_id"],order="asc")
        path=self.root/"models.json"
        model["queries"]=[query]
        path.write_text(json.dumps(schema))
        self.cli("orm","generate",path,"-o","generated")
        code=(self.root/"generated/orm.mor").read_text()
        self.assertIn("WHERE title=? AND amount=? AND user_id=? ORDER BY id ASC LIMIT ",code)
        for invalid in ([query,query], [dict(query,where=["unknown"])], [dict(query,where=["id","id"])],
                        [dict(query,sort="missing")], [dict(query,where=[["amount","!="]])], [dict(query,order="random")], [dict(query,where=[{}])], [query]*9):
            model["queries"]=invalid
            path.write_text(json.dumps(schema))
            self.cli("orm","generate",path,"-o","bad",code=1)
            self.assertFalse((self.root/"bad").exists())

    def test_reject_destructive_migration(self):
        old=SAMPLE/"models.json"
        schema=json.loads(old.read_text())
        schema["version"]="0.2.0"
        schema["models"].pop()
        new=self.root/"new.json"
        new.write_text(json.dumps(schema))
        self.cli("orm","generate",new,"--from-schema",old,"-o","bad",code=1)
        self.assertFalse((self.root/"bad").exists())

    @unittest.skipUnless(fixture.installed(),"requires installed Oracle MySQL 8")
    def test_real_orm(self):
        extended=self.root/"parent.json"
        extended.write_text(self.cli("orm","query",SAMPLE/"models.json","--model","订单","--name","owner",
                            "--zh","查询客户订单","--version","0.1.1","--where","用户编号.姓名","--any","金额分>=","--any","编号"))
        doc=json.loads(extended.read_text())
        doc["models"][1]["queries"][-1].update(project={"title":"user_id.name"},groups=[["user_id",["id",">"]]])
        extended.write_text(json.dumps(doc))
        self.cli("orm","generate",extended,"-o","generated")
        self.cli("new","shop","--template","zh-orm")
        with fixture.running() as db:
            db.query("USE moraine_fixture;"+(self.root/"generated/schema.sql").read_text())
            lines=self.cli("run","--project","shop","--",db.sock).splitlines()
            self.assertEqual(lines[0],"林夏")
            self.assertEqual(json.loads(lines[1]),[dict(id=100,user_id=1,title='茶杯"蓝色"😀',amount=1299)])
            self.assertEqual(db.query("USE moraine_fixture; SELECT COUNT(*) FROM users; SELECT COUNT(*) FROM orders;"),b"0\n0\n")
            app=self.root/"native"
            self.cli("new",app)
            cfg=json.loads((app/"moraine.json").read_text())
            cfg["capabilities"]=["heap","db.mysql.local","stdout","stderr"]
            (app/"moraine.json").write_text(json.dumps(cfg))
            self.cli("project","lock","--project",app)
            self.cli("add","generated/orm.morpkg","--project",app)
            program='''import orm "pkg:orm";
import db "std:mysql";
import io "std:io";
export fn moraine_main(argc:i32)->i32 {
    using socket=string_utf8();using user=string_utf8();using pass=string_utf8();
    if !str_append(socket,"SOCKET") || !str_append(user,"moraine_fixture") || !str_append(pass,"fixture-pass-92"){return 1;}
    let c:i32=db.open(borrow socket,borrow user,borrow pass,borrow user);
    if c<=0 || db.begin(c)!=0 {return 2;}
    using text=string_utf8();if !str_append(text,"中文' ? --"){return 3;}
    if orm.User_create(c,1,borrow text)!=1 || orm.User_create(c,1,borrow text)>=0 {return 4;}
    if orm.Order_create(c,5,1,borrow text,3i64)!=1 || orm.Order_create(c,7,1,borrow user,4i64)!=1 {return 5;}
    if orm.Order_create(c,6,2,borrow text,1i64)>=0 {return 6;}
    if orm.User_delete(c,1)>=0 || orm.Order_delete(c,42)!=0 {return 7;}
    using missing=orm.Order_find(c,42);
    match move missing {ok(item){return 8;} err(e){if e!=2u8 {return 9;}}}
    using result=orm.Order_query_owner(c,borrow text,4i64,99,1,99,20,0);
    match move result {
        ok(page){match io.write_chunk(1,borrow page,len(page)){ok(n){}err(e){return 10;}}}
        err(e){return 11;}
    }
    if db.commit(c)!=0 {return 12;}
    return db.close(c);
}'''
            (app/"main.mor").write_text(program.replace("SOCKET",str(db.sock)))
            self.cli("project","lock","--project",app)
            self.assertEqual(json.loads(self.cli("run","--project",app)),
                             [dict(id=7,user_id=1,title="中文' ? --",amount=4)])
            self.assertEqual(db.query("SELECT COUNT(*) FROM moraine_fixture.orders"),b"2\n")
            schema=json.loads((SAMPLE/"models.json").read_text())
            schema["version"]="0.2.0"
            schema["models"][1]["fields"].append(dict(name="status",zh="状态",type="i32",default=7))
            new=self.root/"new.json"
            new.write_text(json.dumps(schema))
            self.cli("orm","generate",new,"--from-schema",SAMPLE/"models.json","-o","next")
            db.query("USE moraine_fixture;"+(self.root/"next/migration.sql").read_text())
            self.assertEqual(db.query("SELECT id,status FROM moraine_fixture.orders ORDER BY id"),b"5\t7\n7\t7\n")
