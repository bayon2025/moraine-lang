"""Owned text in ordinary Chinese helpers and package APIs, with explicit failure."""
import json
import pathlib
import re
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/'moraine'
HELPER=r'''导入 序列化 "std:jsonwrite"
函数 拼接(值: 借用 文本) 返回 结果<文本, 字节>
    设 引号: 文本 = 尝试 序列化.quote(借用 值)
    设 最终: 文本 = 文本()
    若 !追加文本(最终, "{\"name\":") 或 !追加文本(最终, 借用 引号) 或 !追加文本(最终, "}")
        返回 失败<文本, 字节>(2u8)
    返回 成功<文本, 字节>(移动 最终)
'''
MAIN=r'''函数 主() 返回 整数
    设 名字: 文本 = "中文😀"
    设 包装: 结果<文本, 字节> = 拼接(借用 名字)
    匹配 移动 包装
        成功 正文
            输出 正文
            返回 0
        失败 错误
            返回 1
'''


class ChineseTextHelperTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',r.stderr)
        return r.stdout
    def src(self,text):
        path=self.root/'main.zh';path.write_text(text,encoding='utf-8');return path
    def test_readonly_arguments_and_forward_calls(self):
        explicit=HELPER+MAIN
        short=explicit.replace("quote(借用 值)", "quote(值)").replace("拼接(借用 名字)", "拼接(名字)")
        self.assertEqual(self.cmd(CLI,'zh','transpile',self.src(explicit)),
                         self.cmd(CLI,'zh','transpile',self.src(short)))
        imports,helper=short.split("函数 拼接",1)
        helper,main=helper.split("函数 主",1)
        forward=imports+"函数 主"+main.replace("包装: 结果<文本, 字节>", "包装")+"函数 拼接"+helper
        self.assertEqual(json.loads(self.cmd(CLI,'zh','run',self.src(forward))),{'name':'中文😀'})
        self.cmd(CLI,'zh','check',self.src(short.replace('拼接(名字)','拼接(1)')),code=1)

    def test_inferred_owned_result(self):
        helper=HELPER.replace('引号: 文本 = 尝试','引号 = 尝试')
        named=MAIN.replace('包装: 结果<文本, 字节>', '包装').replace('匹配 移动 包装','匹配 包装')
        direct=named.replace('设 包装 = 拼接(借用 名字)\n    匹配 包装','匹配 拼接(借用 名字)')
        for main in (named,direct):
            self.assertEqual(json.loads(self.cmd(CLI,'zh','run',self.src(helper+main))),{'name':'中文😀'})
        reused=named.replace('    匹配 包装','    匹配 包装\n        成功 值\n            输出 值\n        失败 错因\n            返回 1\n    匹配 包装')
        self.cmd(CLI,'zh','check',self.src(helper+reused),code=1)

    def test_helper_typed_result_and_explicit_append(self):
        self.assertEqual(json.loads(self.cmd(CLI,'zh','run',self.src(HELPER+MAIN))),{'name':'中文😀'})
        source=HELPER+MAIN.replace('中文😀','A\\u0000B\\n中')
        self.assertEqual(json.loads(self.cmd(CLI,'zh','run',self.src(source))),{'name':'A\0B\n中'})
        for source in (
            '函数 主() 返回 整数\n    设 值: 文本 = 文本()\n    若 追加文本(值, 借用 值)\n        返回 0\n    返回 1\n',
            '函数 坏(值: 借用 文本) 返回 布尔\n    返回 追加文本(值, "x")\n函数 主() 返回 整数\n    返回 0\n',
            '函数 主() 返回 整数\n    设 值: 文本 = 文本()\n    设 其他: 整数 = 1\n    若 追加文本(值, 借用 其他)\n        返回 0\n    返回 1\n',
            '函数 坏() 返回 结果<文本, 字节>\n    设 值: 文本 = "隐式"\n    返回 成功<文本, 字节>(移动 值)\n函数 主() 返回 整数\n    返回 0\n',
        ):self.cmd(CLI,'zh','check',self.src(source),code=1)
    def test_byte_prefix_utf8_and_actual_json_roundtrip(self):
        source=r'''函数 主() 返回 整数
    设 目标: 文本 = "A"
    设 缓冲: 字节向量 = 字节向量()
    若 !追加元素(缓冲, 65u8) 或 !追加元素(缓冲, 255u8)
        返回 1
    若 追加文本(目标, 借用 缓冲, 2u32) 或 追加文本(目标, 借用 缓冲, 3u32)
        返回 2
    若 字节数(目标) != 1u32
        返回 3
    若 !追加文本(目标, 借用 缓冲, 1u32)
        返回 4
    输出 目标
    返回 0
'''
        self.assertEqual(self.cmd(CLI,'zh','run',self.src(source)),b'AA\n')
        self.cmd(CLI,'zh','check',self.src(source.replace('借用 缓冲, 2u32','借用 缓冲')),code=1)
        demo=ROOT/'examples/zh-direct-stdlib/json.zh'
        self.assertEqual(json.loads(self.cmd(CLI,'zh','run',demo)),{'名称':'商品','数量':42})
        grammar=json.loads((ROOT/'editors/vscode/syntaxes/moraine-zh.tmLanguage.json').read_text())
        patterns=[re.compile(g['match']) for g in grammar['patterns'] if g.get('name','').startswith('support.function')]
        self.assertTrue(any(g.search("追加文本") for g in patterns))
        self.assertFalse(any(g.search("追加文本值") for g in patterns))

    def test_size_failure_leaves_previous_text_unchanged(self):
        source='''函数 大文本() 返回 布尔
    设 缓冲: 文本 = 文本()
    设 轮次: 整数 = 0
    当 轮次 < 256
        若 !追加文本(缓冲, "'''+('a'*4096)+'''")
            返回 假
        令 轮次 += 1
    若 字节数(缓冲) != 1048576u32
        返回 假
    若 追加文本(缓冲, "x")
        返回 假
    返回 字节数(缓冲) == 1048576u32
函数 主() 返回 整数
    若 大文本()
        返回 0
    返回 1
'''
        self.cmd(CLI,'zh','run',self.src(source))
    def test_pure_chinese_module_returns_owned_text(self):
        lib=self.root/'library';self.cmd(CLI,'project','init','--template','library','--name','texthelper','--project',lib)
        config=lib/'moraine.json';cfg=json.loads(config.read_text());cfg['capabilities']=['heap'];config.write_text(json.dumps(cfg))
        source=lib/'lib.zh';source.write_text('模块\n'+HELPER.replace('函数 拼接','公开 函数 拼接'))
        (lib/'lib.mor').write_bytes(self.cmd(CLI,'zh','transpile',source))
        self.cmd(CLI,'project','lock','--project',lib)
        archive=self.root/'helper.morpkg';self.cmd(CLI,'package','pack','--project',lib,'-o',archive)
        self.cmd(CLI,'package','verify',archive)
        app=self.root/'app';self.cmd(CLI,'project','init','--name','app','--project',app)
        config=app/'moraine.json';cfg=json.loads(config.read_text());cfg['capabilities']=['heap','stdout','stderr']
        cfg['dependencies']={'texthelper':{'path':'vendor/texthelper','version':'0.1.0'}};config.write_text(json.dumps(cfg))
        self.cmd(CLI,'package','install','--project',app,'--alias','texthelper',archive)
        source=app/'main.zh';source.write_text('导入 工具 "pkg:texthelper"\n'+MAIN.replace('拼接(', '工具.拼接('))
        (app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,source))
        self.cmd(CLI,'project','lock','--project',app)
        self.assertEqual(json.loads(self.cmd(CLI,'zh','run','--project',app,'--locked',source)),{'name':'中文😀'})
