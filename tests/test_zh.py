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
            "函数 主() 返回 整数\n    设 总和 = 0\n    返回 总和",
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
