"""Offline local package graph, lock determinism, and trust boundaries."""
import json
import pathlib
import shutil
import sys
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from moraine_packages import read_json,resolve_project


class PackageTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=pathlib.Path(t.name).resolve()/'package'
        shutil.copytree(ROOT/'examples/package-demo',self.root)
        self.manifest=self.root/'moraine.json'
        self.math=self.root/'vendor/math'
        self.offset=self.math/'vendor/offset'

    def graph(self,locked=False):
        return resolve_project(self.manifest,read_json(self.manifest),locked)

    def change(self,manifest,fn):
        config=read_json(manifest)
        fn(config)
        manifest.write_text(json.dumps(config))

    def test_transitive_scope_and_lock(self):
        graph=self.graph()
        self.assertFalse((self.root/'moraine.lock').exists())
        self.assertEqual(graph.import_path(self.root/'main.mor','pkg:math'),self.math/'math.mor')
        self.assertEqual(graph.import_path(self.math/'math.mor','pkg:offset'),self.offset/'offset.mor')
        self.assertEqual(graph.root_for(self.offset/'offset.mor'),self.offset)
        self.assertEqual(graph.root_for(self.root/'vendor/undeclared/source.mor'),None)
        self.assertIsNone(graph.import_path(self.root/'main.mor','local.mor'))
        for owner,spec in ((self.root/'main.mor','pkg:offset'),(self.math/'math.mor','pkg:math'),
                           (self.root/'main.mor','pkg:math/math.mor'),(self.root/'main.mor','pkg:../math')):
            with self.assertRaises(ValueError):graph.import_path(owner,spec)
        for owner,target in ((self.root/'main.mor',self.math/'math.mor'),
                             (self.math/'math.mor',self.root/'main.mor'),
                             (self.math/'math.mor',self.offset/'offset.mor'),
                             (self.root/'main.mor',self.root/'vendor/undeclared/source.mor')):
            with self.assertRaises(ValueError):graph.validate_local(owner,target)
        with self.assertRaisesRegex(ValueError,'missing'):self.graph(True)
        lock=graph.write_lock()
        content=lock.read_bytes()
        self.assertEqual(len(read_json(lock)['packages']),3)
        self.graph(True).write_lock()
        self.assertEqual(lock.read_bytes(),content)
        other=self.root.parent/'relocated'
        shutil.copytree(self.root,other)
        moved=resolve_project(other/'moraine.json',read_json(other/'moraine.json'),True)
        self.assertEqual(moved.write_lock().read_bytes(),content)

    def test_source_and_manifest_changes_stale_lock(self):
        self.graph().write_lock()
        graph=self.graph(True)
        file=self.offset/'offset.mor'
        original=file.read_bytes()
        graph.check_source(file,original)
        file.write_bytes(original+b'\n')
        with self.assertRaisesRegex(ValueError,'changed after'):graph.check_source(file,file.read_bytes())
        with self.assertRaisesRegex(ValueError,'stale'):self.graph(True)
        file.write_bytes(original)
        self.graph(True)
        main=self.root/'main.mor'
        main.write_bytes(main.read_bytes()+b'\n')
        with self.assertRaisesRegex(ValueError,'stale'):self.graph(True)
        self.graph().write_lock()
        self.change(self.manifest,lambda c:c.update(name='new-name'))
        with self.assertRaisesRegex(ValueError,'stale'):self.graph(True)

    def test_reject_path_version_hooks_and_links(self):
        original=self.manifest.read_bytes()
        for value in (
            {'path':'../math','version':'1.0.0'},
            {'path':'vendor/math','version':'^1.0.0'},
            {'path':'vendor/math','version':'2.0.0'},
            {'path':'https://example.invalid/math','version':'1.0.0'},
            {'path':'vendor/math','version':'1.0.0','scripts':['echo']},
        ):
            self.manifest.write_bytes(original)
            self.change(self.manifest,lambda c:c.update(dependencies={'math':value}))
            with self.assertRaises(ValueError):self.graph()
        self.manifest.write_bytes(original)
        self.change(self.math/'moraine.json',lambda c:c.update(scripts=['echo']))
        with self.assertRaises(ValueError):self.graph()
        self.change(self.math/'moraine.json',lambda c:c.pop('scripts'))
        outside=self.root.parent/'outside.mor'
        outside.write_text('pub fn outside() -> i32 { return 1; }')
        (self.math/'link.mor').symlink_to(outside)
        with self.assertRaises((OSError,ValueError)):self.graph()
        (self.math/'link.mor').unlink()
        relocated=self.root.parent/'math'
        self.math.rename(relocated)
        self.math.symlink_to(relocated,target_is_directory=True)
        with self.assertRaises((OSError,ValueError)):self.graph()

    def test_cli_build_run_and_explicit_lock(self):
        def command(*args,code=0):
            result=subprocess.run([sys.executable,str(ROOT/'moraine.py'),'project',*args,'--project',str(self.root)],
                                  capture_output=True,text=True,timeout=20)
            self.assertEqual(result.returncode,code,result.stdout+result.stderr)
            self.assertNotIn('Traceback',result.stderr)
        command('check')
        self.assertFalse((self.root/'moraine.lock').exists())
        command('check','--locked',code=1)
        command('lock')
        lock=(self.root/'moraine.lock').read_bytes()
        command('build','--locked')
        command('run','--locked')
        source=self.offset/'offset.mor'
        source.write_bytes(source.read_bytes()+b'\n')
        command('check','--locked',code=1)
        self.assertEqual((self.root/'moraine.lock').read_bytes(),lock)
        command('check')
        command('lock')
        command('check','--locked')

    def test_strict_manifest_and_lock(self):
        self.graph().write_lock()
        lock=self.root/'moraine.lock'
        original=lock.read_bytes()
        lock.write_text('{"version":1,"version":1}')
        with self.assertRaisesRegex(ValueError,'duplicate'):self.graph(True)
        lock.write_bytes(original)
        target=self.root.parent/'outside.lock'
        target.write_bytes(b'unchanged')
        lock.unlink()
        lock.symlink_to(target)
        with self.assertRaises(ValueError):self.graph().write_lock()
        self.assertEqual(target.read_bytes(),b'unchanged')
        self.manifest.write_text('{"version":1,"name":"bad","entry":"main.mor","dependencies":NaN}')
        with self.assertRaisesRegex(ValueError,'non-finite'):read_json(self.manifest)


if __name__=='__main__':unittest.main()
