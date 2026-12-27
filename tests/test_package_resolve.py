"""Actual independently authored archives, deterministic cache resolver and locked rebuilds."""
import hashlib
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest
import sys

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'
sys.path.insert(0,str(ROOT))
from moraine_packages import satisfies,version_range


def write(path,data):
    path.write_text(json.dumps(data,sort_keys=True,separators=(',',':'))+'\n')


class ResolverTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=pathlib.Path(tmp.name).resolve();self.cache=self.root/'cache'
        self.demo=self.root/'demo';shutil.copytree(ROOT/'examples/package-resolver-demo',self.demo)
        self.app=self.demo/'app'
        self.archives={}
    def cli(self,*args,code=0):
        proc=subprocess.run([str(CLI),*map(str,args)],capture_output=True,text=True,timeout=30)
        self.assertEqual(proc.returncode,code,(args,proc.stderr));self.assertNotIn('Traceback',proc.stderr)
        return proc.stdout if code==0 else proc.stderr
    def pack(self,path,label):
        archive=self.root/(label+'.morpkg');self.cli('package','pack','--project',path,'-o',archive)
        self.archives[label]=archive;return archive
    def add(self,*archives,code=0):
        return self.cli('package','cache-add','--cache',self.cache,*archives,code=code)
    def resolve(self,app=None,update=False,code=0):
        return self.cli('package','resolve','--project',app or self.app,'--cache',self.cache,
                        *(['--update'] if update else []),code=code)
    def run_app(self,app=None):
        return self.cli('project','run','--locked','--project',app or self.app)
    def lock(self,app=None):
        self.cli('project','lock','--project',app or self.app)
    def test_numeric_version_rules(self):
        for actual,want,expected in [('1.99.9','^1.2.3',True),('2.0.0','^1.2.3',False),
             ('1.2.2','^1.2.3',False),('0.2.9','^0.2.3',True),('0.3.0','^0.2.3',False),
             ('0.0.3','^0.0.3',True),('0.0.4','^0.0.3',False),('1.10.0','>=1.2.0 <2.0.0',True),
             ('2.0.0','>=1.2.0 <2.0.0',False),('1.2.3','1.2.3',True),('1.2.4','1.2.3',False)]:
            self.assertEqual(satisfies(actual,want),expected)
        for bad in ('1.2','~1.2.3','1.2.3-rc1','1.2.3+build','*','01.0.0','>=2.0.0 <1.0.0',
                    '>=1.0.0 <=2.0.0','1.0.0 || 2.0.0','^0.0'):
            with self.assertRaises(ValueError):version_range(bad)
    def test_two_projects_shared_cache_locked_update_rebuild(self):
        one=self.pack(self.demo/'number-1','one');two=self.pack(self.demo/'number-2','two')
        self.add(one);self.assertEqual(json.loads(self.add(one))['added'],0)
        self.resolve();self.lock();old=(self.app/'moraine.lock').read_bytes()
        self.assertEqual(self.run_app(),'value=42\n')
        self.add(two);self.assertEqual(len(json.loads(self.cli('package','cache-list','--cache',self.cache))['archives']),2)
        self.assertEqual(json.loads(self.resolve())['status'],'locked');self.assertEqual(self.run_app(),'value=42\n')
        # Two independent projects use the shared cache; neither needs author directories.
        fresh=self.root/'fresh';shutil.copytree(ROOT/'examples/package-resolver-demo/app',fresh)
        shutil.rmtree(self.demo/'number-1');shutil.rmtree(self.demo/'number-2')
        self.resolve(fresh);self.lock(fresh);self.assertEqual(self.run_app(fresh),'value=43\n')
        clone=self.root/'clone';shutil.copytree(ROOT/'examples/package-resolver-demo/app',clone);(clone/'moraine.lock').write_bytes(old)
        self.resolve(clone);self.assertEqual(self.run_app(clone),'value=42\n')
        self.assertEqual((clone/'moraine.lock').read_bytes(),old)
        self.resolve(update=True)
        self.assertEqual((self.app/'moraine.lock').read_bytes(),old)
        self.assertIn('stale',self.cli('project','check','--locked','--project',self.app,code=1))
        self.lock();self.assertEqual(self.run_app(),'value=43\n')
        self.assertEqual((self.app/'moraine.lock').read_bytes(),(fresh/'moraine.lock').read_bytes())
        records=json.loads((self.app/'moraine.lock').read_bytes())['packages']
        self.assertEqual(records[1]['archive_sha256'],hashlib.sha256(two.read_bytes()).hexdigest())
    def library(self,name,version,unit):
        folder=self.root/(name+version);folder.mkdir()
        write(folder/'moraine.json',{'version':1,'name':name,'package_version':version,'entry':'main.mor',
            'dependencies':{'number':{'path':'vendor/number','version':'^1.0.0'}}})
        (folder/'main.mor').write_text('import number "pkg:number"; pub fn value()->i32{return number.value();}')
        self.cli('package','install','--project',folder,'--alias','number',unit)
        return self.pack(folder,name+version)
    def test_diamond_backtracking_conflict_and_pins(self):
        one=self.pack(self.demo/'number-1','one');two=self.pack(self.demo/'number-2','two')
        left1=self.library('left','1.0.0',one);left2=self.library('left','1.1.0',two)
        right1=self.library('right','1.0.0',one);right2=self.library('right','1.1.0',two)
        self.add(one,two,left1,left2,right1)
        manifest=self.app/'moraine.json';config=json.loads(manifest.read_text())
        config['dependencies']={n:{'path':'vendor/'+n,'version':'^1.0.0'} for n in ('left','right')};write(manifest,config)
        (self.app/'main.mor').write_text('import io "std:io"; import left "pkg:left"; import right "pkg:right"; export fn moraine_main(argc:i32)->i32 { if io.write_i32(1,left.value())!=0{return 1;} if io.print("+")!=0{return 1;} if io.write_i32(1,right.value())!=0{return 1;} return io.println(""); }')
        result=json.loads(self.resolve());selected={r['name']:r['version'] for r in result['packages']}
        self.assertEqual(selected,{'left':'1.0.0','number':'1.0.0','right':'1.0.0'})
        self.lock();self.assertEqual(self.run_app(),'42+42\n')
        self.add(right2);self.resolve();self.assertEqual(self.run_app(),'42+42\n')
        result=json.loads(self.resolve(update=True));self.assertEqual({r['name']:r['version'] for r in result['packages']},{'left':'1.1.0','number':'1.1.0','right':'1.1.0'})
        self.lock();self.assertEqual(self.run_app(),'43+43\n')
        old_lock=(self.app/'moraine.lock').read_bytes();old_marker=(self.app/'vendor/.moraine-resolution.json').read_bytes()
        config['dependencies']['right']['version']='1.0.0';config['dependencies']['left']['version']='1.1.0';write(manifest,config)
        self.assertIn('changed',self.resolve(code=1))
        self.assertIn('conflict',self.resolve(update=True,code=1))
        self.assertEqual((self.app/'moraine.lock').read_bytes(),old_lock)
        self.assertEqual((self.app/'vendor/.moraine-resolution.json').read_bytes(),old_marker)
        self.assertFalse((self.app/'.moraine-resolve-lock').exists())
    def test_cache_conflict_missing_and_tamper_no_overwrite(self):
        one=self.pack(self.demo/'number-1','one');two=self.pack(self.demo/'number-2','two')
        self.add(one);self.resolve();self.lock()
        # Same exact version with altered content is a conflict, never a silent substitution.
        src=self.demo/'number-1'/'number.mor';src.write_text('pub fn value()->i32{return 999;}')
        alternate=self.pack(self.demo/'number-1','alternate')
        self.assertIn('same-version cache content conflict',self.add(alternate,code=1))
        self.assertEqual(len(list(self.cache.glob('*.morpkg'))),1)
        # Authored archive and actual installed content are both independently checked.
        installed=self.app/'vendor/number/number.mor';before=installed.read_bytes();installed.write_bytes(before+b'//tamper\n')
        self.assertIn('checksum mismatch',self.resolve(update=True,code=1));self.assertEqual(installed.read_bytes(),before+b'//tamper\n')
        self.assertIn('checksum mismatch',self.cli('project','check','--project',self.app,code=1));installed.write_bytes(before)
        path=next(self.cache.glob('*.morpkg'));raw=path.read_bytes();path.write_bytes(raw+b' ')
        self.cli('package','cache-list','--cache',self.cache,code=1)
        self.resolve(code=1);path.write_bytes(raw)
        path.unlink()
        self.assertIn('old locked archive absent',self.resolve(code=1))
        self.add(two);self.assertIn('old locked archive absent',self.resolve(update=True,code=1))
        self.add(one)
        # Linked cache objects / vendor are refused, no data read through a link.
        link=self.cache/('0'*64+'.morpkg');link.symlink_to(one)
        self.assertIn('linked cache entry',self.cli('package','cache-list','--cache',self.cache,code=1));link.unlink()
        (self.cache/'.moraine-cache-lock').mkdir()
        self.assertIn('busy',self.cli('package','cache-list','--cache',self.cache,code=1))
        (self.cache/'.moraine-cache-lock').rmdir()
        self.assertEqual(self.run_app(),'value=42\n')
    def test_publish_rollback_and_cache_batch_failure(self):
        import os
        from unittest.mock import patch
        from moraine_resolve import cache_add,resolve
        one=self.pack(self.demo/'number-1','one');two=self.pack(self.demo/'number-2','two')
        real_link=os.link;calls=0
        def fail_second(src,dst,*args,**kwargs):
            nonlocal calls
            calls+=1
            if calls==2:raise OSError('injected second link failure')
            return real_link(src,dst,*args,**kwargs)
        with patch('moraine_resolve.os.link',side_effect=fail_second):
            with self.assertRaisesRegex(OSError,'injected'):cache_add(self.cache,[one,two])
        self.assertEqual(list(self.cache.iterdir()),[])
        self.add(one);self.resolve();self.lock();self.add(two)
        before=(self.app/'vendor/.moraine-resolution.json').read_bytes();real_rename=os.rename
        def fail_publish(src,dst,*args,**kwargs):
            if pathlib.Path(src).name=='vendor' and '.moraine-resolve-stage-' in str(src) and pathlib.Path(dst)==self.app/'vendor':
                raise OSError('injected snapshot publication failure')
            return real_rename(src,dst,*args,**kwargs)
        with patch('moraine_resolve.os.rename',side_effect=fail_publish):
            with self.assertRaisesRegex(OSError,'injected'):resolve(self.app,self.cache,True)
        self.assertEqual((self.app/'vendor/.moraine-resolution.json').read_bytes(),before)
        self.assertFalse((self.app/'.moraine-resolve-lock').exists())
        self.assertEqual(self.run_app(),'value=42\n')

    def test_missing_range_unmanaged_vendor_and_root_capabilities(self):
        one=self.pack(self.demo/'number-1','one');self.add(one)
        config_path=self.app/'moraine.json';config=json.loads(config_path.read_text())
        config['dependencies']['number']['version']='>=2.0.0 <3.0.0';write(config_path,config)
        self.assertIn('no compatible',self.resolve(code=1));self.assertFalse((self.app/'vendor').exists())
        config['dependencies']['number']['version']='^1.0.0';write(config_path,config)
        (self.app/'vendor').mkdir();(self.app/'vendor'/'user.txt').write_text('keep')
        self.assertIn('not a managed snapshot',self.resolve(update=True,code=1));self.assertEqual((self.app/'vendor/user.txt').read_text(),'keep')
        (self.app/'vendor/user.txt').unlink()
        self.resolve();config['capabilities']=[];write(config_path,config)
        self.assertEqual(json.loads(self.resolve())['status'],'locked')
        report=json.loads(self.cli('project','capabilities','--project',self.app))
        self.assertIn('stdout',report['missing']);self.assertIn('missing capabilities',self.cli('project','check','--project',self.app,code=1))
