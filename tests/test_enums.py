import json
import pathlib
import random
import shutil
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'

class EnumTests(unittest.TestCase):
    def command(self,*args,code=0):
        r=subprocess.run([str(x) for x in args],capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'))
        return r.stdout

    def test_nominal_enum_struct_value_branch_and_core(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/'check.mor'
            f.write_text('''enum Level { Low, High, Off }
struct Record { level: Level, count: u32 }
fn advance(x: Level)->Level {
    match x { Level::Low { return Level::High; } Level::High { return Level::Off; } Level::Off { return Level::Low; } }
}
export fn main()->i32 {
    var stage: Level=Level::Low;
    stage=advance(stage);
    let r:Record=Record(stage,7u32);
    if r.level!=Level::High { return 1; }
    match r.level {
        Level::Low { return 2; }
        Level::High { stage=advance(r.level); }
        Level::Off { return 3; }
    }
    if stage!=Level::Off { return 4; }
    match ok::<u32,u8>(7u32) { ok(value) { if value!=r.count { return 5; } } err(reason) { return 6; } }
    return 0;
}''')
            ir=self.command(CLI,'ir',f);self.assertIn(b'switch i32',ir);self.assertIn(b'%struct.Record = type { i32, i32 }',ir)
            self.assertEqual(ir,self.command(CLI,'ir',f));self.assertNotIn(b'calloc',ir)
            self.command(CLI,'check',f,'--profile','core');self.command(CLI,'build',f,'-o',p/'run');self.command(p/'run')
            self.command(CLI,'obj',f,'--profile','core','--target','i386-unknown-none-elf','-o',p/'bare.o')
            self.assertEqual((p/'bare.o').read_bytes()[:4],b'\x7fELF')

    def test_invalid_enum_constructs_and_exhaustiveness(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/'check.mor'
            cases=[('enum E {}','at least one'),('enum E { A,A }','duplicate enum variant'),
                   ('enum E { A(i32,u32) }','expected'),
                   ('enum E { A } fn f()->E { return E::B; }','unknown enum variant'),
                   ('enum E { A } fn f()->E { return 0; }','expected E, found i32'),
                   ('enum E { A } fn f()->E { unsafe { return 0; } }','expected E, found i32'),
                   ('enum E { A } fn f()->E { return E(0); }','unknown function'),
                   ('enum E { A } enum F { A } fn f()->E { return F::A; }','expected E, found F'),
                   ('enum E { A } fn f()->E { return E::A+E::A; }','only equality'),
                   ('enum E { A } fn f()->bool { return E::A==0; }','expected E, found i32'),
                   ('enum E { A,B } fn f(e:E)->unit { match e { E::A {} } }','non-exhaustive enum match'),
                   ('enum E { A } fn f(e:E)->unit { match e { E::A {} E::A {} } }','duplicate enum match'),
                   ('enum E { A } fn f(e:E)->unit { match e { E::B {} } }','unknown enum variant'),
                   ('enum E { A } enum F { A } fn f(e:E)->unit { match e { F::A {} } }','expected E, found F'),
                   ('enum E { A } fn f()->unit { match 0 { E::A {} } }','enum match requires an enum'),
                   ('enum E { A,B } fn f(e:E)->i32 { match e { E::A {return 1;} E::B {} } }','not all paths return'),
                   ('enum E { A } export fn f(e:E)->i32 { return 0; }','C ABI boundary'),
                   ('enum E { A } extern "C" fn f()->E;','C ABI boundary'),
                   ('enum E { A } pub fn f()->E { return E::A; }','private enum types')]
            for text,expected in cases:
                f.write_text(text);r=subprocess.run([str(CLI),'check',str(f)],capture_output=True,text=True,timeout=5)
                self.assertEqual(r.returncode,1,(text,r.stderr));self.assertIn(expected,r.stderr,(text,r.stderr));self.assertIn('error:',r.stderr);self.assertNotIn('Traceback',r.stderr)

    def test_private_public_cross_module_and_distinct_names(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);a=p/'a.mor';b=p/'b.mor';f=p/'main.mor'
            a.write_text('pub enum State { Ready, Done } enum Hidden { Secret } pub fn start()->State { return State::Ready; }')
            b.write_text('pub enum State { Ready, Done } pub fn start()->State { return State::Ready; }')
            f.write_text('import a "a.mor"; import b "b.mor"; export fn main()->i32 {let s:a.State=a.start(); if s==a.State::Ready { return 0; } return 1;}')
            self.command(CLI,'build',f,'-o',p/'run');self.command(p/'run')
            for body in ['let s:a.State=b.start();','let s:a.Hidden=a.Hidden::Secret;','let s:a.State=b.State::Ready;']:
                f.write_text('import a "a.mor"; import b "b.mor"; export fn main()->i32 {'+body+' return 0;}');self.command(CLI,'check',f,code=1)

    def test_real_native_state_machine_exhaustive_table_and_capability(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)/'demo';shutil.copytree(ROOT/'examples/morstate',p)
            self.command(CLI,'project','lock','--project',p);self.assertIn(b'3/3',self.command(CLI,'project','test','--locked','--project',p))
            bin=p/'.moraine/morstate';table={'idle':['running','idle','idle','idle','idle'],'running':['running','paused','running','done','idle'],'paused':['paused','paused','running','done','idle'],'done':['done','done','done','done','idle']}
            events=['start','pause','resume','finish','reset'];lead={'idle':[],'running':['start'],'paused':['start','pause'],'done':['start','finish']}
            def reference(sequence):
                state='idle';result=[]
                for e in sequence:state=table[state][events.index(e)];result.append(state)
                return ('\n'.join(result)+'\n').encode()
            for state in table:
                for ev in events:
                    sequence=lead[state]+[ev];self.assertEqual(self.command(bin,*sequence),reference(sequence))
            rng=random.Random(38);sequence=rng.choices(events,k=1000);self.assertEqual(self.command(bin,*sequence),reference(sequence))
            config=json.loads((p/'moraine.json').read_text());config['capabilities'].remove('stdout');(p/'moraine.json').write_text(json.dumps(config))
            self.assertIn(b'"missing": ["stdout"]',self.command(CLI,'project','capabilities','--project',p));self.command(CLI,'project','check','--project',p,code=1)
