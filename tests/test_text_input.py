"""Real typed native text reads and deterministic Chinese borrow/result mappings."""
import hashlib
import json
import os
import pathlib
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/"moraine"

class TextInputTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0):
        p=subprocess.run([str(x) for x in args],capture_output=True,cwd=self.root,timeout=45)
        self.assertEqual(p.returncode,code,p.stderr);self.assertNotIn(b"Traceback",p.stderr);return p.stdout,p.stderr
    def file(self,name,source):
        p=self.root/name;p.write_text(source);return p
    def run_zh(self,source,*args,code=0):
        return self.cmd(CLI,"zh","run",source,*["--arg="+x for x in args],code=code)

    def test_native_atomic_read_errors_and_reference(self):
        src=self.file("read.mor",'''import cli "std:cli";
import io "std:io";
fn read(argc:i32,cap:u32)->i32 {
    using dst=alloc_u8(cap);
    if !buffer_ok(dst) {return 91;}
    var i:u32=0u32;
    while i<cap {dst[i]=170u8;i=i+1u32;}
    match cli.read_text_arg(argc,1,borrow mut dst) {
        ok(n) {
            i=n;
            while i<cap {if dst[i]!=170u8 {return 92;} i=i+1u32;}
            using text=string_utf8();
            if !str_append(text,borrow dst,n) {return 93;}
            using moved=move text;
            match io.write_chunk(1,borrow moved,len(moved)) {ok(k){return io.flush(1);} err(e){return 94;}}
        }
        err(e) {
            i=0u32;
            while i<cap {if dst[i]!=170u8 {return 95;} i=i+1u32;}
            if io.write_u64(1,widen_u64(widen_u32(e)))!=0 {return 96;}
            return io.flush(1);
        }
    }
}
export fn moraine_main(argc:i32)->i32 {
    if io.arg_is(2,"small") {return read(argc,1u32);}
    return read(argc,256u32);
}
''')
        exe=self.root/"read";self.cmd(CLI,"build",src,"-o",exe)
        self.assertEqual(self.cmd(exe)[0],b"1")
        for data,error in [("",b"3"),("a"*257,b"2"),("中",b"7"),("\n",b"5"),("\u0085",b"5"),("\u202e",b"5"),("\ufeff",b"5")]:
            args=[data,"small"] if error==b"7" else [data]
            self.assertEqual(self.cmd(exe,*args)[0],error)
        for raw in [b"\xc0\x80",b"\xed\xa0\x80",b"\xf4\x90\x80\x80",b"\xf0\x9f"]:
            p=subprocess.run([os.fsencode(exe),raw],capture_output=True,timeout=5);self.assertEqual((p.returncode,p.stdout),(0,b"4"))
        rng=random.Random(71)
        for data in ["你好😀é👩‍💻","x"*256,"a","é","é"]+["".join(rng.choices("A中😀é👩‍💻",k=rng.randrange(1,30))) for _ in range(40)]:
            self.assertEqual(self.cmd(exe,data)[0],data.encode())

    def test_chinese_owner_result_append_failure_and_scopes(self):
        source=self.file("文本.zh",'''函数 中转(内容: 借用 文本) 返回 结果<无符号整数, 字节>
    返回 大小(借用 内容)
函数 大小(内容: 借用 文本) 返回 结果<无符号整数, 字节>
    返回 成功<无符号整数, 字节>(字节数(内容))
函数 主() 返回 整数
    设 文本值: 文本 = "前缀："
    设 读取: 结果<无符号整数, 字节> = 追加参数文本(1, 文本值)
    匹配 读取
        成功 数
            若 数 == 0u32
                返回 9
        失败 原因
            输出 文本值
            若 原因 == 1u8
                返回 2
            若 原因 == 3u8
                返回 3
            若 原因 == 5u8
                返回 5
            返回 6
    匹配 中转(借用 文本值)
        成功 数
            若 数 != 字节数(文本值)
                返回 8
        失败 原因
            返回 7
    输出 文本值
    返回 0
''')
        text="你好😀é👩‍💻"
        self.assertEqual(self.run_zh(source,text)[0],("前缀："+text+"\n").encode())
        for args,code in [((),2),(("",),3),(("中\n",),5)]:
            self.assertEqual(self.run_zh(source,*args,code=code)[0],"前缀：\n".encode())
        mor=self.file("lowered.mor",self.cmd(CLI,"zh","transpile",source)[0].decode())
        self.cmd(CLI,"fmt",mor);self.cmd(CLI,"fmt","--check",mor)
        exe=self.root/"lowered";self.cmd(CLI,"build",mor,"-o",exe)
        self.assertEqual(self.cmd(exe,text)[0],("前缀："+text+"\n").encode())
        mapping=json.loads(self.cmd(CLI,"zh","map",source)[0]);self.assertEqual(mapping["version"],1)
        rows=source.read_text().splitlines()
        self.assertTrue(any("追加参数文本" in rows[s["source"][0]-1][s["source"][1]-1:s["source"][2]-1] for s in mapping["spans"]))

    def test_borrow_and_typed_result_rejections(self):
        examples=[
          ('函数 坏(x: 借用 文本) 返回 整数\n    x += "a"\n    返回 0\n函数 主() 返回 整数\n    返回 0\n',"只读借用文本"),
          ('函数 坏(x: 借用 文本) 返回 借用 文本\n    返回 借用 x\n函数 主() 返回 整数\n    返回 0\n',"不能存储或返回"),
          ('函数 坏(x: 借用 文本) 返回 整数\n    设 y: 整数 = x\n    返回 y\n函数 主() 返回 整数\n    返回 0\n',"cannot be copied"),
          ('函数 坏() 返回 结果<整数, 字节>\n    返回 成功<整数, 字节>(真)\n函数 主() 返回 整数\n    返回 0\n',"expected i32, found bool"),
          ('函数 主() 返回 整数\n    匹配 成功<整数, 字节>(1)\n        成功 n\n            返回 0\n',"必须按顺序"),
          ('函数 主() 返回 整数\n    匹配 成功<整数, 字节>(1)\n        成功 n\n            返回 0\n        成功 n\n            返回 1\n',"应为 失败"),
          ('函数 主() 返回 整数\n    设 x: 文本 = ""\n    设 r: 结果<无符号整数, 字节> = 追加参数文本(真, x)\n    返回 0\n',"expected i32, found bool"),
          ('函数 主() 返回 整数\n    设 x: 文本 = ""\n    设 r: 结果<整数, 字节> = 追加参数文本(1, x)\n    返回 0\n',"明确结果"),
          ('函数 主() 返回 整数\n    若 真\n        设 x: 文本 = "a"\n    返回 字节数(x)\n',"具名拥有文本")
        ]
        for text,want in examples:
            src=self.file("错误.zh",text)
            out,err=self.cmd(CLI,"zh","check",src,code=1)
            self.assertFalse(out);self.assertIn(want,err.decode())
            self.assertIn(str(src)+":",err.decode())

    def test_real_native_fault_cleanup_and_append_transaction(self):
        source=self.file("fault.zh",'''函数 主() 返回 整数
    设 内容: 文本 = "P"
    设 读取: 结果<无符号整数, 字节> = 追加参数文本(1, 内容)
    匹配 读取
        成功 数
            输出 内容
            返回 0
        失败 原因
            输出 内容
            若 原因 == 6u8
                返回 6
            若 原因 == 8u8
                返回 8
            返回 9
''')
        mor=self.file("fault.mor",self.cmd(CLI,"zh","transpile",source)[0].decode())
        ir=self.cmd(CLI,"ir",mor)[0].decode()
        for symbol in ["calloc","free"]:ir=ir.replace("@"+symbol+"(","@fixture_"+symbol+"(")
        llvm=self.file("fault.ll",ir);obj=self.root/"fault.o"
        if os.environ.get("MORAINE_LLVM_LIBRARY"):
            sys.path.insert(0,str(ROOT))
            try:
                from moraine_llvm import emit_object
                emit_object(os.environ["MORAINE_LLVM_LIBRARY"],llvm,obj,re.search(r'target triple = "([^"]+)"',ir)[1],pic=True)
            finally:sys.path.pop(0)
        else:self.cmd("clang","-c",llvm,"-o",obj)
        vector=self.root/"vector.o"
        self.cmd("cc","-Dmalloc=fixture_malloc","-Dcalloc=fixture_calloc","-Drealloc=fixture_realloc","-Dfree=fixture_free","-c",ROOT/"stdlib/vector.c","-o",vector)
        harness=self.file("alloc.c",'''#include <stdlib.h>
#include <string.h>
#include <stdint.h>
static void *live[32];static int registered,ca,re,bad,count;
static void verify(void){if(bad||count)_Exit(99);}
static void start(void){if(!registered){registered=1;atexit(verify);}}
static int slot(void*p){if(!p)return -1;for(int i=0;i<32;i++)if(live[i]==p)return i;return -1;}
static void* track(void*p){if(!p)return p;for(int i=0;i<32;i++)if(!live[i]){live[i]=p;count++;return p;}bad=1;return p;}
static int mode(const char*s){const char*v=getenv("MORAINE_INPUT_FIXTURE");return v && !strcmp(v,s);}
void *fixture_malloc(size_t n){start();return track(malloc(n));}
void *fixture_calloc(size_t n,size_t z){start();if(++ca==2&&mode("scratch"))return NULL;return track(calloc(n,z));}
void *fixture_realloc(void*p,size_t n){start();if(++re==2&&mode("append"))return NULL;int i=slot(p);if(p&&i<0){bad=1;return NULL;}void*q=realloc(p,n);if(q){if(i>=0)live[i]=q;else track(q);}return q;}
void fixture_free(void*p){if(!p)return;int i=slot(p);if(i<0){bad=1;return;}live[i]=NULL;count--;free(p);}
''')
        exe=self.root/"fault";self.cmd("cc",harness,obj,vector,ROOT/"stdlib/host.c","-o",exe)
        text="x"*128
        for mode,c,out in [("ok",0,"P"+text),("scratch",6,"P"),("append",8,"P")]:
            p=subprocess.run([str(exe),text],env={**os.environ,"MORAINE_INPUT_FIXTURE":mode},capture_output=True,timeout=5)
            self.assertEqual((p.returncode,p.stdout),(c,(out+"\n").encode()),p.stderr)

    def test_native_lsp_signature_completion_and_zh_grammar(self):
        from test_lsp import Client,p
        source='import cli "std:cli"; export fn moraine_main(argc:i32)->i32 {using b=alloc_u8(16u32);match cli.read_text_arg(argc,1,borrow mut b){ok(n){return 0;}err(e){return 1;}}}'
        path=self.file("lsp.mor",source);client=Client(self.root)
        self.addCleanup(client.stop);client.init(self.root);client.open(path,source)
        self.assertEqual(client.diag(path,1),[])
        completions=client.ask("completion",path,p(source,"read_text_arg",5))["result"]
        self.assertIn("read_text_arg",[item["label"] for item in completions])
        hover=client.ask("hover",path,p(source,"read_text_arg",3))["result"]
        self.assertIn("outcome<u32,u8>",str(hover))
        cfg=json.loads((ROOT/"editors/vscode/package.json").read_text())
        self.assertIn(".zh",[x for lang in cfg["contributes"]["languages"] for x in lang["extensions"]])
        grammar=json.loads((ROOT/"editors/vscode/syntaxes/moraine-zh.tmLanguage.json").read_text())
        patterns=[re.compile(g["match"]) for g in grammar["patterns"] if g.get("name","").startswith(("keyword.control","storage.type","support.function"))]
        for keyword in ["匹配","成功","失败","结果","借用","追加参数文本","字节数"]:
            self.assertTrue(any(g.search(keyword) for g in patterns))
            self.assertFalse(any(g.search(keyword+"率") for g in patterns))

    def test_two_locked_independent_packages(self):
        fixture=ROOT/"examples/zh-text-input";project=self.root/"project";shutil.copytree(fixture,project)
        app=project/"app";src=app/"main.zh";lowered=app/"main.mor"
        lowered.write_bytes(self.cmd(CLI,"zh","lower","--project",app,src)[0])
        for name in ("textcheck","textmeasure"):
            archive=project/(name+".morpkg")
            self.cmd(CLI,"package","pack","--project",project/name,"-o",archive)
            self.cmd(CLI,"package","install","--project",app,"--alias",name,archive)
        self.cmd(CLI,"project","lock","--project",app)
        snapshot=lambda:{str(p.relative_to(app)):hashlib.sha256(p.read_bytes()).hexdigest() for p in app.rglob("*") if p.is_file()}
        before=snapshot()
        command=[CLI,"zh","run","--project",app,"--locked",src]
        text="你好😀é👩‍💻"
        self.assertEqual(self.cmd(*command,"--arg="+text)[0],(text+"\n"+str(len(text))+"\n").encode())
        for args,c,expected in [((),2,"缺失"),(("--arg=",),4,"空文本"),(("--arg=\n",),6,"不允许的控制字符")]:
            self.assertEqual(self.cmd(*command,*args,code=c)[0],(expected+"\n").encode())
        self.assertEqual(snapshot(),before)
        self.assertFalse((app/".moraine").exists())
        config=json.loads((app/"moraine.json").read_text());config["capabilities"].remove("heap")
        (app/"moraine.json").write_text(json.dumps(config))
        self.assertIn(b"heap",self.cmd(CLI,"project","lock","--project",app,code=1)[1])
        self.cmd(*command,"--arg="+text,code=1)
        config["capabilities"].append("heap");config["capabilities"].remove("args")
        (app/"moraine.json").write_text(json.dumps(config))
        self.assertIn(b"args",self.cmd(CLI,"project","lock","--project",app,code=1)[1])
        self.cmd(*command,"--arg="+text,code=1)
