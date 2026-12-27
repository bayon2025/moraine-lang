"""Exercise offline archive creation, real installed source compilation and hostile input."""
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'


def canonical(x):
    return (json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True)+'\n').encode()


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.root=pathlib.Path(t.name).resolve()
        self.demo=self.root/'demo';shutil.copytree(ROOT/'examples/package-archive-demo',self.demo)
        self.offset=self.root/'offset.morpkg';self.math=self.root/'math.morpkg'
        self.app=self.demo/'app'

    def run_cli(self,*args,code=0):
        result=subprocess.run([str(CLI),*map(str,args)],capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,code,(args,result.stderr))
        self.assertNotIn('Traceback',result.stderr)
        return result.stdout if code==0 else result.stderr

    def setup_archives(self):
        self.run_cli('package','pack','--project',self.demo/'offset','-o',self.offset)
        self.run_cli('package','install','--project',self.demo/'math','--alias','offset',self.offset)
        self.run_cli('package','pack','--project',self.demo/'math','-o',self.math)

    def install(self,*archives,code=0):
        return self.run_cli('package','install','--project',self.app,'--alias','math',*archives,code=code)

    def test_native_independent_archive_install_reproduce(self):
        self.setup_archives()
        # Pack again at independent paths; archive does not embed installed dependency or build output.
        for name,archive in [('offset',self.offset),('math',self.math)]:
            clone=self.root/(name+'-clone');shutil.copytree(self.demo/name,clone)
            result=self.root/(name+'-again.morpkg')
            self.run_cli('package','pack','--project',clone,'-o',result)
            self.assertEqual(result.read_bytes(),archive.read_bytes())
            self.assertEqual(json.loads(self.run_cli('package','verify',result))['name'],name)
        # Remove authoring packages: consumer must build only from supplied archives.
        shutil.rmtree(self.demo/'offset');shutil.rmtree(self.demo/'math')
        manifest=(self.app/'moraine.json').read_bytes()
        self.assertIn('installed:',self.install(self.math,self.offset))
        self.assertIn('already installed:',self.install(self.offset,self.math))
        self.assertEqual((self.app/'moraine.json').read_bytes(),manifest)
        tree=json.loads(self.run_cli('package','tree','--project',self.app))
        self.assertEqual(tree['project']['dependencies']['math']['dependencies']['offset']['version'],'2.0.0')
        listing=json.loads(self.run_cli('package','list','--project',self.app))
        self.assertEqual(len(listing['packages']),3)
        self.run_cli('project','lock','--project',self.app)
        self.assertIn('1/1',self.run_cli('project','test','--locked','--project',self.app))
        self.assertEqual(self.run_cli('project','run','--locked','--project',self.app),'answer=42\n')
        clone=self.root/'fresh-app';shutil.copytree(ROOT/'examples/package-archive-demo/app',clone)
        self.run_cli('package','install','--project',clone,'--alias','math',self.math,self.offset)
        self.run_cli('project','lock','--project',clone)
        self.assertEqual((clone/'moraine.lock').read_bytes(),(self.app/'moraine.lock').read_bytes())

    def test_missing_conflict_and_no_overwrite(self):
        self.setup_archives()
        self.assertIn('missing dependency',self.install(self.math,code=1))
        self.assertFalse((self.app/'vendor').exists())
        # Construct genuine different exact leaf version, not a fabricated checksum.
        leaf=self.demo/'offset';p=leaf/'moraine.json';manifest=json.loads(p.read_text())
        manifest['package_version']='3.0.0';p.write_bytes(canonical(manifest))
        other=self.root/'offset3.morpkg';self.run_cli('package','pack','--project',leaf,'-o',other)
        self.assertIn('version conflict',self.install(self.math,other,code=1))
        self.assertFalse((self.app/'vendor').exists())
        self.assertIn('version or content conflict',self.install(self.math,self.offset,other,code=1))
        manifest['package_version']='2.0.0';p.write_bytes(canonical(manifest))
        (leaf/'offset.mor').write_text('pub fn amount()->i32{return 3;}')
        alternate=self.root/'different2.morpkg';self.run_cli('package','pack','--project',leaf,'-o',alternate)
        self.assertIn('content pin mismatch',self.install(self.math,alternate,code=1))
        self.assertFalse((self.app/'vendor').exists())
        self.install(self.math,self.offset)
        source=self.app/'vendor/math/math.mor';before=source.read_bytes()
        source.write_bytes(before+b'// modified\n')
        self.assertIn('checksum mismatch',self.run_cli('project','check','--project',self.app,code=1))
        self.assertIn('checksum mismatch',self.install(self.math,self.offset,code=1))
        self.assertEqual(source.read_bytes(),before+b'// modified\n')
        self.assertFalse((source.parent.parent/'.moraine-install-lock').exists())

    def test_hostile_archive_paths_integrity_and_bounds(self):
        self.setup_archives();value=json.loads(self.offset.read_bytes());bad=self.root/'bad.morpkg'
        for name in ('../escape.mor','/escape.mor','vendor/escape.mor','a/../../escape.mor','C:/escape.mor','a\\b.mor'):
            data=json.loads(self.offset.read_bytes());data['files'][0]['path']=name
            bad.write_bytes(canonical(data));self.assertIn('path',self.run_cli('package','verify',bad,code=1))
        for change in (lambda x:x['files'].append(x['files'][0]),lambda x:x['files'][0].update(data='AAAA'),
                       lambda x:x.update(sha256='0'*64), lambda x:x['manifest'].update(scripts={'install':'no'}),
                       lambda x:x['files'][0].update(data='A'*(4*((1048576+2)//3)+4))):
            data=json.loads(self.offset.read_bytes());change(data);bad.write_bytes(canonical(data))
            self.run_cli('package','verify',bad,code=1)
        changed=json.loads(self.math.read_bytes());changed['dependency_pins']['offset']='0'*64
        bad.write_bytes(canonical(changed));self.assertIn('checksum',self.run_cli('package','verify',bad,code=1))
        bad.write_bytes(self.offset.read_bytes()+b' ');self.run_cli('package','verify',bad,code=1)
        bad.write_bytes(b'{"format":1,"format":1}');self.run_cli('package','verify',bad,code=1)
        bad.write_bytes(b'X'*(6*1024*1024+1));self.run_cli('package','verify',bad,code=1)
        self.assertFalse((self.app/'vendor').exists())
        self.assertFalse((self.root/'escape.mor').exists())
        symlink=self.root/'link.morpkg';symlink.symlink_to(self.offset)
        self.run_cli('package','verify',symlink,code=1)
        self.run_cli('package','pack','--project',self.demo/'offset','-o',self.offset,code=1)
        self.assertEqual(json.loads(self.offset.read_bytes()),value)

    def test_cycle_and_cross_alias_conflicts(self):
        import sys
        sys.path.insert(0,str(ROOT))
        try:
            from moraine_archive import archive_data
        finally:sys.path.pop(0)
        self.setup_archives()
        data=json.loads(self.offset.read_bytes());config=data['manifest']
        config['dependencies']={'math':{'path':'vendor/math','version':'1.0.0'}}
        cycle=self.root/'cycle.morpkg'
        cycle.write_bytes(canonical(archive_data(config,{'offset.mor':b'pub fn amount()->i32{return 2;}'},{'math':'0'*64})))
        self.assertIn('cycle',self.install(self.math,cycle,code=1))
        self.assertFalse((self.app/'vendor').exists())
        config_path=self.app/'moraine.json';root=json.loads(config_path.read_text())
        root['dependencies']['offset']={'path':'vendor/offset','version':'3.0.0'};config_path.write_bytes(canonical(root))
        config.pop('dependencies');config['package_version']='3.0.0'
        other=self.root/'offset3.morpkg'
        other.write_bytes(canonical(archive_data(config,{'offset.mor':b'pub fn amount()->i32{return 3;}'})))
        self.run_cli('package','install','--project',self.app,'--alias','offset',other)
        self.assertIn('version conflict across',self.install(self.math,self.offset,code=1))
        self.assertFalse((self.app/'vendor/math').exists())

    def test_capabilities_remain_root_authority_and_link_refusal(self):
        root_config=self.app/'moraine.json';original=root_config.read_bytes()
        # A package's permissive declaration cannot grant its caller IO capabilities.
        leaf=self.demo/'offset';p=leaf/'moraine.json';manifest=json.loads(p.read_text());manifest['capabilities']=['stdout']
        p.write_bytes(canonical(manifest));(leaf/'offset.mor').write_text('import io "std:io"; pub fn amount()->i32 {let status:i32=io.println("leaf");return 2;}')
        self.setup_archives()
        target=self.root/'outside';target.mkdir();(self.app/'vendor').symlink_to(target,target_is_directory=True)
        self.assertIn('real directory',self.install(self.math,self.offset,code=1));self.assertEqual(list(target.iterdir()),[])
        (self.app/'vendor').unlink();self.install(self.math,self.offset)
        config=json.loads(original);config['capabilities']=[];root_config.write_bytes(canonical(config))
        report=json.loads(self.run_cli('project','capabilities','--project',self.app))
        self.assertIn('stdout',report['missing'])
        self.assertTrue(any('/offset/' in e['source'] and e['capability']=='stdout' for e in report['evidence']))
        self.assertIn('missing capabilities',self.run_cli('project','check','--project',self.app,code=1))
