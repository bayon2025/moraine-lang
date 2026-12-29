"""Deterministic archive bytes, strict offline verification and extraction safety."""
import gzip
import io
import pathlib
import shutil
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import moraine_release as release


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work=pathlib.Path(work.name).resolve()
        self.root=self.work/'source'
        for name in release.REQUIRED:
            path=self.root/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(('VERSION = "0.20"\n' if name=='moraine_version.py' else name+'\n').encode())
        self.one=self.work/'one.tar.gz'
        self.two=self.work/'two.tar.gz'

    def build(self):
        return release.build_release(self.one,self.root)

    def test_repeatable_archive_and_ignored_outputs(self):
        first=self.build()
        (self.root/'dist').mkdir()
        (self.root/'dist/private.tar.gz').write_bytes(b'not source')
        (self.root/'moraine.lock').write_bytes(b'generated')
        (self.root/'examples/unknown.mor').write_bytes(b'unlisted')
        for path in (self.root/'moraine',self.root/'README.md'):
            path.chmod(0o600)
        second=release.build_release(self.two,self.root)
        self.assertEqual(first,second)
        self.assertEqual(self.one.read_bytes(),self.two.read_bytes())
        self.assertEqual(release.verify_release(self.one),first)
        with tarfile.open(self.one,'r:gz') as archive:
            entries=archive.getmembers()
            self.assertEqual([entry.name for entry in entries],sorted(entry.name for entry in entries))
            self.assertEqual(len(entries),len(release.REQUIRED)+1)
            for entry in entries:
                self.assertTrue(entry.isfile())
                self.assertEqual((entry.mtime,entry.uid,entry.gid),(0,0,0))
                self.assertEqual(entry.mode,0o755 if entry.name.endswith('/moraine') else 0o644)

    def altered_tar(self,modify):
        raw=release.decode_gzip(self.one.read_bytes())
        sink=io.BytesIO()
        with tarfile.open(fileobj=io.BytesIO(raw),mode='r:') as source,tarfile.open(fileobj=sink,mode='w',format=tarfile.USTAR_FORMAT) as dest:
            for entry in source:
                data=source.extractfile(entry).read()
                entry,data=modify(entry,data)
                dest.addfile(entry,io.BytesIO(data) if entry.isfile() else None)
        return release.gzip_bytes(sink.getvalue())

    def test_reject_tampering_and_nonregular_members(self):
        self.build()
        def alter_data(entry,data):
            if entry.name.endswith('/README.md'):data=b'x'*len(data)
            return entry,data
        def alter_name(entry,data):
            if entry.name.endswith('/README.md'):entry.name='moraine-0.20/../outside'
            return entry,data
        def alter_link(entry,data):
            if entry.name.endswith('/README.md'):
                entry.type=tarfile.SYMTYPE;entry.linkname='../../outside';entry.size=0
            return entry,data
        def extra(entry,data):
            if entry.name.endswith('/README.md'):entry.name='moraine-0.20/unlisted.txt'
            return entry,data
        def duplicate(entry,data):
            if entry.name.endswith('/README.md'):entry.name='moraine-0.20/BOOT.md'
            return entry,data
        def permission(entry,data):
            if entry.name.endswith('/README.md'):entry.mode=0o777
            return entry,data
        for modify in (alter_data,alter_name,alter_link,extra,duplicate,permission):
            with self.subTest(modify=modify.__name__),self.assertRaises(ValueError):
                release.verify_bytes(self.altered_tar(modify))
        raw=release.decode_gzip(self.one.read_bytes())
        for data in (self.one.read_bytes()+gzip.compress(b'',mtime=0),release.gzip_bytes(raw+b'\0'*512),
                     self.one.read_bytes()[:-1],self.one.read_bytes()+b'x'):
            with self.assertRaises(ValueError):release.verify_bytes(data)

    def test_external_sha_and_three_part_version(self):
        (self.root/'moraine_version.py').write_text('VERSION = "1.0.1"\n')
        expected=self.build()
        self.assertEqual(expected['version'],'1.0.1')
        self.assertEqual(release.verify_release(self.one,expected['sha256'].upper()),expected)
        for digest in ('0'*64,'DEADBEEF'):
            with self.assertRaises(ValueError):release.verify_release(self.one,digest)

    def test_no_source_overwrite_or_symlink_follow(self):
        self.build()
        source=self.root/'README.md'
        expected=source.read_bytes()
        with self.assertRaises(ValueError):release.build_release(source,self.root)
        self.assertEqual(source.read_bytes(),expected)
        outside=self.work/'outside.md';outside.write_bytes(b'external')
        source.unlink();source.symlink_to(outside)
        with self.assertRaises((OSError,ValueError)):release.build_release(self.two,self.root)
        self.assertFalse(self.two.exists())
        self.assertEqual(outside.read_bytes(),b'external')

    def test_file_count_bound_even_for_allowlisted_sources(self):
        self.build()
        with patch.object(release,"MAX_FILES",len(release.REQUIRED)):
            with self.assertRaisesRegex(ValueError,"structural limits"):release.build_release(self.two,self.root)
            with self.assertRaisesRegex(ValueError,"file count limit"):release.verify_release(self.one)
        self.assertFalse(self.two.exists())

    def test_install_and_run_without_source_checkout(self):
        import subprocess
        installer=self.work/'Moraine SDK.pyz'
        sdk=self.work/'Installed SDK'
        release.build_installer(installer)
        def command(*argv,code=0,cwd=self.work):
            result=subprocess.run(argv,cwd=cwd,capture_output=True,timeout=90)
            self.assertEqual(result.returncode,code,result.stderr.decode(errors="replace"))
            self.assertNotIn(b'Traceback',result.stderr)
            return result.stdout
        install=[sys.executable,installer,'--prefix',sdk]
        command(*install)
        command(*install,code=1)
        cli=sdk/'moraine'
        command(cli,'new','中文 项目','--zh')
        app=self.work/'中文 项目'
        command(cli,'new','中文 项目','--zh',code=1)
        self.assertIn('你好，世界！',command(cli,'run',cwd=app).decode())
        source=app/'main.zh'
        source.write_text(source.read_text().replace('你好，世界！','第一次修改'))
        command(cli,'run',cwd=app,code=1)
        self.assertIn('第一次修改',command(cli,'run','--prepare',cwd=app).decode())
        lock=(app/'moraine.lock').read_bytes()
        source.write_text('函数 主() 返回 整数\n    返回 真\n')
        command(cli,'run','--prepare',cwd=app,code=1)
        self.assertEqual((app/'moraine.lock').read_bytes(),lock)
        command(cli,'new','native')
        self.assertEqual(command(cli,'run','--project','native'),b'Moraine SDK ready\n')

    def test_real_repository_release(self):
        # Run against the actual allowlisted release tree, including this test.
        first=release.build_release(self.one,ROOT)
        second=release.build_release(self.two,ROOT)
        self.assertEqual(first,second)
        self.assertEqual(self.one.read_bytes(),self.two.read_bytes())
        self.assertEqual(release.verify_release(self.one),first)


if __name__=='__main__':unittest.main()
