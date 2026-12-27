"""Native user-supplied Chinese argv, state transitions and exact Unicode."""
import hashlib
import json
import pathlib
import random
import shutil
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/"moraine"
SAMPLE=ROOT/"examples/chinese/pet-state.zh"
EVENTS=("聊天","合成回复","失败","重试","休息","状态")
NAMES=("空闲","等待","已回复（合成）","错误")

def reference(events):
    state,energy=0,3
    trace=[]
    for event in events:
        accept=True
        if event=="状态":pass
        elif event=="聊天" and state in (0,2) and energy>0:state,energy=1,energy-1
        elif event=="合成回复" and state==1:state=2
        elif event=="失败" and state==1:state=3
        elif event=="重试" and state==3 and energy>0:state,energy=1,energy-1
        elif event=="休息" and state!=1:state,energy=0,min(3,energy+1)
        else:accept=False
        trace.extend(("接受事件" if accept else "拒绝事件",NAMES[state],str(energy)))
    return ("\n".join(trace)+"\n").encode()

class ChineseStateTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr);self.assertNotIn(b"Traceback",r.stderr);return r.stdout,r.stderr
    def run_events(self,events,source=SAMPLE,code=0):
        return self.cmd(CLI,"zh","run",source,*[x for e in events for x in ("--arg",e)],code=code)
    def source(self,text):
        p=self.root/"事件.zh";p.write_text(text);return p

    def test_real_native_cli_state_machine(self):
        events=["聊天","失败","重试","合成回复","休息"]
        self.assertEqual(self.run_events(events)[0],reference(events))
        events=["合成回复","聊天","聊天","休息","合成回复","聊天","失败","重试","失败","重试","休息"]
        self.assertEqual(self.run_events(events)[0],reference(events))
        # Exact max input, cap energy at 3.
        self.assertEqual(self.run_events(["休息"]*16)[0],reference(["休息"]*16))
        # A changed Chinese transition must change the *actual* native trajectory.
        p=self.source(SAMPLE.read_text().replace("返回 能量 - 1","返回 能量 - 2"))
        self.assertEqual(self.run_events(["聊天"],p)[0],"接受事件\n等待\n1\n".encode())

    def test_prevalidate_all_and_bound_arguments(self):
        for events in (["聊天","未知😀"],[""],["合成回复\n"],["a"*256],["聊天",";touch DO_NOT_CREATE"]):
            out,_=self.run_events(events,code=2)
            self.assertEqual(out,"未知事件：未执行任何状态变更\n".encode())
        self.assertFalse((self.root/"DO_NOT_CREATE").exists())
        self.assertIn("--arg".encode(),self.run_events([],code=2)[0])
        for events in (["休息"]*17,["中"*86],["a"*257]):
            out,err=self.run_events(events,code=1);self.assertFalse(out);self.assertIn("最多16个".encode(),err)
        self.cmd(CLI,"zh","check",SAMPLE,"--arg","聊天",code=1)
        self.cmd(CLI,"zh","run",ROOT/"examples/chinese/sum.zh","--arg","聊天",code=1)
        self.cmd(CLI,"zh","run",SAMPLE,"--serve","--arg","聊天",code=1)

    def test_exact_unicode_and_argument_index(self):
        label="你好😀é👩‍💻"
        source=self.source(f'''函数 主() 返回 整数
    输出 参数数量()
    若 参数匹配(1, "{label}")
        输出 "匹配"
    否则
        输出 "不匹配"
    若 参数匹配(-1, "")
        返回 9
    若 参数匹配(99, "")
        返回 8
    返回 0
''')
        self.assertEqual(self.run_events([label],source)[0],"1\n匹配\n".encode())
        self.assertEqual(self.run_events([label.replace("é","é")],source)[0],"1\n不匹配\n".encode())
        self.assertEqual(self.run_events([],source)[0],"0\n不匹配\n".encode())
        # No shell/eval; even a flag-shaped argument is kept as one argv token.
        self.assertEqual(self.cmd(CLI,"zh","run",source,"--arg=--serve")[0],"1\n不匹配\n".encode())

    def test_source_diagnostics_and_map(self):
        source=self.source('函数 主() 返回 整数\n    若 参数匹配(真, "中文")\n        返回 1\n    返回 0\n')
        err=self.cmd(CLI,"zh","check",source,code=1)[1].decode()
        self.assertIn(":2:",err);self.assertIn("expected i32, found bool",err)
        source=self.source('函数 数() 返回 整数\n    返回 参数数量()\n函数 主() 返回 整数\n    返回 数()\n')
        self.assertIn("仅允许在主函数".encode(),self.cmd(CLI,"zh","check",source,code=1)[1])
        source=self.source('函数 主() 返回 整数\n    若 参数匹配(1, "A\\u0000B")\n        返回 1\n    返回 0\n')
        self.assertIn("不能含NUL".encode(),self.cmd(CLI,"zh","check",source,code=1)[1])
        mapping=json.loads(self.cmd(CLI,"zh","map",SAMPLE)[0])
        text=SAMPLE.read_text().splitlines()
        self.assertEqual(mapping["version"],1)
        self.assertTrue(any("参数匹配" in text[s["source"][0]-1][s["source"][1]-1:s["source"][2]-1] for s in mapping["spans"]))

    def test_send_message_is_distinct_bounded_data(self):
        for text,category in (("你好",1),("谢谢",2),("失败",3),("发送",3),("你好😀é👩‍💻",3),("x"*256,3),("--serve",3),(";<script>",3)):
            out,_=self.cmd(CLI,"zh","run",SAMPLE,"--arg","发送","--arg="+text,"--arg","合成回复")
            self.assertEqual(out,f"接受事件\n等待\n2\n{category}\n接受事件\n已回复（合成）\n2\n".encode())
        # An event-shaped message cannot mutate the state separately; reject before any partial trace.
        for text in ("","\n","A\rB","\u0085","A\u2028B","A\u202eB","A\u2067B"):
            out,_=self.cmd(CLI,"zh","run",SAMPLE,"--arg","聊天","--arg","发送","--arg="+text,code=2)
            self.assertEqual(out,"无效消息：未执行任何状态变更\n".encode())
        out,_=self.run_events(["聊天","发送"],code=2)
        self.assertEqual(out,"无效消息：未执行任何状态变更\n".encode())
        out,_=self.run_events(["聊天","发送","你好"])
        self.assertEqual(out,"接受事件\n等待\n2\n拒绝事件\n等待\n2\n0\n".encode())
        p=self.source('函数 主() 返回 整数\n    若 参数文本有效(真)\n        返回 1\n    返回 0\n')
        self.assertIn(b"expected i32, found bool",self.cmd(CLI,"zh","check",p,code=1)[1])

    def test_random_reference_compiled_once(self):
        # Same real native artifact, deterministic varied input against independent model.
        mor=self.root/"state.mor";mor.write_bytes(self.cmd(CLI,"zh","transpile",SAMPLE)[0])
        exe=self.root/"state";self.cmd(CLI,"build",mor,"-o",exe)
        rng=random.Random(68)
        for events in ([e] for e in EVENTS):
            self.assertEqual(self.cmd(exe,*events)[0],reference(events))
        for _ in range(100):
            events=[rng.choice(EVENTS) for _ in range(rng.randrange(1,17))]
            self.assertEqual(self.cmd(exe,*events)[0],reference(events))
        self.cmd(exe,*["休息"]*17,code=2)

    def test_locked_project_explicit_args_capability(self):
        fixture=ROOT/"examples/zh-package-demo"
        app=self.root/"app";lib=self.root/"petmath"
        shutil.copytree(fixture/"app",app);shutil.copytree(fixture/"petmath",lib)
        source=app/"main.zh";entry=app/"main.mor";manifest=app/"moraine.json"
        source.write_text('导入 数学 "pkg:petmath"\n函数 主() 返回 整数\n    若 参数匹配(1, "聊天")\n        输出 数学.score(10)\n    返回 0\n')
        archive=self.root/"pet.morpkg";self.cmd(CLI,"package","pack","--project",lib,"-o",archive)
        entry.write_bytes(self.cmd(CLI,"zh","lower","--project",app,source)[0])
        self.cmd(CLI,"package","install","--project",app,"--alias","petmath",archive)
        self.assertIn(b"missing capabilities",self.cmd(CLI,"project","lock","--project",app,code=1)[1])
        config=json.loads(manifest.read_text());config["capabilities"].append("args");manifest.write_text(json.dumps(config))
        self.cmd(CLI,"project","lock","--project",app)
        snapshot=lambda:{str(p.relative_to(app)):hashlib.sha256(p.read_bytes()).hexdigest() for p in app.rglob("*") if p.is_file()}
        before=snapshot()
        command=[CLI,"zh","run","--project",app,"--locked",source,"--arg","聊天"]
        self.assertEqual(self.cmd(*command)[0],b"25\n")
        self.assertEqual(snapshot(),before)
        self.assertFalse((app/".moraine").exists())
        source.write_text(source.read_text().replace("score(10)","score(20)"))
        self.assertIn("已锁入口不一致".encode(),self.cmd(*command,code=1)[1])
        source.write_text(source.read_text().replace("score(20)","score(10)"))
        config["capabilities"].remove("args");manifest.write_text(json.dumps(config))
        self.cmd(*command,code=1)
