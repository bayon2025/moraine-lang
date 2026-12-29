"""Pinned ordinary package archives from an explicit Chinese project, no implicit mutation."""
import hashlib
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/"moraine"
class ChinesePackageTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
        fixture=ROOT/"examples/zh-package-demo"
        self.app=self.root/"app";self.lib=self.root/"petmath"
        shutil.copytree(fixture/"app",self.app);shutil.copytree(fixture/"petmath",self.lib)
        self.zh=self.app/"main.zh";self.entry=self.app/"main.mor";self.archive=self.root/"petmath.morpkg"
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr);self.assertNotIn(b"Traceback",r.stderr);return r.stdout,r.stderr
    def zhcmd(self,action,code=0):
        return self.cmd(CLI,"zh",action,"--project",self.app,"--locked",self.zh,code=code)
    def setup_project(self,managed=False):
        self.cmd(CLI,"package","pack","--project",self.lib,"-o",self.archive)
        self.entry.write_bytes(self.cmd(CLI,"zh","lower","--project",self.app,self.zh)[0])
        if managed:
            cache=self.root/"cache"
            self.cmd(CLI,"package","cache-add","--cache",cache,self.archive)
            self.cmd(CLI,"package","resolve","--project",self.app,"--cache",cache)
        else:self.cmd(CLI,"package","install","--project",self.app,"--alias","petmath",self.archive)
        self.cmd(CLI,"project","lock","--project",self.app)
    def snapshot(self):
        return {str(p.relative_to(self.app)):hashlib.sha256(p.read_bytes()).hexdigest() for p in self.app.rglob("*") if p.is_file()}
    def test_chinese_module_author_and_independent_package_consumer(self):
        module=self.root/'pricing';self.cmd(CLI,"project","init","--template","library","--name","pricing","--project",module)
        zh=module/'lib.zh';source='模块 # 复用业务逻辑\n公开 函数 合计(数量: 整数, 单价: 整数) 返回 整数\n    返回 内部(数量, 单价)\n函数 内部(甲: 整数, 乙: 整数) 返回 整数\n    返回 甲 * 乙\n';zh.write_text(source,encoding="utf-8")
        self.cmd(CLI,"zh","check",zh);mor=self.cmd(CLI,"zh","transpile",zh)[0]
        self.assertEqual(self.cmd(CLI,"zh","transpile",zh)[0],mor)
        self.assertIn(b'pub fn zh_'+"合计".encode().hex().encode(),mor)
        self.assertIn(b'fn zh_'+"内部".encode().hex().encode(),mor)
        self.assertNotIn(b'pub fn zh_'+"内部".encode().hex().encode(),mor)
        self.assertNotIn(b'import',mor);self.assertEqual(json.loads(self.cmd(CLI,"zh","map",zh)[0])["version"],1)
        self.assertIn("不能直接运行模块".encode(),self.cmd(CLI,"zh","run",zh,code=1)[1])
        (module/'lib.mor').write_bytes(mor);self.cmd(CLI,"project","lock","--project",module)
        archive=self.root/'pricing.morpkg';self.cmd(CLI,"package","pack","--project",module,"-o",archive)
        self.cmd(CLI,"package","verify",archive)
        consumer=self.root/'client';self.cmd(CLI,"project","init","--template","app","--name","client","--project",consumer)
        config_path=consumer/'moraine.json';config=json.loads(config_path.read_text());config['dependencies']={'pricing':{'path':'vendor/pricing','version':'0.1.0'}};config['capabilities']=['stdout','stderr'];config_path.write_text(json.dumps(config))
        self.cmd(CLI,"package","install","--project",consumer,"--alias","pricing",archive)
        app=consumer/'main.zh';app.write_text('导入 定价 "pkg:pricing"\n函数 主() 返回 整数\n    常量 费用 = 定价.合计(6, 7)\n    输出 费用\n    返回 0\n')
        generated=consumer/'main.mor';generated.write_bytes(self.cmd(CLI,"zh","lower","--project",consumer,app)[0]);self.cmd(CLI,"project","lock","--project",consumer)
        self.assertEqual(self.cmd(CLI,"zh","run","--project",consumer,"--locked",app)[0],b'42\n')
        self.assertEqual(self.cmd(CLI,"project","run","--project",consumer,"--locked")[0],b'42\n')
        lock=consumer/'moraine.lock';lock_before=lock.read_bytes();original=app.read_text()
        from moraine_lsp import Server,position
        server=Server(None)
        server.initialize({'rootUri':consumer.as_uri()})
        server.documents[app]={'text':original,'version':1};server.uris[app]=app.as_uri()
        args={'textDocument':{'uri':app.as_uri()},'position':position(original,original.index('合计'))}
        options=server.language('textDocument/completion',args)
        self.assertEqual([item['label'] for item in options],['合计'])
        target=server.language('textDocument/definition',args)
        vendor=consumer/'vendor/pricing/lib.mor'
        self.assertEqual(target['uri'],vendor.as_uri())
        server.documents[vendor]={'text':vendor.read_text(),'version':1};server.uris[vendor]=vendor.as_uri()
        server.documents.pop(app)
        refs=server.refactor('textDocument/references',{'textDocument':{'uri':vendor.as_uri()},
            'position':target['range']['start'],'context':{'includeDeclaration':False}})
        self.assertEqual([r['uri'] for r in refs],[app.as_uri()])
        self.assertEqual(refs[0]['range']['start'],args['position'])
        # The syntax layer can lower a Chinese name before packages are installed;
        # only the ordinary locked compiler may resolve it. Neither private nor missing APIs can be called.
        for forbidden in ('内部','不存在'):
            app.write_text(original.replace('合计',forbidden));err=self.cmd(CLI,"zh","diagnose","--project",consumer,"--locked",app,code=1)[1].decode();self.assertIn(forbidden,err)
        app.write_text(original.replace('6, 7','真, 7'));err=self.cmd(CLI,"zh","diagnose","--project",consumer,"--locked",app,code=1)[1].decode();self.assertIn('expected i32, found bool',err)
        app.write_text(original);self.assertEqual(lock.read_bytes(),lock_before);self.assertEqual(zh.read_text(),source)

    def test_chinese_module_explicit_boundaries(self):
        p=self.root/'module.zh'
        cases=('模块\n函数 私有() 返回 整数\n    返回 0\n',
            '模块\n公开 函数 主() 返回 整数\n    返回 0\n',
            '模块\n公开 函数 total() 返回 整数\n    返回 0\n',
            '模块\n公开 函数 输出值() 返回 整数\n    输出 1\n    返回 0\n',
            '模块\n导入 外部 "pkg:unknown"\n公开 函数 分值() 返回 整数\n    返回 0\n',
            '公开 函数 合计() 返回 整数\n    返回 1\n函数 主() 返回 整数\n    返回 0\n')
        for source in cases:
            with self.subTest(source=source):
                p.write_text(source);self.cmd(CLI,"zh","check",p,code=1)
        p.write_text('模块\n公开 函数 合计() 返回 整数\n    返回 真\n')
        error=self.cmd(CLI,"zh","check",p,code=1)[1].decode();self.assertIn(':3:5: error: expected i32, found bool',error)

    def test_real_archive_and_readonly_run(self):
        self.setup_project()
        before=self.snapshot()
        expected="你好😀é👩‍💻\n25\n".encode()
        self.assertEqual(self.zhcmd("run")[0],expected)
        self.assertEqual(self.zhcmd("transpile")[0],self.entry.read_bytes())
        self.assertEqual(self.zhcmd("check")[0],b"")
        self.assertEqual(json.loads(self.zhcmd("map")[0])["version"],1)
        self.assertEqual(self.snapshot(),before)
        self.assertFalse((self.app/".moraine").exists())
        # Same locked dependency/source through ordinary native CLI.
        self.assertEqual(self.cmd(CLI,"project","run","--locked","--project",self.app)[0],expected)
    def test_stale_missing_tamper_and_draft_recovery(self):
        self.setup_project()
        lock=self.app/"moraine.lock";lockbytes=lock.read_bytes();entry=self.entry.read_bytes();zh=self.zh.read_text()
        self.cmd(CLI,"zh","run","--project",self.app,self.zh,code=1)
        self.zh.write_text(zh.replace("能量: 整数 = 10","能量: 整数 = 20"))
        self.zhcmd("diagnose")
        self.assertIn("已锁入口不一致".encode(),self.zhcmd("run",code=1)[1])
        self.assertEqual(lock.read_bytes(),lockbytes);self.assertEqual(self.entry.read_bytes(),entry)
        # Type errors from edited Chinese draft map to correct token and never build.
        self.zh.write_text(zh.replace("score(能量)","score(真)"))
        err=self.zhcmd("diagnose",code=1)[1].decode()
        self.assertIn(":6:17: error: expected i32, found bool",err)
        self.zh.write_text(zh)
        lock.unlink();self.assertIn(b"missing or invalid moraine.lock",self.zhcmd("run",code=1)[1])
        self.assertFalse(lock.exists());lock.write_bytes(lockbytes)
        module=self.app/"vendor/petmath/math.mor";data=module.read_bytes()
        module.write_bytes(data+b"\n// tamper\n")
        self.assertIn(b"installed package checksum mismatch",self.zhcmd("run",code=1)[1])
        self.assertEqual(lock.read_bytes(),lockbytes);module.write_bytes(data)
        saved=module.with_suffix(".save");module.rename(saved)
        self.zhcmd("run",code=1);saved.rename(module)
        self.assertEqual(self.zhcmd("run")[0],"你好😀é👩‍💻\n25\n".encode())
    def test_capability_and_import_boundary(self):
        # Real package requiring an unauthorized file capability: normal project lock refuses.
        (self.lib/"math.mor").write_text('import io "std:io"; pub fn score(n:i32)->i32 {return io.open_file_arg(n);}')
        self.cmd(CLI,"package","pack","--project",self.lib,"-o",self.archive)
        self.entry.write_bytes(self.cmd(CLI,"zh","lower","--project",self.app,self.zh)[0])
        self.cmd(CLI,"package","install","--project",self.app,"--alias","petmath",self.archive)
        self.assertIn(b"missing capabilities",self.cmd(CLI,"project","lock","--project",self.app,code=1)[1])
        self.assertFalse((self.app/"moraine.lock").exists())
        original=self.zh.read_text()
        for text in (original.replace('pkg:petmath','../petmath/math.mor'),original.replace('pkg:petmath','https://example.test/a'),original.replace('pkg:petmath','pkg:missing'),original.replace('数学.score','io.write_i32')):
            self.zh.write_text(text);self.cmd(CLI,"zh","lower","--project",self.app,self.zh,code=1)
        self.zh.write_text(original)
        self.cmd(CLI,"zh","check",self.zh,code=1)
        config=json.loads((self.app/"moraine.json").read_text());config["capabilities"].append("file.read")
        (self.app/"moraine.json").write_text(json.dumps(config))
        self.assertIn("只允许".encode(),self.cmd(CLI,"zh","lower","--project",self.app,self.zh,code=1)[1])
    def test_locked_draft_cannot_add_package_effect(self):
        # A locked project may declare dormant dependencies. Turning on an imported
        # effect in an unsaved draft must still fail actual capability enforcement.
        (self.lib/"math.mor").write_text('import io "std:io"; pub fn score(n:i32)->i32 {return io.open_file_arg(n);}')
        original=self.zh.read_text()
        self.zh.write_text('函数 主() 返回 整数\n    输出 1\n    返回 0\n')
        self.setup_project()
        before=self.snapshot()
        self.zh.write_text(original)
        self.assertIn(b"missing capabilities",self.zhcmd("diagnose",code=1)[1])
        after=self.snapshot()
        self.assertEqual({k:v for k,v in before.items() if k!="main.zh"},{k:v for k,v in after.items() if k!="main.zh"})
        self.assertFalse((self.app/".moraine").exists())

    def test_cache_resolved_archive_and_version_policy(self):
        self.setup_project(managed=True)
        self.assertEqual(self.zhcmd("run")[0],"你好😀é👩‍💻\n25\n".encode())
        manifest=self.app/"moraine.json";config=json.loads(manifest.read_text())
        config["dependencies"]["petmath"]["version"]="^1.0.0"
        manifest.write_text(json.dumps(config))
        self.assertIn("精确版本".encode(),self.zhcmd("check",code=1)[1])
