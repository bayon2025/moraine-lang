import json
import pathlib
import random
import shutil
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'

class CliLayerTests(unittest.TestCase):
    def cmd(self,*args,code=0,cwd=None):
        result=subprocess.run([str(a) for a in args],cwd=cwd,capture_output=True,timeout=30)
        self.assertEqual(result.returncode,code,(args,result.stderr))
        self.assertNotIn(b'Traceback',result.stderr)
        return result.stdout

    def test_report_cli_native_and_independent_package_reuse(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td).resolve();demo=root/'demo';shutil.copytree(ROOT/'examples/morreport',demo)
            app=demo/'app';cache=root/'cache';archive=root/'report.morpkg'
            self.cmd(CLI,'package','pack','--project',demo/'report','-o',archive)
            self.cmd(CLI,'package','cache-add','--cache',cache,archive)
            self.cmd(CLI,'package','resolve','--project',app,'--cache',cache)
            self.cmd(CLI,'project','lock','--project',app)
            self.assertIn(b'3/3',self.cmd(CLI,'project','test','--locked','--project',app))
            binary=app/'.moraine/morreport';fixture=root/'中文 data.json'
            fixture.write_text('{"count":42,"enabled":true}')
            self.assertEqual(self.cmd(binary,'--label','中😀é',fixture),b'label='+ '中😀é'.encode()+b' total=42\n')
            self.assertEqual(self.cmd(binary,fixture,'--quiet'),b'42\n')
            dash=root/'--data.json';dash.write_bytes(fixture.read_bytes())
            self.assertEqual(self.cmd(binary,'--','--data.json',cwd=root),b'total=42\n')
            for args in [('--label',),('--label','',fixture),('--label','a\n',fixture),('--label','\u2028',fixture),
                         ('--label','x','--label','y',fixture),('--quiet','--quiet',fixture),
                         ('--quiet','--label','x',fixture),('--label','--quiet',fixture),
                         ('--bogus',fixture),(fixture,fixture),('--',),(fixture,'--','x'),('--label','x'*4097,fixture)]:
                self.assertEqual(self.cmd(binary,*args,code=2),b'')
            malformed=subprocess.run([bytes(binary),b'--label',b'\xc0\x80',bytes(fixture)],capture_output=True,timeout=5)
            self.assertEqual((malformed.returncode,malformed.stdout),(2,b''))
            self.cmd(binary,root/'missing.json',code=3)
            for raw,status in [(b'{',4),(b'{"count":"42","enabled":true}',7),(b'{"count":-1,"enabled":true}',7),
                               (b'{"count":1000000001,"enabled":true}',7),(b'{"count":1,"count":2,"enabled":true}',7),
                               (b'{"count":2,"enabled":1}',7),(b'{"count":2}',7),(b' '*65537,5)]:
                fixture.write_bytes(raw);self.cmd(binary,fixture,code=status);self.assertEqual(fixture.read_bytes(),raw)
            rng=random.Random(44)
            for _ in range(100):
                n=rng.randrange(1000000001);enabled=rng.choice([True,False])
                raw=json.dumps({'count':n,'enabled':enabled,'other':'中文😀'}).encode();fixture.write_bytes(raw)
                self.assertEqual(self.cmd(binary,'--quiet',fixture),f'{n if enabled else 0}\n'.encode())
                self.assertEqual(fixture.read_bytes(),raw)
            raw=b'{"count":3,"enabled":true}';fixture.write_bytes(raw+b' '*(65536-len(raw)))
            self.assertEqual(self.cmd(binary,fixture),b'total=3\n')
            # Independent application with no IO: the same package and cache, own policy.
            consumer=root/'consumer';consumer.mkdir()
            manifest={'version':1,'name':'consumer','entry':'main.mor','capabilities':['heap'],
                      'dependencies':{'report':{'path':'vendor/report','version':'1.0.0'}}}
            (consumer/'moraine.json').write_text(json.dumps(manifest))
            data=b'{"count":42,"enabled":true}'
            stores=''.join(f'b[{i}u32]={v}u8;' for i,v in enumerate(data))
            (consumer/'main.mor').write_text(f'import report "pkg:report"; export fn main()->i32 {{using b=alloc_u8({len(data)}u32);if !buffer_ok(b){{return 1;}}{stores}match report.total(borrow b,{len(data)}u32){{ok(n){{if n==42{{return 0;}}return 2;}}err(e){{return 3;}}}}}}')
            self.cmd(CLI,'package','resolve','--project',consumer,'--cache',cache)
            self.cmd(CLI,'project','lock','--project',consumer);self.cmd(CLI,'project','run','--locked','--project',consumer)
            caps=json.loads(self.cmd(CLI,'project','capabilities','--project',consumer))
            self.assertEqual(caps['required'],['heap'])
            config=json.loads((app/'moraine.json').read_text());config['capabilities'].remove('file.read')
            (app/'moraine.json').write_text(json.dumps(config))
            self.assertIn('file.read',json.loads(self.cmd(CLI,'project','capabilities','--project',app))['missing'])
            forbidden=root/'forbidden.mor';forbidden.write_text('import cli "std:cli"; export fn main()->i32{return 0;}')
            self.cmd(CLI,'check',forbidden,'--profile','core',code=1)
