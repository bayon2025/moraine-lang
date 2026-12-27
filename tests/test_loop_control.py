"""Structured loop exits, nearest target, exact lexical drops, and Chinese diagnostics."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from test_lsp import Client,p

ROOT=Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'

class LoopControl(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve();self.src=self.root/'loop.mor'
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=60)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'))
        self.assertNotIn(b'Traceback',r.stderr)
        return r
    def native(self,source):
        self.src.write_text(source)
        binary=self.root/'loop'
        self.cmd(CLI,'build',self.src,'-o',binary)
        self.cmd(binary)
    def test_nested_nearest_target_and_terminal_branches(self):
        self.native('''export fn main()->i32 {
    var i:i32=0;var sum:i32=0;
    while i<9 {
        i=i+1;
        if i%2==0 {continue;}
        var j:i32=0;
        while j<8 {
            j=j+1;
            if j==2 {continue;}
            if j==4 {break;}
            sum=sum+i*10+j;
        }
        if i==5 {break;}
    }
    if i!=5 || sum!=192 {return 1;}
    var n:i32=0;
    while n<3 {
        n=n+1;
        if n<3 {continue;} else {break;}
    }
    if n!=3 {return 2;}
    while n<8 {
        n=n+1;
        match ok(n) {ok(x){if x==5 {break;}continue;}err(e){return 3;}}
    }
    if n!=5 {return 4;}
    while n<10 {unsafe {break;}}
    while false {continue;}
    return 0;
}''')
    def test_outside_loop_unreachable_and_affine_barriers(self):
        for snippet,message in [
            ('break;', 'break requires an enclosing while loop'),
            ('continue;', 'continue requires an enclosing while loop'),
            ('while true{break;let x:i32=0;}', 'unreachable statement'),
            ('while true{continue;return 0;}', 'unreachable statement'),
            ('while true{if true{break;}else{continue;}return 0;}', 'unreachable statement'),
            ('using outer=alloc_u8(1u32);while true{free outer;break;}', 'block that declared'),
            ('using outer=alloc_u8(1u32);while true{if true{using moved=move outer;continue;}break;}', 'block that declared'),
            ('while true{using a=alloc_u8(1u32);if true{free a;}else{} break;}', 'inconsistent ownership'),
        ]:
            with self.subTest(snippet=snippet):
                self.src.write_text('export fn main()->i32{'+snippet+'return 0;}')
                self.assertIn(message,self.cmd(CLI,'check',self.src,code=1).stderr.decode())
    def test_chinese_native_mapping_and_highlights(self):
        zh=self.root/'loop.zh'
        zh.write_text('''函数 主() 返回 整数
    设 次数: 整数 = 0
    设 总计: 整数 = 0
    当 次数 < 8
        次数 += 1
        若 次数 == 2
            继续
        若 次数 == 5
            跳出
        总计 += 次数
    若 总计 == 8 且 次数 == 5
        输出 "循环成功"
        返回 0
    返回 1
''')
        self.assertEqual(self.cmd(CLI,'zh','run',zh).stdout,'循环成功\n'.encode())
        lowered=self.cmd(CLI,'zh','transpile',zh).stdout
        self.assertRegex(lowered,rb'break\s*;');self.assertRegex(lowered,rb'continue\s*;')
        self.src.write_bytes(lowered)
        self.cmd(CLI,'fmt',self.src); first=self.src.read_bytes()
        self.cmd(CLI,'fmt',self.src);self.assertEqual(first,self.src.read_bytes())
        self.cmd(CLI,'check',self.src)
        zh.write_text('函数 主() 返回 整数\n    跳出\n    返回 0\n')
        bad=self.cmd(CLI,'zh','check',zh,code=1).stderr.decode()
        self.assertIn('loop.zh:2:',bad);self.assertIn('跳出必须位于当循环中',bad)
        for name,words in [('moraine',('break','continue')),('moraine-zh',('跳出','继续'))]:
            grammar=json.loads((ROOT/'editors/vscode/syntaxes'/f'{name}.tmLanguage.json').read_text())
            control=next(row['match'] for row in grammar['patterns'] if row.get('name','').startswith('keyword.control'))
            for word in words:self.assertIsNotNone(re.fullmatch(control,word))
        client=Client(self.root);self.addCleanup(client.stop);client.init(self.root)
        invalid='export fn main()->i32{break;return 0;}'
        client.open(self.src,invalid)
        self.assertTrue(any('enclosing while' in d['message'] for d in client.diag(self.src,1)))
        valid='export fn main()->i32{while true{break;}return 0;}'
        client.change(self.src,2,{'text':valid})
        self.assertEqual(client.diag(self.src,2),[])
        self.assertIn('innermost while',json.dumps(client.ask('hover',self.src,p(valid,'break',1))['result']))
    def test_exact_allocator_and_defer_unwind(self):
        self.src.write_text('''extern "C" fn mark(value:i32)->unit;
fn remember(v:i32)->unit {unsafe {mark(v);}}
export fn loop_case()->i32 {
    using outside=alloc_u8(1u32);if !buffer_ok(outside){return 20;}
    defer remember(90);
    var i:i32=0;
    while i<6 {
        i=i+1;
        using top=alloc_u8(1u32);if !buffer_ok(top){return 20;}
        defer remember(i*10);
        if i==1 {
            using moved=move top;
            using nested=alloc_u8(1u32);if !buffer_ok(nested){return 20;}
            defer remember(11);
            continue;
        }
        if i==3 {
            using nested=alloc_u8(1u32);if !buffer_ok(nested){return 20;}
            defer remember(33);
            break;
        }
        top[0u32]=1u8;
    }
    outside[0u32]=6u8;
    return widen_i32(outside[0u32]);
}
''')
        ir=self.cmd(CLI,'ir',self.src).stdout.decode()
        for name in ('calloc','free'):
            ir=ir.replace('@'+name+'(','@fixture_'+name+'(')
        llvm=self.root/'loop.ll';llvm.write_text(ir);obj=self.root/'loop.o'
        if os.environ.get('MORAINE_LLVM_LIBRARY'):
            import sys
            sys.path.insert(0,str(ROOT));from moraine_llvm import emit_object
            emit_object(os.environ['MORAINE_LLVM_LIBRARY'],llvm,obj,re.search(r'target triple = "([^"]+)"',ir)[1],pic=True)
        else:self.cmd('clang','-c',llvm,'-o',obj)
        harness=self.root/'harness.c';harness.write_text('''#include <stdlib.h>
#include <string.h>
static void *ptrs[32]; static int n,attempts,freed,bad,fail,steps,trace[32];
void *fixture_calloc(size_t count,size_t width){
 if (++attempts==fail) return NULL;
 void *p=calloc(count,width); if(p)ptrs[n++]=p; return p;
}
void fixture_free(void *p){
 if(!p)return; int i;for(i=0;i<n;i++)if(ptrs[i]==p)break;
 if(i==n){bad=1;return;} ptrs[i]=NULL;freed++;free(p);
}
void mark(int value){trace[steps++]=value;}
static void reset(int at){n=attempts=freed=bad=steps=0;fail=at;}
int loop_case(void);
int main(void){
 int expected[]={11,10,20,33,30,90};
 reset(0);if(loop_case()!=6||bad||n!=6||freed!=6||steps!=6||memcmp(trace,expected,sizeof expected))return 1;
 for(int i=1;i<=6;i++){reset(i);if(loop_case()!=20||bad||n!=freed||n!=i-1)return 2;}
 return 0;
}''')
        binary=self.root/'harness';self.cmd('cc',harness,obj,'-o',binary);self.cmd(binary)

if __name__=='__main__':unittest.main()
