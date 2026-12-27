"""Exact 64-bit decimal / JSON codec, independent Python oracle, native results."""
import random
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'
PREFIX=r'''
import json "std:json";
import writer "std:jsonwrite";
import text "std:text";
fn check_i(expected:i64,wire:borrow [u8])->bool {
    match text.parse_i64(borrow wire,0u32,len(wire)) {
        ok(n) {if n!=expected {return false;}} err(e) {return false;}
    }
    match json.integer_i64(borrow wire,0u32,len(wire)) {
        ok(n) {if n!=expected {return false;}} err(e) {return false;}
    }
    using result=writer.integer_i64(expected);
    match move result {
        ok(rendered) {
            return len(rendered)==len(wire) && text.equals_at(borrow rendered,0u32,len(rendered),borrow wire,len(wire));
        }
        err(e) {return false;}
    }
}
fn check_u(expected:u64,wire:borrow [u8])->bool {
    match text.parse_u64(borrow wire,0u32,len(wire)) {
        ok(n) {if n!=expected {return false;}} err(e) {return false;}
    }
    match json.integer_u64(borrow wire,0u32,len(wire)) {
        ok(n) {if n!=expected {return false;}} err(e) {return false;}
    }
    using result=writer.integer_u64(expected);
    match move result {
        ok(rendered) {
            return len(rendered)==len(wire) && text.equals_at(borrow rendered,0u32,len(rendered),borrow wire,len(wire));
        }
        err(e) {return false;}
    }
}
'''
class Json64Tests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=Path(td.name).resolve()
    def run_source(self,source):
        f=self.root/'main.mor';f.write_text(source)
        exe=self.root/'run'
        proc=subprocess.run([CLI,'build',f,'-o',exe],capture_output=True,timeout=90)
        self.assertEqual(proc.returncode,0,proc.stderr.decode(errors='replace'))
        proc=subprocess.run([exe],capture_output=True,timeout=10)
        self.assertEqual(proc.returncode,0,proc.stderr.decode(errors='replace'))
    def test_exact_roundtrip_edges_and_seeded_reference(self):
        rng=random.Random(807)
        signed=[-2**63,-2**63+1,-(2**53+1),-2**32,-1000000000000000000,-10,-1,0,1,10,2**32,2**53+1,10**18,2**63-1]
        unsigned=[0,1,9,10,2**32-1,2**32,2**53+1,10**18,10**19,2**63,2**64-1]
        signed += [rng.randrange(-2**63,2**63) for _ in range(48)]
        unsigned += [rng.randrange(2**64) for _ in range(48)]
        body=[]
        for kind,nums in [('i',signed),('u',unsigned)]:
            for n in nums:
                body.append(f'if true {{ using wire=string_utf8(); if !str_append(wire,"{n}") {{return 1;}} if !check_{kind}({n}{kind}64,borrow wire) {{return 2;}} }}')
        self.run_source(PREFIX+'export fn main()->i32{\n'+'\n'.join(body)+'\nreturn 0;}')
    def test_direct_parser_and_json_object_typed_bounds(self):
        self.run_source(PREFIX+r'''
export fn main()->i32 {
    using data=string_utf8();
    if !str_append(data,"{\"id\":18446744073709551615,\"time\":-9223372036854775808,\"zero\":0}") {return 1;}
    if !json.validate(borrow data,len(data)) {return 2;}
    let id:[u8;2]=[105u8,100u8];
    let time:[u8;4]=[116u8,105u8,109u8,101u8];
    let id_at:u32=json.member(borrow data,0u32,len(data),slice(id,0u32,2u32));
    let time_at:u32=json.member(borrow data,0u32,len(data),slice(time,0u32,4u32));
    match json.integer_u64(borrow data,id_at,len(data)) {
        ok(n) {if n!=18446744073709551615u64 {return 3;}} err(e) {return 4;}
    }
    match json.integer_i64(borrow data,time_at,len(data)) {
        ok(n) {if n!=-9223372036854775808i64 {return 5;}} err(e) {return 6;}
    }
    str_clear(data);if !str_append(data,"   +0009007199254740993\t") {return 7;}
    match text.parse_i64(borrow data,0u32,len(data)) {
        ok(n) {if n!=9007199254740993i64 {return 8;}}err(e) {return 9;}
    }
    match text.parse_u64(borrow data,0u32,len(data)) {
        ok(n) {if n!=9007199254740993u64 {return 10;}}err(e) {return 11;}
    }
    match text.parse_i64(borrow data,0u32,len(data)+1u32) {
        ok(n) {return 12;}err(e) {if e!=1u8 {return 13;}}
    }
    str_clear(data);if !str_append(data,"\t-0 ") {return 14;}
    match text.parse_i64(borrow data,0u32,len(data)) {
        ok(n) {if n!=0i64 {return 15;}}err(e) {return 16;}
    }
    match text.parse_u64(borrow data,0u32,len(data)) {
        ok(n) {return 17;}err(e) {if e!=1u8 {return 18;}}
    }
    return 0;
}''')
    def test_invalid_syntax_and_overflow(self):
        body=[]
        cases=[
            ('i','9223372036854775808',2),('i','-9223372036854775809',2),
            ('u','18446744073709551616',2),('u','99999999999999999999999999',2),
            ('u','-1',1),('u','-0',1),('i','1e3',1),('i','1.0',1),
            ('u','10.5',1),('u','2E9',1),('i','01',1),('i','12x',1),
            ('i','+1',1),('u','+1',1),('i','true',1),('i','"1"',1),
            ('u','',1),('u','null',1),('i','0 1',1),('i','-01',1),
        ]
        import json
        for kind,wire,expected in cases:
            body.append(f'if true {{using data=string_utf8(); if !str_append(data,{json.dumps(wire)}) {{return 1;}} match json.integer_{kind}64(borrow data,0u32,len(data)) {{ok(n) {{return 2;}} err(e) {{if e!={expected}u8 {{return 3;}}}}}}}}')
        self.run_source(PREFIX+'export fn main()->i32{\n'+'\n'.join(body)+'\nreturn 0;}')

if __name__=='__main__':unittest.main()
