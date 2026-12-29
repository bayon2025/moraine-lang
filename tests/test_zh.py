"""Deterministic, bounded experimental Chinese frontend through actual native CLI."""
import json
import pathlib
import subprocess
import tempfile
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]; CLI=ROOT/"moraine"
class ChineseTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr);self.assertNotIn(b"Traceback",r.stderr);return r.stdout,r.stderr
    def src(self,text):
        p=self.root/"中文😀.zh";p.write_text(text,encoding="utf-8");return p
    def test_contextual_transaction_name(self):
        for program in ("""函数 主() 返回 整数
    设 事务 = 0
    设 数: 整数 = 事务
    返回 数
""", """函数 事务(数: 整数) 返回 整数
    返回 数
函数 主() 返回 整数
    设 值 = 事务(0)
    返回 值
"""):
            self.cmd(CLI,"zh","check",self.src(program))

    def test_strict_json(self):
        source="""结构 记录
    名称: 文本 映射 "name"
函数 主() 返回 整数
    设 输入 = SOURCE
    设 对象 = JSON.DECODER<TYPE>(输入)
    设 正文 = JSON.序列化(对象)
    输出 正文
    返回 0
"""
        def run(data,code=0,decoder="严格反序列化"):
            program=source.replace("TYPE","列表<记录>" if data.startswith("[") else "记录")
            program=program.replace("DECODER",decoder).replace("SOURCE",json.dumps(data,ensure_ascii=False))
            return self.cmd(CLI,"zh","run",self.src(program),code=code)[0]
        extra='{"name":"茶","其他":{"a":[1,2]}}'
        self.assertEqual(json.loads(run(extra,decoder="反序列化")),{"name":"茶"})
        run(extra,77)
        run('[{"name":"A"},'+extra+']',77)
        self.assertEqual(json.loads(run(r'{"na\u006de":"茶,杯"}')),{"name":"茶,杯"})
        run(r'{"name":"A","na\u006de":"B"}',77)

    def test_json_objects(self):
        app=self.root/"objects"
        self.cmd(CLI,"new",app,"--template","zh-objects")
        lines=self.cmd(CLI,"run","--project",app)[0].decode().splitlines()
        self.assertEqual(json.loads(lines[0]),{"编号":1,"姓名":"小明","年龄":25})
        self.assertEqual(lines[1],"小明")
        self.assertEqual(json.loads(lines[2])[1]["姓名"],"林夏")
        self.assertEqual(lines[3],"2")

    def test_json_fields(self):
        source="""导入 读 "std:json"
导入 写 "std:jsonwrite"
结构 记录
    名称: 文本
    最小: 长整数
    最大: 无符号长整数
    可用: 布尔
函数 主() 返回 整数
    设 输入 = SOURCE
    设 对象 = JSON.反序列化<记录>(输入)
    设 正文 = JSON.序列化(对象)
    输出 正文
    返回 0
"""
        row={"名称":'小"明😀\n\\\0',"最小":-(2**63),"最大":2**64-1,"可用":False}
        def run(data,code=0):
            program=source.replace('SOURCE',json.dumps(data,ensure_ascii=False))
            return self.cmd(CLI,"zh","run",self.src(program),code=code)[0]
        self.assertEqual(json.loads(run(json.dumps(row))),row)
        for invalid in ({**row,"最大":2**64},{**row,"可用":0},{**row,"名称":"a"*1025}):
            run(json.dumps(invalid),77)

    def test_json_list(self):
        source="""结构 项
    值: 文本
函数 复制(原表: 列表<项>) 返回 列表<项>
    返回 原表
函数 主() 返回 整数
    设 输入 = SOURCE
    设 项目 = JSON.反序列化<列表<项>>(输入)
    设 副本 = 复制(项目)
    设 输出值 = JSON.序列化(副本)
    输出 输出值
    返回 0
"""
        for rows in ([],[{"值":""},{"值":"🌿"},{"值":"中文"}],[{"值":"第一项"},None]):
            program=source.replace("SOURCE",json.dumps(json.dumps(rows,indent=2)))
            code=77 if None in rows else 0
            result=self.cmd(CLI,"zh","run",self.src(program),code=code)[0]
            if not code:self.assertEqual(json.loads(result),rows)

    def test_list_functions(self):
        app=self.root/"people"
        self.cmd(CLI,"new",app,"--template","zh-filter")
        self.assertEqual(self.cmd(CLI,"run","--project",app)[0],"小明\n林夏\n2\n0\n3\n".encode())
        source=(app/"main.zh").read_text()
        changed=source.replace("    遍历 成员 于 成年","    成年.删除(0)\n    遍历 成员 于 成年")
        self.assertEqual(self.cmd(CLI,"zh","run",self.src(changed))[0],"林夏\n1\n0\n3\n".encode())
        for bad in (source.replace("名单: 列表<用户>","名单: 列表<整数>"),
                    source.replace("返回 列表<用户>","返回 列表<文本>"),
                    source.replace("输出 成员.姓名","成年.清空()")):
            self.cmd(CLI,"zh","check",self.src(bad),code=1)

    def test_list_copy_and_methods(self):
        source="""函数 筛选(源: 列表<整数>, 位置: 整数) 返回 列表<整数>
    源.删除(位置)
    返回 源

函数 再筛(源: 列表<整数>) 返回 列表<整数>
    设 新值 = 筛选(源, 0)
    返回 新值

函数 主() 返回 整数
    设 项目 = 列表<整数>()
    项目.添加(1)
    项目.添加(2)
    设 新表 = 再筛(项目)
    新表.删除(-1)
    新表.删除(10)
    常量 存在 = 新表.包含(2)
    若 存在 且 !新表.包含(1)
        输出 新表.数量()
    输出 项目.数量()
    返回 0
"""
        self.assertEqual(self.cmd(CLI,"zh","run",self.src(source))[0],b"1\n2\n")

    def test_collection_removal(self):
        source="""函数 主() 返回 整数
    设 名单 = 列表<文本>()
    名单.添加("小明")
    名单.添加("小红")
    若 名单.包含("小明")
        名单.删除(0)
    遍历 项 于 名单
        输出 项
    设 配置 = 字典<文本, 文本>()
    配置["地址"] = "本机"
    若 配置.包含键("地址")
        配置.删除("地址")
    输出 配置.数量()
    配置["数据"] = "新值"
    输出 配置["数据"]
    配置.清空()
    输出 配置.数量()
    设 次数 = 0
    当 次数 < 4100
        配置["名字"] = "复用"
        配置.删除("名字")
        次数 += 1
    若 配置.包含键("名字")
        返回 1
    返回 0
"""
        self.assertEqual(self.cmd(CLI,"zh","run",self.src(source))[0],"小红\n0\n新值\n0\n".encode())

    def test_collections_template(self):
        app=self.root/"collections"
        self.cmd(CLI,"new",app,"--template","zh-collections")
        self.assertEqual(self.cmd(CLI,"run","--project",app)[0],"小明\n小红\nmysql\n小明\n".encode())

    def test_collection_iteration(self):
        program="""函数 主() 返回 整数
    设 数字 = 列表<整数>()
    遍历 项 于 数字
        返回 1
    数字.添加(1)
    数字.添加(2)
    数字.添加(3)
    遍历 项 于 数字
        若 项 == 1
            继续
        输出 项
        跳出
    设 名单 = 列表<文本>()
    设 名称 = "茶杯😀"
    名单.添加(名称)
    名单.添加("水")
    遍历 名字 于 名单
        输出 名字
    遍历 名字 于 名单
        输出 名字
    返回 0
"""
        self.assertEqual(self.cmd(CLI,"zh","run",self.src(program))[0],"2\n茶杯😀\n水\n茶杯😀\n水\n".encode())
        for code in ("名单.添加(名字)", "名单.添加(1)"):
            self.cmd(CLI,"zh","check",self.src(program.replace("输出 名字",code)),code=1)

    def test_dictionary_update(self):
        program="""函数 主() 返回 整数
    设 设置 = 字典<文本, 文本>()
    设 键 = "名称"
    设置[键] = "旧"
    设 原值 = 设置["名称"]
    设置["名称"] = "新"
    设置["备份"] = 原值
    输出 设置[键]
    输出 设置["备份"]
    设 地址 = 设置.读取("地址", "本机")
    设 新值 = 设置.读取(键, "旧")
    输出 地址
    输出 新值
    返回 0
"""
        self.assertEqual(self.cmd(CLI,"zh","run",self.src(program))[0],"新\n旧\n本机\n新\n".encode())
        self.cmd(CLI,"zh","run",self.src(program.replace("输出 设置[键]",'输出 设置["未知"]')),code=76)

    def test_record_template(self):
        app=self.root/"people"
        self.cmd(CLI,"new",app,"--template","zh-records")
        self.assertEqual(self.cmd(CLI,"run","--project",app)[0],"小明\n".encode())
        example=(app/"main.zh").read_text()
        for old,new in [("自己.年龄","自己.年纪"),("姓名: 文本","编号: 文本"),
                        ("用户(1,", "用户(真,"),("用户(1,", "用户("),
                        ("当前用户.是否成年()", "当前用户.检查()")]:
            self.cmd(CLI,"zh","check",self.src(example.replace(old,new)),code=1)

    def test_record_methods(self):
        source="""结构 数量
    值: 整数
    函数 达标(下限: 整数) 返回 布尔
        返回 自己.值 >= 下限

结构 商品
    名称: 文本
    库存: 整数
    函数 达标(下限: 整数) 返回 布尔
        返回 自己.库存 >= 下限

函数 主() 返回 整数
    设 名字 = "茶杯"
    设 货物 = 商品(移动 名字, 5)
    常量 库存 = 货物.库存
    设 件数 = 数量(库存)
    常量 可售 = 件数.达标(5)
    若 可售 且 货物.达标(3)
        输出 货物.名称
    返回 0
"""
        self.assertEqual(self.cmd(CLI,"zh","run",self.src(source))[0],"茶杯\n".encode())
        self.cmd(CLI,"zh","check",self.src(source.replace("输出 货物.名称","输出 名字")),code=1)

    def test_optional_frontend(self):
        import shutil
        sdk=self.root/'sdk'
        sdk.mkdir()
        for file in ROOT.glob('moraine*.py'):
            shutil.copy(file,sdk)
        shutil.copy(ROOT/'moraine',sdk)
        # A project beside the SDK cannot supply the missing frontend.
        fake=self.root/'extensions/zh/frontend.py'
        fake.parent.mkdir(parents=True)
        fake.write_text('raise AssertionError("project plugin executed")')
        cli=sdk/'moraine'
        self.assertIn(b'zh .zh missing',self.cmd(cli,'frontend','list')[0])
        self.assertIn(b'not installed',self.cmd(cli,'zh','check','main.zh',code=1)[1])
        native=self.root/'main.mor'
        native.write_text('export fn answer()->i32 { return 42; }')
        self.cmd(cli,'obj',native,'-o',self.root/'answer.o')
        self.assertIn('绑定文本 bind_text',self.cmd(CLI,'zh','词典','std:mysql')[0].decode())

    def test_native_same_source_and_map(self):
        for name,expected in (("sum.zh",b"55\n"),("branch.zh",b"1\n")):
            original=ROOT/"examples/chinese"/name
            p=self.src(original.read_text())
            self.cmd(CLI,"zh","check",p)
            mor=self.cmd(CLI,"zh","transpile",p)[0]
            self.assertEqual(mor,self.cmd(CLI,"zh","transpile",p)[0])
            self.assertEqual(self.cmd(CLI,"zh","run",p)[0],expected)
            generated=self.root/"generated.mor";generated.write_bytes(mor)
            exe=self.root/"native";self.cmd(CLI,"build",generated,"-o",exe)
            self.assertEqual(self.cmd(exe)[0],expected)
            mapping=json.loads(self.cmd(CLI,"zh","map",p)[0]);self.assertEqual(mapping["version"],1)
            source_lines=p.read_text().splitlines();generated_lines=mor.decode().splitlines()
            for item in mapping["spans"]:
                gr,gc,ge=item["generated"];sr,sc,se=item["source"]
                self.assertTrue(1<=gc<ge<=len(generated_lines[gr-1])+1)
                self.assertTrue(1<=sc<=se<=len(source_lines[sr-1])+1)
            self.assertEqual(p.read_text(),original.read_text())
        p=self.src("函数 主() 返回 整数\n    返回 7\n")
        self.assertEqual(self.cmd(CLI,"zh","run",p,code=7)[0],b"")
        self.assertNotIn(b"import",self.cmd(CLI,"zh","transpile",p)[0])
    def test_inference_and_result_shorthand(self):
        source="""函数 计算(数: 整数) 返回 结果<整数, 字节>
    若 数 < 0
        返回 失败(1u8)
    返回 成功(数 + 1)

函数 主() 返回 整数
    设 标题 = "测试"
    常量 启用 = 真
    设 数量 = -1
    常量 上限 = 4u32
    常量 比例 = 1.5f32
    若 启用 且 上限 == 4u32 且 比例 > 1.0f32
        输出 标题
    令 数量 = 6
    常量 答案 = 计算(数量)
    匹配 答案
        成功 值
            输出 值
        失败 错误
            返回 1
    返回 0
"""
        path=self.src(source)
        self.assertEqual(self.cmd(CLI,"zh","run",path)[0].decode(),"测试\n7\n")
        for bad in ("返回 成功(0)", "设 甲 = 1 + 2", "设 甲 = 计算(1) == 计算(2)",
                    "设 甲 = 1\n    令 甲 = 真", "设 甲 = 1\n    返回 甲.未知()"):
            path=self.src("函数 主() 返回 整数\n    "+bad+"\n    返回 0")
            self.cmd(CLI,"zh","check",path,code=1)

    def test_typo_diagnostics(self):
        source="""函数 查找用户(用户姓名: 整数) 返回 整数
    返回 用户姓明
函数 主() 返回 整数
    设 用户姓氏 = 0
    返回 查找用户(用户姓氏)
"""
        def error(program):
            return self.cmd(CLI,"zh","check",self.src(program),code=1)[1].decode()
        msg=error(source)
        self.assertIn(":2:8: error: E1002 找不到变量「用户姓明」",msg)
        self.assertIn("你是否想使用「用户姓名」",msg)
        self.assertEqual(msg.splitlines()[-1]," "*9+"^"*8)
        msg=error(source.replace("用户姓明","用户姓名").replace("查找用户(用户姓氏)","查找用戶(用户姓氏)"))
        self.assertIn("E1003 找不到函数「查找用戶」",msg)
        self.assertIn("你是否想使用「查找用户」",msg)
        for block in ("    设 用户姓名 = 1\n    设 用户姓氏 = 2\n",
                      "    若 真\n        设 用户姓名 = 1\n",""):
            msg=error("函数 主() 返回 整数\n"+block+"    输出 用户姓明\n    设 用户姓民 = 1\n    返回 0\n")
            self.assertIn("E1002",msg)
            self.assertNotIn("你是否",msg)

    def test_source_errors_and_lexical_limits(self):
        p=self.src("函数 主() 返回 整数\n    设 数量: 整数 = 真\n    返回 数量\n")
        err=self.cmd(CLI,"zh","check",p,code=1)[1].decode()
        self.assertIn(str(p)+":2:16: error: expected i32, found bool",err)
        p=self.src("函数 主() 返回 整数\n    返回 不存在\n")
        err=self.cmd(CLI,"zh","check",p,code=1)[1].decode()
        self.assertIn(":2:8: error:",err);self.assertIn("不存在",err);self.assertNotIn("zh_",err)
        for text in (
            "函数 主() 返回 整数\n  返回 0",
            "函数 主() 返回 整数\n\t返回 0",
            "函数 主() 返回 整数\n    设 总和 = 计算()\n    返回 总和",
            "函数 主() 返回 整数\n    从 i = 1 到 10\n        返回 0",
            "函数 主() 返回 整数\n    输出 \"中文\" 1\n    返回 0",
            "函数 主() 返回 整数\n    返回 0; extern \"C\" fn evil()->i32;",
            "函数 主() 返回 整数\n    返回 io.write_i32(1,1)",
            "函数 主(n: 整数) 返回 整数\n    返回 n",
            "函数 主() 返回 整数\n    常量 数: 整数 = 1\n    数 += 1\n    返回 数",
            "函数 主() 返回 整数\n    若 1\n        返回 1\n    返回 0",
            "函数 主() 返回 整数\n    返回 ０",
            "函数 主() 返回 整数\n    返回 0\n函数 主() 返回 整数\n    返回 0",
            "函数 辅助() 返回 整数\n    输出 1\n    返回 0\n函数 主() 返回 整数\n    返回 辅助()",
        ):
            self.cmd(CLI,"zh","check",self.src(text),code=1)
    def test_encoding_comments_and_explicit_bounds(self):
        p=self.src("函数 主() 返回 整数\n    # 中文，保留全角＝原注释\n    设 甲: 整数 = 2\n    设 zh_e794b2: 整数 = 4\n    令 甲 = 甲 + zh_e794b2\n    输出 甲\n    返回 0\n")
        source=self.cmd(CLI,"zh","transpile",p)[0].decode()
        self.assertIn("// 中文，保留全角＝原注释",source)
        self.assertEqual(self.cmd(CLI,"zh","run",p)[0],b"6\n")
        p=self.src("函数 主() 返回 整数\n    当 真\n        输出 1\n    返回 0\n")
        result=self.cmd(CLI,"zh","run",p,code=125)
        self.assertEqual(result[0],b"");self.assertIn("64 KiB".encode(),result[1])
        p=self.src("函数 主() 返回 整数\n    设 n: 整数 = 0\n    当 真\n        n += 1\n    返回 0\n")
        self.assertIn("超时".encode(),self.cmd(CLI,"zh","run",p,code=124)[1])
        p=self.src("#"+"x"*65536);self.cmd(CLI,"zh","check",p,code=1)
