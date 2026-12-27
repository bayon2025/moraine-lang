"""Short-circuit Boolean operators: native effects, affine safety and Chinese lowering."""
import itertools
import json
import os
from pathlib import Path
import resource
import subprocess
import tempfile
import unittest
from test_lsp import Client,p

ROOT=Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'

class Logic(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.source=self.root/'logic.mor'
        self.exe=self.root/'logic'
    def cmd(self,*args,code=0):
        r=subprocess.run([str(CLI),*map(str,args)],cwd=self.root,capture_output=True,timeout=60)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'))
        self.assertNotIn(b'Traceback',r.stderr)
        return r
    def build(self,source):
        self.source.write_text(source)
        self.cmd('build',self.source,'-o',self.exe)
    def run_native(self):
        def no_core():resource.setrlimit(resource.RLIMIT_CORE,(0,0))
        return subprocess.run([self.exe],cwd=self.root,preexec_fn=no_core,capture_output=True,timeout=10)

    def test_truth_tables_precedence_and_real_side_effect_order(self):
        checks=[]
        for a,b,c in itertools.product((False,True),repeat=3):
            x,y,z=map(lambda v:str(v).lower(),(a,b,c))
            checks.append((f'{x} || {y} && {z}',a or b and c))
            checks.append((f'({x} || {y}) && {z}',(a or b) and c))
            checks.append((f'!{x} && {y} == {z}',(not a) and b==c))
        expressions='\n'.join(f'if ({s}) != {str(v).lower()} {{return {i+1};}}' for i,(s,v) in enumerate(checks))
        source='''fn step(state:borrow mut [u8],digit:u8,value:bool)->bool {
    state[0u32] = state[0u32]*10u8+digit;
    return value;
}
export fn main()->i32 {
    using data=alloc_u8(1u32); if !buffer_ok(data){return 99;}
    let a:bool=step(borrow mut data,1u8,false) && step(borrow mut data,9u8,true);
    let b:bool=step(borrow mut data,2u8,true) || step(borrow mut data,9u8,false);
    let c:bool=step(borrow mut data,3u8,true) && (false || step(borrow mut data,4u8,true));
    if a || !b || !c || data[0u32]!=210u8 {return 100;} // 1234 mod 256
    var i:i32=0;
    while i<3 && (i!=2 || true) {i=i+1;}
    if i!=3 {return 101;}
'''+expressions+'\nreturn 0;\n}'
        self.build(source);self.assertEqual(self.run_native().returncode,0)

    def test_skipped_traps_and_evaluated_traps(self):
        self.build('''export fn main()->i32{
 using a=alloc_u8(1u32);
 let x:bool=false && a[99u32]==0u8;
 let y:bool=true || 1/0==1;
 let z:bool=(!x && y) || (a[99u32]==1u8);
 if x || !y || !z {return 1;}
 return 0;
}''')
        self.assertEqual(self.run_native().returncode,0)
        for condition in ('true && 1/0==1','false || a[99u32]==0u8'):
            self.build('export fn main()->i32{using a=alloc_u8(1u32); if '+condition+' {return 1;} return 0;}')
            self.assertLess(self.run_native().returncode,0,condition)

    def test_static_types_affine_ownership_and_capabilities_even_when_skipped(self):
        prefix='''fn make()->outcome<vec_u8,u8>{using v=vec_u8();return ok::<vec_u8,u8>(move v);}
fn consume(r:outcome<vec_u8,u8>)->bool{return true;}
'''
        for expr,diagnostic in [('1 && true','expected bool'),('true || 1','expected bool'),
            ('false && unknown()','unknown function'),('false && consume(move r)','conditional right operand cannot consume owner'),
            ('true || consume(move r)','conditional right operand cannot consume owner')]:
            self.source.write_text(prefix+'export fn main()->i32{using r=make();if '+expr+' {return 0;}return 0;}')
            self.assertIn(diagnostic.encode(),self.cmd('check',self.source,code=1).stderr)
        self.build(prefix+'export fn main()->i32{using r=make();if consume(move r) && true {return 0;}return 2;}')
        self.assertEqual(self.run_native().returncode,0)
        self.source.write_text('import io "std:io"; export fn moraine_main(argc:i32)->i32 {if false && io.println("never")==0 {return 1;}return 0;}')
        (self.root/'moraine.json').write_text(json.dumps({'version':1,'name':'logic','entry':'logic.mor','capabilities':[]}))
        self.assertIn(b'stdout',self.cmd('project','lock','--project',self.root,code=1).stderr)
        (self.root/'moraine.json').write_text(json.dumps({'version':1,'name':'logic','entry':'logic.mor','capabilities':['stdout']}))
        self.cmd('project','lock','--project',self.root)
        self.assertEqual(self.cmd('project','run','--locked','--project',self.root).stdout,b'')

    def test_chinese_operators_and_mapped_diagnostic(self):
        zh=self.root/'logic.zh'
        zh.write_text('''函数 主() 返回 整数
    若 假 且 1 / 0 == 2
        返回 1
    若 真 或 假 且 假
        若 真 && !假
            输出 "短路成功"
            返回 0
    返回 2
''')
        self.assertEqual(self.cmd('zh','run',zh).stdout,'短路成功\n'.encode())
        lowered=self.cmd('zh','transpile',zh).stdout
        self.assertIn(b'&&',lowered);self.assertIn(b'||',lowered)
        self.source.write_bytes(lowered)
        self.cmd('fmt',self.source);formatted=self.source.read_bytes()
        self.cmd('fmt',self.source);self.assertEqual(self.source.read_bytes(),formatted)
        self.cmd('check',self.source)
        zh.write_text('函数 主() 返回 整数\n    若 真 且 2\n        返回 0\n    返回 1\n')
        bad=self.cmd('zh','check',zh,code=1)
        self.assertIn(b'logic.zh:2:',bad.stderr)
        self.assertIn(b'expected bool',bad.stderr)

    def test_lsp_error_recovery_and_rule_highlights(self):
        client=Client(self.root);self.addCleanup(client.stop);client.init(self.root)
        source='export fn main()->i32{if true && 1 {return 0;}return 1;}'
        client.open(self.source,source)
        self.assertTrue(any('expected bool' in d['message'] for d in client.diag(self.source,1)))
        client.change(self.source,2,{'text':source.replace('&& 1','&& (1==1)')})
        self.assertEqual(client.diag(self.source,2),[])
        import re
        for name,words in [('moraine',('&&','||')),('moraine-zh',('&&','||','且','或'))]:
            grammar=json.loads((ROOT/'editors/vscode/syntaxes'/f'{name}.tmLanguage.json').read_text())
            operator=next(p['match'] for p in grammar['patterns'] if p.get('name','').startswith('keyword.operator'))
            for word in words:self.assertIsNotNone(re.fullmatch(operator,word))
