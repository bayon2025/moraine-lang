"""Explicit safe refreshing of already-locked Chinese application sources."""
import fcntl
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from moraine_frontends import load
moraine_zh = load("zh")

ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/'moraine'


class PrepareTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup)
        self.root=pathlib.Path(td.name).resolve();self.app=self.root/'app'
        self.cmd(CLI,'project','init','--name','demo','--project',self.app)
        self.config=self.app/'moraine.json'
        self.config.write_text(json.dumps({'version':1,'name':'demo','entry':'main.mor','capabilities':['stdout','stderr']}))
        self.source=self.app/'main.zh';self.native=self.app/'main.mor';self.lock=self.app/'moraine.lock'
        self.source.write_text('函数 主() 返回 整数\n    输出 21\n    返回 0\n')
        self.native.write_bytes(self.cmd(CLI,'zh','lower','--project',self.app,self.source).stdout)
        self.cmd(CLI,'project','lock','--project',self.app)
        self.native.chmod(0o640);self.lock.chmod(0o600)

    def cmd(self,*args,code=0):
        proc=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=30)
        self.assertEqual(proc.returncode,code,proc.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',proc.stderr)
        return proc

    def prepare(self,code=0):
        return self.cmd(CLI,'zh','prepare','--project',self.app,'--locked',self.source,code=code)

    def snapshot(self):
        return {str(p.relative_to(self.app)):(p.read_bytes(),p.stat().st_mode&0o777) for p in self.app.rglob('*') if p.is_file()}

    def test_chinese_debug_line_table(self):
        self.source.write_text('函数 翻倍(数字: 整数) 返回 整数\n    设 合计: 整数 = 数字 * 2\n'
                               '    返回 合计\n\n函数 主() 返回 整数\n    输出 翻倍(21)\n    返回 0\n')
        build=[CLI,"project","build","--project",self.app,"--debug-frontend","zh"]
        self.cmd(*build,code=2)
        self.assertIn("zh prepare",self.cmd(*build,"--locked",code=1).stderr.decode())
        self.prepare()
        exe=pathlib.Path(self.cmd(*build,"--locked").stdout.decode().strip())
        self.assertEqual(self.cmd(exe).stdout,b'42\n')
        if sys.platform=="darwin":
            lines=self.cmd("dwarfdump","--debug-line",str(exe)+".debug").stdout
        else:
            lines=self.cmd("readelf","--debug-dump=decodedline",exe).stdout
        self.assertIn(b"main.zh",lines)
        self.source.unlink()
        self.source.symlink_to(self.native)
        self.cmd(*build,"--locked",code=1)

    def test_refresh_run_and_noop(self):
        self.source.write_text(self.source.read_text().replace('21','42'))
        self.cmd(CLI,'zh','run','--project',self.app,'--locked',self.source,code=1)
        old=self.snapshot();self.prepare();new=self.snapshot()
        self.assertEqual(set(old),set(new))
        self.assertEqual(set(k for k in old if old[k]!=new[k]),{'main.mor','moraine.lock'})
        self.assertEqual(self.native.stat().st_mode&0o777,0o640);self.assertEqual(self.lock.stat().st_mode&0o777,0o600)
        self.assertFalse((self.app/'.moraine').exists())
        self.assertEqual(self.cmd(CLI,'zh','run','--project',self.app,'--locked',self.source).stdout,b'42\n')
        inode=(self.native.stat().st_ino,self.lock.stat().st_ino);self.assertIn('已是最新'.encode(),self.prepare().stdout)
        self.assertEqual(self.snapshot(),new);self.assertEqual(inode,(self.native.stat().st_ino,self.lock.stat().st_ino))

    def test_rejected_errors_do_not_modify_locked_files(self):
        for source in (
            '函数 主() 返回 整数\n    返回 真\n',
            '函数 主() 返回 整数\n    若 1\n        返回 1\n    返回 0\n',
            '导入 网络 "std:net"\n函数 主() 返回 整数\n    返回 网络.listen(0)\n',
            '模块\n公开 函数 测试() 返回 整数\n    返回 42\n',
        ):
            with self.subTest(source=source):
                self.source.write_text(source);before=self.snapshot()
                result=self.prepare(code=1);self.assertEqual(before,self.snapshot())
                if '返回 真' in source:self.assertIn(b':2:5: error:',result.stderr)
        self.source.write_text('函数 主() 返回 整数\n    输出 42\n    返回 0\n')
        before=self.snapshot()
        self.cmd(CLI,'zh','prepare','--project',self.app,self.source,code=1)
        self.cmd(CLI,'zh','prepare',self.source,code=1)
        self.assertEqual(before,self.snapshot())
        other=self.app/'different.zh';other.write_bytes(self.source.read_bytes())
        before=self.snapshot()
        self.cmd(CLI,'zh','prepare','--project',self.app,'--locked',other,code=1);self.assertEqual(before,self.snapshot())

    def test_stale_or_tampered_and_concurrent_refusal(self):
        self.native.write_bytes(self.native.read_bytes()+b'\n// manual native edit\n')
        self.source.write_text(self.source.read_text().replace('21','42'));before=self.snapshot()
        self.prepare(code=1);self.assertEqual(before,self.snapshot())
        self.cmd(CLI,'project','lock','--project',self.app)
        before=self.snapshot()
        fd=moraine_zh.os.open(self.app,moraine_zh.os.O_RDONLY|moraine_zh.os.O_DIRECTORY)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.assertIn('已有中文 prepare'.encode(),self.prepare(code=1).stderr)
        finally:moraine_zh.os.close(fd)
        self.assertEqual(before,self.snapshot())
        self.lock.unlink();before=self.snapshot();self.prepare(code=1);self.assertEqual(before,self.snapshot())
        self.cmd(CLI,'project','lock','--project',self.app)
        self.lock.unlink();outside=self.root/'outside.lock';outside.write_text('do not modify')
        self.lock.symlink_to(outside)
        self.prepare(code=1);self.assertEqual(outside.read_text(),'do not modify');self.assertTrue(self.lock.is_symlink())

    def test_real_archive_dependency_unchanged_and_tamper_refused(self):
        fixture=ROOT/'examples/zh-package-demo'
        consumer=self.root/'consumer';provider=self.root/'petmath'
        shutil.copytree(fixture/'app',consumer);shutil.copytree(fixture/'petmath',provider)
        archive=self.root/'petmath.morpkg';src=consumer/'main.zh';entry=consumer/'main.mor'
        self.cmd(CLI,'package','pack','--project',provider,'-o',archive)
        entry.write_bytes(self.cmd(CLI,'zh','lower','--project',consumer,src).stdout)
        self.cmd(CLI,'package','install','--project',consumer,'--alias','petmath',archive)
        self.cmd(CLI,'project','lock','--project',consumer)
        src.write_text(src.read_text().replace('能量: 整数 = 10','能量: 整数 = 20'))
        dep_snapshot={p:p.read_bytes() for p in (consumer/'vendor').rglob('*') if p.is_file()}
        self.cmd(CLI,'zh','prepare','--project',consumer,'--locked',src)
        self.assertTrue(self.cmd(CLI,'zh','run','--project',consumer,'--locked',src).stdout.endswith(b'45\n'))
        self.assertEqual(dep_snapshot,{p:p.read_bytes() for p in dep_snapshot})
        pkg=next(p for p in dep_snapshot if p.suffix=='.mor')
        pkg.write_bytes(pkg.read_bytes()+b'\n// tamper\n')
        src.write_text(src.read_text().replace('20','30'));old_entry=entry.read_bytes();old_lock=(consumer/'moraine.lock').read_bytes()
        self.cmd(CLI,'zh','prepare','--project',consumer,'--locked',src,code=1)
        self.assertEqual(entry.read_bytes(),old_entry);self.assertEqual((consumer/'moraine.lock').read_bytes(),old_lock)

    def test_second_replace_failure_rolls_back_old_entry(self):
        self.source.write_text(self.source.read_text().replace('21','63'));before=self.snapshot()
        root,cfg=moraine_zh.load_project(self.app)
        data=self.source.read_bytes();source=data.decode('utf-8');out=moraine_zh.Frontend(source,{}).compile()
        actual=moraine_zh.os.replace
        def fail_lock(src,dst,**kwargs):
            if src=='new.lock':raise PermissionError("injected lock write failure")
            return actual(src,dst,**kwargs)
        with patch.object(moraine_zh.os,'replace',side_effect=fail_lock):
            with self.assertRaises(PermissionError):
                moraine_zh.prepare_locked(root,cfg,pathlib.Path('main.zh'),data,out,ROOT/'moraine.py',self.source,source)
        self.assertEqual(before,self.snapshot())
        self.assertFalse(any(p.name.startswith('.moraine-zh-prepare-') for p in self.app.iterdir()))
        self.prepare()
        self.assertEqual(self.cmd(CLI,'zh','run','--project',self.app,'--locked',self.source).stdout,b'63\n')
