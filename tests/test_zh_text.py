"""UTF-8 text literal/owned string output, native equivalence and permission boundary."""
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/"moraine"
class ChineseTextTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr);self.assertNotIn(b"Traceback",r.stderr);return r.stdout,r.stderr
    def src(self,text):
        p=self.root/"文本😀.zh";p.write_text(text,encoding="utf-8");return p
    def test_native_and_chinese_same_output(self):
        expected="你好，世界！\nMoraine，欢迎你 😀\n".encode()
        p=self.src((ROOT/"examples/chinese/hello.zh").read_text())
        self.assertEqual(self.cmd(CLI,"zh","run",p)[0],expected)
        mor=self.cmd(CLI,"zh","transpile",p)[0]
        self.assertEqual(mor,self.cmd(CLI,"zh","transpile",p)[0])
        generated=self.root/"generated.mor";generated.write_bytes(mor)
        exe=self.root/"hello";self.cmd(CLI,"build",generated,"-o",exe)
        self.assertEqual(self.cmd(exe)[0],expected)
        project=self.root/"native";shutil.copytree(ROOT/"examples/mortextout",project)
        self.cmd(CLI,"project","lock","--project",project);self.cmd(CLI,"project","test","--locked","--project",project)
        self.assertEqual(self.cmd(CLI,"project","run","--locked","--project",project)[0],expected)
        report=json.loads(self.cmd(CLI,"project","capabilities","--project",project)[0])
        self.assertEqual(report["required"],["heap","stderr","stdout"])
        config=json.loads((project/"moraine.json").read_text())
        config["capabilities"].remove("heap");(project/"moraine.json").write_text(json.dumps(config))
        self.assertEqual(json.loads(self.cmd(CLI,"project","capabilities","--project",project)[0])["missing"],["heap"])
        self.cmd(CLI,"project","check","--project",project,code=1)
    def test_escapes_nul_shadow_and_literal_spans(self):
        text='函数 主() 返回 整数\n    输出 "全角，：＝ # // \\"引号\\" \\\\ \\uD83D\\uDE00"\n    设 文: 文本 = "A\\u0000"\n    文 += "B\\nC"\n    输出 文\n    若 真\n        设 文: 整数 = 7\n        输出 文\n    输出 文\n    返回 0\n'
        p=self.src(text)
        expected='全角，：＝ # // "引号" \\ 😀\nA\0B\nC\n7\nA\0B\nC\n'.encode()
        self.assertEqual(self.cmd(CLI,"zh","run",p)[0],expected)
        spans=json.loads(self.cmd(CLI,"zh","map",p)[0])["spans"]
        self.assertTrue(any(x["source"][0]==2 and x["source"][1]==8 and x["source"][2]>30 for x in spans))
        p=self.src('函数 主() 返回 整数\n    设 文: 文本 = ""\n    输出 文\n    返回 0\n')
        self.assertEqual(self.cmd(CLI,"zh","run",p)[0],b"\n")
        p=self.src('函数 主() 返回 整数\n    设 文: 文本 = "未输出"\n    返回 0\n')
        self.assertEqual(self.cmd(CLI,"zh","run",p)[0],b"")
        p=self.src('函数 主() 返回 整数\n    输出 "'+"中"*1365+'a"\n    返回 0\n')
        self.assertEqual(len(self.cmd(CLI,"zh","run",p)[0]),4097)
    def test_strict_invalid(self):
        for stmt in ('输出 "bad\\q"','输出 "\\uD800"','输出 "\\u0000"','输出 "unterminated',
                     '输出 “你好”','输出 "x" ; extern "C" fn evil()->i32;',
                     '设 文: 文本 = 1','常量 文: 文本 = "x"',
                     '设 文: 文本 = "x"\n    文 = "y"',
                     '设 文: 文本 = "x"\n    文 += 文',
                     '设 文: 文本 = "x"\n    设 另: 文本 = 文',
                     '输出 "'+"中"*1366+'"'):
            self.cmd(CLI,"zh","check",self.src("函数 主() 返回 整数\n    "+stmt+"\n    返回 0\n"),code=1)
        p=self.src('函数 其他(文: 文本) 返回 整数\n    返回 0\n函数 主() 返回 整数\n    返回 0\n')
        self.cmd(CLI,"zh","check",p,code=1)
    def test_native_chunk_write_bounds_and_nul(self):
        p=self.root/"probe.mor"
        p.write_text('''import io "std:io";
export fn moraine_main(argc:i32)->i32 {
    using data=string_utf8();
    if !str_append(data,"A\\u0000B") {return 1;}
    match io.write_chunk(1,borrow data,4u32) {ok(n) {return 2;} err(e) {if e!=1u8 {return 3;}}}
    match io.write_chunk(12,borrow data,0u32) {ok(n) {return 4;} err(e) {if e!=1u8 {return 5;}}}
    match io.write_chunk(1,borrow data,3u32) {ok(n) {if n!=3u32 {return 6;}} err(e) {return 7;}}
    return io.flush(1);
}
''')
        exe=self.root/"probe";self.cmd(CLI,"build",p,"-o",exe)
        self.assertEqual(self.cmd(exe)[0],b"A\0B")
        if pathlib.Path("/dev/full").exists():
            with open("/dev/full","wb") as sink:
                r=subprocess.run([exe],stdout=sink,stderr=subprocess.PIPE,timeout=30)
            self.assertNotEqual(r.returncode,0)
