import json
import pathlib
import random
import shutil
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'

class PayloadEnumTests(unittest.TestCase):
    def command(self,*args,code=0):
        r=subprocess.run([str(x) for x in args],capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'))
        return r.stdout

    def test_all_scalar_extremes_value_layout_and_struct(self):
        values=[('I8','i8','-128i8'),('U8','u8','255u8'),('I16','i16','-32768i16'),('U16','u16','65535u16'),('I32','i32','-2147483648'),('U32','u32','4294967295u32'),('I64','i64','-9223372036854775808i64'),('U64','u64','18446744073709551615u64'),('Flag','bool','true')]
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/'check.mor'
            parts=['enum Value { '+', '.join(f'{n}({t})' for n,t,_ in values)+', Empty }',
                   'struct Packet { datum: Value, flag: bool }',
                   'fn identity(v:Value)->Value { return v; }',
                   'fn score(v:Value)->i32 { match v {']
            for i,(n,_,v) in enumerate(values,1):parts.append(f'Value::{n}(x) {{ if x!={v} {{ return -1; }} return {i}; }}')
            parts+=['Value::Empty {return 0;} }}','export fn main()->i32 { var v:Value=Value::Empty;']
            for i,(n,_,value) in enumerate(values,1):
                parts.append(f'v=identity(Value::{n}({value})); if v!=Value::{n}({value}) {{ return {i}; }} if score(v)!={i} {{ return {i+20}; }}')
            parts+=['let p:Packet=Packet(v,true); if p.datum!=Value::Flag(true) {return 40;} if p.datum==Value::Flag(false) {return 41;} if Value::U64(0u64)==Value::Empty {return 42;} v=Value::Empty; if score(v)!=0 {return 43;} if v!=Value::Empty {return 44;} return 0;}']
            f.write_text('\n'.join(parts));ir=self.command(CLI,'ir',f);self.assertIn(b'{ i32, i64 }',ir);self.assertIn(b'insertvalue { i32, i64 }',ir);self.assertIn(b'i64 0, 1',ir);self.assertIn(b'trunc i64',ir);self.assertIn(b'%struct.Packet = type { { i32, i64 }, i1 }',ir)
            self.assertEqual(ir,self.command(CLI,'ir',f));self.command(CLI,'build',f,'-o',p/'run');self.command(p/'run')
            self.command(CLI,'obj',f,'--profile','core','--target','i386-unknown-none-elf','-o',p/'core.o');self.assertEqual((p/'core.o').read_bytes()[:4],b'\x7fELF')

    def test_invalid_payload_construction_and_binding(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);f=p/'check.mor';prefix='enum C { Add(i32), Flag(bool), Reset } '
            cases=[('fn f()->C{return C::Add;}','requires one i32 payload'),
                   ('fn f()->C{return C::Add();}','requires one i32 payload'),
                   ('fn f()->C{return C::Add(1,2);}','requires one i32 payload'),
                   ('fn f()->C{return C::Add(1u32);}','expected i32, found u32'),
                   ('fn f()->C{return C::Flag(1);}','expected bool, found i32'),
                   ('fn f()->C{return C::Reset(1);}','has no payload'),
                   ('fn f()->C{return C::Reset();}','has no payload'),
                   ('fn f(c:C)->unit{match c{C::Add {} C::Flag(flag) {} C::Reset {}}}','requires one payload binding'),
                   ('fn f(c:C)->unit{match c{C::Add(n) {} C::Flag(flag) {} C::Reset(n) {}}}','has no payload to bind'),
                   ('fn f(c:C)->unit{match c{C::Add(1) {} C::Flag(flag) {} C::Reset {}}}','requires one binding name'),
                   ('fn f(c:C)->unit{match c{C::Add(n,m) {} C::Flag(flag) {} C::Reset {}}}','requires one binding name'),
                   ('fn f(c:C)->unit{match c{C::Add(n) {n=2;} C::Flag(flag) {} C::Reset {}}}','immutable binding'),
                   ('fn f(c:C)->i32{match c{C::Add(n) {} C::Flag(flag) {} C::Reset {}} return n;}','unknown binding n'),
                   ('fn f(c:C)->unit{match c{C::Add(n) {} C::Add(m) {} C::Flag(flag) {} C::Reset {}}}','duplicate enum match'),
                   ('fn f(c:C)->unit{match c{C::Add(n) {} C::Reset {}}}','non-exhaustive enum match'),
                   ('fn f(c:C)->i32{match c{C::Add(n) {return n;} C::Flag(flag) {return flag;} C::Reset {return 0;}}}','expected i32, found bool'),
                   ('export fn f(c:C)->i32{return 0;}','C ABI boundary'),
                   ('extern "C" fn f()->C;','C ABI boundary'),
                   ('fn f<T>(x:T)->C{return C::Reset;}','generic signatures'),
                   ('enum B{Other(C)}','enum payload'),('enum B{Raw(ptr)}','enum payload'),('enum B{Borrow(borrow [u8])}','enum payload'),('enum B{Owned(string_utf8)}','enum payload'),('enum B{Many(u32,bool)}','expected')]
            for body,expected in cases:
                f.write_text(prefix+body);r=subprocess.run([str(CLI),'check',str(f)],capture_output=True,text=True,timeout=5)
                self.assertEqual(r.returncode,1,(body,r.stderr));self.assertIn(expected,r.stderr,(body,r.stderr));self.assertNotIn('Traceback',r.stderr)

    def test_cross_module_nominal_and_effect_in_constructor(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);(p/'one.mor').write_text('pub enum Event { Value(u32), End } enum Private { Hidden(u32) } pub fn from(v:u32)->Event {return Event::Value(v);}')
            (p/'two.mor').write_text('pub enum Event { Value(u32), End } pub fn from(v:u32)->Event {return Event::Value(v);}')
            f=p/'main.mor';prefix='import a "one.mor"; import b "two.mor"; '
            f.write_text(prefix+'export fn main()->i32 {let e:a.Event=a.from(4294967295u32); match e {a.Event::Value(v) {if v==4294967295u32 {return 0;} return 1;} a.Event::End{return 2;}}}')
            self.command(CLI,'build',f,'-o',p/'run');self.command(p/'run')
            for body in ['let e:a.Event=b.from(1u32);','let e:a.Private=a.Private::Hidden(1u32);']:
                f.write_text(prefix+'export fn main()->i32 {'+body+'return 0;}');self.command(CLI,'check',f,code=1)
            f.write_text('import io "std:io"; enum Result{Report(i32)} export fn moraine_main(argc:i32)->i32 {let x:Result=Result::Report(io.println("test")); match x {Result::Report(v){return v;}}}')
            (p/'moraine.json').write_text(json.dumps({'version':1,'name':'check','entry':'main.mor','capabilities':[]}))
            report=self.command(CLI,'project','capabilities','--project',p);self.assertIn(b'"missing": ["stdout"]',report)
            self.command(CLI,'project','check','--project',p,code=1)

    def test_native_command_model_and_arithmetic_boundaries(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)/'demo';shutil.copytree(ROOT/'examples/morcommand',p);self.command(CLI,'project','lock','--project',p)
            self.assertIn(b'4/4',self.command(CLI,'project','test','--locked','--project',p));binary=p/'.moraine/morcommand'
            rng=random.Random(39);args=[];value=0;enabled=True;expected=[]
            for _ in range(1000):
                action=rng.randrange(5);amount=rng.randrange(-100000,100001)
                if action==0:
                    args.append('set:'+str(amount));value=amount
                elif action==1:
                    args.append('add:'+str(amount));value+=amount if enabled else 0
                elif action==2:args.append('on');enabled=True
                elif action==3:args.append('off');enabled=False
                else:args.append('reset');value=0;enabled=True
                expected.append(f'value={value} enabled={str(enabled).lower()}\n')
            self.assertEqual(self.command(binary,*args),''.join(expected).encode())
            self.assertEqual(self.command(binary,'set:-2147483648','add:-1',code=4),b'value=-2147483648 enabled=true\n')
            self.assertEqual(self.command(binary,'set:2147483647','add:-2147483648'),b'value=2147483647 enabled=true\nvalue=-1 enabled=true\n')
            self.assertEqual(self.command(binary,'set:-2147483648','off','add:-1'),b'value=-2147483648 enabled=true\nvalue=-2147483648 enabled=false\nvalue=-2147483648 enabled=false\n')
