"""Actual static C ABI distribution, C consumer, public symbols and invalid boundary cases."""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'
class CabiTests(unittest.TestCase):
    def cmd(self,*args,code=0,cwd=None,env=None):
        r=subprocess.run(list(map(str,args)),capture_output=True,timeout=30,cwd=cwd,env=env)
        self.assertEqual(r.returncode,code,(args,r.stderr));self.assertNotIn(b'Traceback',r.stderr)
        return r.stdout if code==0 else r.stderr

    def test_real_static_library_and_independent_c_consumer(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td).resolve();demo=root/'demo';shutil.copytree(ROOT/'examples/morcalc',demo)
            library=demo/'library';archive=root/'math.morpkg'
            self.cmd(CLI,'package','pack','--project',demo/'math','-o',archive)
            self.cmd(CLI,'package','cache-add','--cache',root/'cache',archive)
            self.cmd(CLI,'package','resolve','--project',library,'--cache',root/'cache')
            self.cmd(CLI,'project','lock','--project',library)
            result=pathlib.Path(self.cmd(CLI,'project','build','--library','--locked','--project',library).decode().strip())
            self.assertTrue(result.is_file());self.assertEqual(result.name,'libmorcalc.a')
            meta=json.loads((result.parent/'abi.json').read_text());self.assertEqual(meta['format'],1)
            self.assertEqual(meta['abi'],'moraine-c-scalar-preview')
            self.assertEqual({x['name'] for x in meta['exports']},{'morcalc_abi_version','morcalc_square'})
            for name,sha in meta['files'].items():self.assertEqual(hashlib.sha256((result.parent/name).read_bytes()).hexdigest(),sha)
            again=pathlib.Path(self.cmd(CLI,'project','build','--library','--locked','--project',library).decode().strip())
            self.assertEqual(again,result)
            symbols=self.cmd('nm','-g',result).decode()
            actual={line.split()[-1].lstrip('_') for line in symbols.splitlines() if len(line.split())>=3 and line.split()[-2]=='T'}
            self.assertEqual(actual,{'morcalc_abi_version','morcalc_square'})
            self.assertFalse(any(line.strip().startswith('U ') for line in symbols.splitlines()),symbols)
            consumer=root/'consumer';consumer.mkdir()
            for p in result.parent.iterdir():shutil.copy2(p,consumer/p.name)
            shutil.copy2(demo/'consumer.c',consumer/'consumer.c')
            copied=consumer/result.name
            # Original source and build tree are no longer needed to link/run.
            shutil.rmtree(demo)
            self.cmd('cc','-std=c11','-Wall','-Werror','consumer.c',copied,'-o','consumer',cwd=consumer)
            env={'PATH':'/usr/bin:/bin','LC_ALL':'C'}
            self.assertEqual(self.cmd(consumer/'consumer',cwd=consumer,env=env),
                b'square(42)=1764\nsquare(65535)=4294836225\nsquare(65536)=-1\n')
            (consumer/'stress.c').write_text('''#include "morcalc.h"
#include "morcalc.h"
#include <stdint.h>
int main(void) {
 uint32_t n=45;
 for (int i=0;i<10000;i++) { n=n*1664525u+1013904223u;
 uint32_t v=i%2 ? n : n%65536u;
 int64_t wanted=v>65535u?-1:(int64_t)v*v;
 if(morcalc_square(v)!=wanted)return 1; }
 return morcalc_square(0)!=0 || morcalc_square(UINT32_MAX)!=-1;
}
''')
            self.cmd('cc','-std=c11','-Wall','-Werror','stress.c',copied,'-o','stress',cwd=consumer)
            self.cmd(consumer/'stress',cwd=consumer,env=env)

    def test_template_and_invalid_abi_contracts(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td).resolve();project=root/'example'
            self.cmd(CLI,'project','init','--template','c-library','--project',project)
            self.cmd(CLI,'project','lock','--project',project)
            result=pathlib.Path(self.cmd(CLI,'project','build','--locked','--library','--project',project).decode().strip())
            self.assertTrue(result.is_file())
            self.cmd(CLI,'project','build','--library','--project',project,code=2)
            src=project/'lib.mor';manifest=project/'moraine.json';original=manifest.read_text()
            for source,lock_ok,expected in [
                ('export fn bad()->i32{return 1;}',True,b'prefix'),
                ('export fn example_ptr(p:ptr)->unit{}',True,b'only i32'),
                ('export fn example_duplicate()->i32{return 1;} export fn example_duplicate()->i32{return 2;}',False,b'duplicate'),
                ('owned struct Data{x:alloc_u8} export fn example_bad(d:Data)->unit{}',False,b'C ABI'),
                ('pub fn hidden()->i32{return 1;}',True,b'at least one export'),
                ('export fn example_unsafe()->i32{unsafe{return 1;}}',False,b'missing capabilities'),
            ]:
                src.write_text(source);manifest.write_text(original)
                if lock_ok:
                    self.cmd(CLI,'project','lock','--project',project)
                    self.assertIn(expected,self.cmd(CLI,'project','build','--library','--locked','--project',project,code=1))
                else:
                    self.assertIn(expected,self.cmd(CLI,'project','lock','--project',project,code=1))
            src.write_text('export fn example_ok()->i32{return 1;}')
            config=json.loads(original);config['capabilities']=['heap'];manifest.write_text(json.dumps(config))
            self.cmd(CLI,'project','lock','--project',project)
            self.assertIn(b'explicit empty capabilities',self.cmd(CLI,'project','build','--library','--locked','--project',project,code=1))
            self.assertTrue(result.is_file())

    def test_float_bridge(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td).resolve()
            src=root/'scale.mor'
            src.write_text('extern "C" fn factor(x:f32)->f64; export fn scale(x:f32,y:f64)->f64 {unsafe{return factor(x)*y;}}')
            (root/'scale.h').write_bytes(self.cmd(CLI,'header',src))
            self.cmd(CLI,'obj',src,'-o',root/'scale.o')
            (root/'main.c').write_text('#include "scale.h"\ndouble factor(float x){return x+0.5;}\nint main(void){return scale(1.25f,-2.0)!=-3.5;}')
            self.cmd('cc','-Wall','-Werror','main.c','scale.o','-o','demo',cwd=root)
            self.cmd(root/'demo')
            self.cmd(CLI,'check',src,'--target','i386-unknown-none-elf',code=1)

    def test_verify_bundle(self):
        with tempfile.TemporaryDirectory() as td:
            project=pathlib.Path(td).resolve()/'example'
            self.cmd(CLI,'project','init','--template','c-library','--project',project)
            (project/'lib.mor').write_text('export fn example_half(x:f64)->f64{return x/2.0;}')
            self.cmd(CLI,'project','lock','--project',project)
            for mode in ('--library','--shared'):
                lib=pathlib.Path(self.cmd(CLI,'project','build','--locked',mode,'--project',project).decode().strip())
                verify=[CLI,'cabi','verify',lib.parent]
                pin=hashlib.sha256((lib.parent/'abi.json').read_bytes()).hexdigest()
                self.assertEqual(json.loads(self.cmd(*verify,'--sha256',pin))['library'],lib.name)
                self.cmd(*verify,'--sha256','0'*64,code=1)
                lib.write_bytes(lib.read_bytes()+b'!')
                self.assertIn(b'mismatch',self.cmd(*verify,code=1))

    def measure_bundle(self,root):
        sample=ROOT/'examples/cabi'
        self.cmd('cc','-c',sample/'measure.c','-o',root/'measure.o')
        self.cmd('ar','rcs',root/'measure.a',root/'measure.o')
        pack=[CLI,'cabi','pack','--archive',root/'measure.a','--name','measure','--version','1.0.0',
              '-o',root/'bundle','--declarations']
        pin=self.cmd(*pack,sample/'measure.mor').decode().strip()
        return pack,pin

    def test_external_pack(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td).resolve()
            pack,pin=self.measure_bundle(root)
            self.cmd(CLI,'cabi','verify',root/'bundle','--sha256',pin)
            self.cmd(*pack,ROOT/'examples/cabi/measure.mor',code=1)
            for decl in ('extern "C" fn measure_ptr(p:ptr)->unit;',
                         'extern "C" fn unrelated()->i32;', 'fn fake()->i32{return 1;}'):
                (root/'bad.mor').write_text(decl)
                self.cmd(*pack,root/'bad.mor',code=1)
            (root/'test.c').write_text('#include "bundle/measure.h"\nint main(void){return measure_scale(4,1.25)!=5.0;}')
            self.cmd('cc','test.c','bundle/libmeasure.a','-o','test',cwd=root)
            self.cmd(root/'test')

    def test_locked_link(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td).resolve()
            _,pin=self.measure_bundle(root)
            app=root/'consumer'
            app.mkdir()
            (app/'moraine.json').write_text(json.dumps(dict(version=1,name='consumer',entry='main.mor',capabilities=['ffi','unsafe'])))
            src=app/'main.mor'
            src.write_bytes((ROOT/'examples/cabi/main.mor').read_bytes())
            lock=[CLI,'project','lock','--project',app]
            self.cmd(*lock)
            build=[CLI,'project','build','--locked','--project',app,'--c-bundle',root/'bundle']
            self.cmd(*build,code=2)
            self.cmd(*build,'--abi-sha256','0'*64,code=1)
            exe=self.cmd(*build,'--abi-sha256',pin).decode().strip()
            self.cmd(exe)
            src.write_text(src.read_text().replace('i32,rate','u32,rate').replace('(4,','(4u32,'))
            self.cmd(*lock)
            self.assertIn(b'mismatched',self.cmd(*build,'--abi-sha256',pin,code=1))
            self.cmd(exe)
            self.cmd(CLI,'project','run','--locked','--project',app,'--c-bundle',root/'bundle','--abi-sha256',pin,code=2)
            manifest=app/'moraine.json'
            config=json.loads(manifest.read_text())
            del config['capabilities']
            manifest.write_text(json.dumps(config))
            self.cmd(*lock)
            self.assertIn(b'explicit ffi',self.cmd(*build,'--abi-sha256',pin,code=1))

    def test_chinese_bridge(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td).resolve()
            _,pin=self.measure_bundle(root)
            self.cmd(CLI,'cabi','bind',root/'bundle','--sha256',pin,'-o',root/'wrapper')
            self.cmd(CLI,'package','pack','--project',root/'wrapper','-o',root/'measure.morpkg')
            app=root/'client'
            self.cmd(CLI,'project','init','--project',app)
            cfg=app/'moraine.json'
            cfg.write_text(json.dumps(dict(version=1,name='client',entry='main.mor',dependencies={'measure':{'path':'vendor/measure','version':'1.0.0'}},capabilities=['ffi','unsafe'])))
            source=app/'main.zh'
            source.write_bytes((ROOT/'examples/cabi/main.zh').read_bytes())
            self.cmd(CLI,'package','install','--project',app,'--alias','measure',root/'measure.morpkg')
            (app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,source))
            self.cmd(CLI,'project','lock','--project',app)
            self.cmd(CLI,'zh','check','--project',app,'--locked',source)
            self.assertIn(b'--c-bundle',self.cmd(CLI,'zh','run','--project',app,'--locked',source,code=1))
            build=[CLI,'project','build','--locked','--project',app,'--c-bundle',root/'bundle','--abi-sha256',pin]
            self.cmd(self.cmd(*build).decode().strip())
            source.write_text(source.read_text().replace('1.25','2.25'))
            self.assertIn('不一致'.encode(),self.cmd(*build,code=1))
