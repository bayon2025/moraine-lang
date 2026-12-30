"""Direct Chinese standard imports, no new native effects or package permissions."""
import http.client
import json
import pathlib
import re
import selectors
import sqlite3
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine';EXAMPLE=ROOT/'examples/zh-direct-stdlib'


class ChineseStdlibTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()

    def cmd(self,*args,code=0,cwd=None):
        result=subprocess.run(list(map(str,args)),cwd=cwd or self.root,capture_output=True,timeout=60)
        self.assertEqual(result.returncode,code,result.stderr.decode(errors='replace'))
        self.assertNotIn(b'Traceback',result.stderr)
        return result

    def src(self,text):
        path=self.root/'main.zh';path.write_text(text,encoding='utf-8');return path

    def project(self,name,source,caps):
        app=self.root/name
        self.cmd(CLI,'project','init','--name',name,'--project',app)
        app.chmod(0o700)
        path=app/'main.zh';path.write_text(source,encoding='utf-8')
        config=app/'moraine.json'
        config.write_text(json.dumps({'version':1,'name':name,'entry':'main.mor','capabilities':caps}))
        entry=app/'main.mor';entry.write_bytes(self.cmd(CLI,'zh','lower','--project',app,path).stdout)
        self.cmd(CLI,'project','lock','--project',app)
        return app,path

    def test_codec_literal_and_pure_library(self):
        self.cmd(CLI,'zh','run',EXAMPLE/'codec.zh')
        source='''导入 核心 "std:core"
函数 主() 返回 整数
    若 核心.is_byte(255u64) 且 !核心.is_byte(256u64)
        返回 0
    返回 1
'''
        self.cmd(CLI,'zh','run',self.src(source))
        module='''模块
导入 核心 "std:core"
公开 函数 可用(数: 无符号长整数) 返回 布尔
    返回 核心.is_byte(数)
'''
        self.cmd(CLI,'zh','check',self.src(module))
        source='''导入 文本库 "std:utf8"
函数 主() 返回 整数
    常量 字段: 字节串 = "中文😀"
    匹配 文本库.count(切片(字段), 10u32)
        成功 数量
            若 数量 == 3u32
                返回 0
            返回 1
        失败 错误
            返回 2
'''
        # count needs borrow [u8], not a by-value slice; direct mismatched types remain errors.
        self.cmd(CLI,'zh','check',self.src(source),code=1)
        source=r'''导入 解析 "std:json"
函数 主() 返回 整数
    设 对象: 文本 = "{\"name\":\"中文😀\",\"id\":42}"
    常量 字段: 字节串 = "id"
    常量 位置: 无符号整数 = 解析.member(借用 对象, 0u32, 字节数(对象), 切片(字段))
    匹配 解析.integer_i64(借用 对象, 位置, 字节数(对象))
        成功 数字
            若 数字 == 42i64
                返回 0
            返回 1
        失败 错误
            返回 2
'''
        self.cmd(CLI,'zh','run',self.src(source))
        # Byte strings preserve exact UTF-8 even though this version's JSON member
        # lookup itself deliberately accepts ASCII keys only.
        source='函数 主() 返回 整数\n    常量 字段: 字节串 = "中文😀"\n    返回 0\n'
        native=self.cmd(CLI,'zh','transpile',self.src(source)).stdout
        self.assertIn(b'[u8;10]',native)
        self.assertIn(('['+','.join(str(b)+'u8' for b in '中文😀'.encode())+']').encode(),native)
        for source in (
            '函数 主() 返回 整数\n    设 值: 文本 = "x"\n    返回 借用 可变 值\n',
            '函数 主() 返回 整数\n    设 值: 向量<文本> = 向量<文本>()\n    返回 借用 可变 值\n',
            '函数 主() 返回 整数\n    设 值: 字节串 = "x"\n    返回 0\n',
            '函数 主() 返回 整数\n    常量 值: 字节串 = ""\n    返回 0\n',
            '函数 主() 返回 整数\n    常量 值: 字节串 = "'+'中'*86+'"\n    返回 0\n',
            '函数 主() 返回 整数\n    常量 值: 整数 = 1\n    返回 切片(值)\n',
            '导入 编码 "std:bytes"\n函数 主() 返回 整数\n    设 值: 字节向量 = 字节向量()\n    设 数量: 结果<无符号整数, 字节> = 编码.hex_encode(借用 值, 0u32, 借用 可变 值)\n    返回 0\n',
        ):
            with self.subTest(source=source):self.cmd(CLI,'zh','check',self.src(source),code=1)

    def test_stdlib_and_capability_boundaries(self):
        for spec in ('std:sqlite','std:time','std:io','std:fs','std:cli','std:unknown','../foo.mor','https://example.invalid/x'):
            text=f'导入 外部 "{spec}"\n函数 主() 返回 整数\n    返回 0\n'
            self.cmd(CLI,'zh','check',self.src(text),code=1)
        for spec in ('std:sqlite','std:time','std:net'):
            self.cmd(CLI,'zh','check',self.src(f'模块\n导入 外部 "{spec}"\n公开 函数 查询() 返回 整数\n    返回 0\n'),code=1)
        self.cmd(CLI,'zh','check',self.src('导入 甲 "std:core"\n导入 乙 "std:core"\n函数 主() 返回 整数\n    返回 0\n'),code=1)
        app,path=self.project('noeffects','函数 主() 返回 整数\n    返回 0\n',[])
        before={p:p.read_bytes() for p in (app/'moraine.json',app/'moraine.lock',app/'main.mor')}
        path.write_text('导入 网络 "std:net"\n函数 主() 返回 整数\n    返回 网络.listen(0)\n')
        result=self.cmd(CLI,'zh','diagnose','--project',app,'--locked',path,code=1)
        self.assertIn(b'missing capabilities: net.loopback',result.stderr)
        self.assertEqual(before,{p:p.read_bytes() for p in before})
        self.assertFalse((app/'.moraine').exists())
        app,path=self.project('timer','导入 时间 "std:time"\n函数 主() 返回 整数\n    匹配 时间.monotonic_ms()\n        成功 数值\n            返回 0\n        失败 错误\n            返回 1\n',['clock.read'])
        self.cmd(CLI,'zh','run','--project',app,'--locked',path)
        grammar=json.loads((ROOT/'editors/vscode/syntaxes/moraine-zh.tmLanguage.json').read_text())
        patterns=[re.compile(g['match']) for g in grammar['patterns'] if g.get('name','').startswith(('storage.type','support.function'))]
        for keyword in ('可变','字节串','切片'):
            self.assertTrue(any(g.search(keyword) for g in patterns))
            self.assertFalse(any(g.search(keyword+'值') for g in patterns))

    def test_sqlite_real_persistence_and_no_implicit_writes(self):
        app,path=self.project('directdb',(EXAMPLE/'sqlite.zh').read_text(),['heap','db.local'])
        before=path.read_bytes();lock=(app/'moraine.lock').read_bytes()
        self.cmd(CLI,'zh','run','--project',app,'--locked',path)
        self.assertFalse((app/'direct.db').exists())
        self.assertFalse((app/'.moraine').exists())
        self.cmd(CLI,'project','build','--project',app,'--locked')
        self.cmd(app/'.moraine/directdb',cwd=app);self.cmd(app/'.moraine/directdb',cwd=app)
        with sqlite3.connect(app/'direct.db') as db:
            self.assertEqual(db.execute('select id,title from records').fetchall(),[(9223372036854775807,'中文记录')])
        self.assertEqual((app/'direct.db').stat().st_mode & 0o777,0o600)
        self.assertEqual(path.read_bytes(),before);self.assertEqual((app/'moraine.lock').read_bytes(),lock)

    def test_http_real_loopback_and_explicit_serve(self):
        source=(EXAMPLE/'http.zh').read_text().replace("    设 监听:", """    若 协议.状态类别(99) != 0 或 协议.状态类别(600) != 0 或 协议.状态类别(503) != 5
        返回 10
    若 !协议.响应成功(201) 或 协议.响应成功(300)
        返回 11
    设 监听:""")
        app,path=self.project('directhttp',source,['heap','stdout','stderr','net.loopback'])
        args=[CLI,'zh','run','--project',app,'--locked',path]
        self.assertIn(b'--serve',self.cmd(*args,code=1).stderr)
        self.cmd(CLI,'project','build','--project',app,'--locked')
        # Native binary handles exactly 1 request. Test bounded Chinese runner as well.
        for method,route,body,expected,use_runner in (
            ('GET','/health',None,200,True),('GET','/health?x=1',None,200,False),
            ('GET','/wrong',None,404,False),('POST','/health','{}',405,False),
            ('GET','/health?x=1&x=2',None,400,False)):
            with self.subTest(method=method,route=route):
                command=[*map(str,args),'--serve'] if use_runner else [str(app/'.moraine/directhttp')]
                process=subprocess.Popen(command,cwd=app,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
                try:
                    with selectors.DefaultSelector() as waiter:
                        waiter.register(process.stdout,selectors.EVENT_READ)
                        self.assertTrue(waiter.select(timeout=20),'no listening port')
                    port=int(process.stdout.readline())
                    client=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
                    try:
                        client.request(method,route,body,{'Content-Type':'application/json'} if body else {})
                        response=client.getresponse();data=response.read()
                        self.assertEqual(response.status,expected)
                        if expected==200:self.assertEqual(json.loads(data),{'status':'中文接口正常'})
                        if expected==405:self.assertEqual(response.getheader('Allow'),'GET')
                    finally:client.close()
                    out,err=process.communicate(timeout=10)
                    self.assertEqual(process.returncode,0,(out,err))
                finally:
                    if process.poll() is None:process.terminate();process.wait(timeout=10)
                    process.stdout.close();process.stderr.close()
