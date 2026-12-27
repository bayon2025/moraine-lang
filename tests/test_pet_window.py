"""Actual AppKit hidden buttons and native engine process lifecycle (Mac only)."""
import importlib.util
import os
import pathlib
import platform
import re
import subprocess
import tempfile
import time
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
BUILD=ROOT/"examples/pet-window/build.py"

@unittest.skipUnless(platform.system()=="Darwin","AppKit window is Mac-only")
class PetWindowTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
        spec=importlib.util.spec_from_file_location("pet_builder",BUILD)
        self.builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.builder)
    def launch(self,app,*args,expected=0,timeout=20):
        p=subprocess.run([str(app/"Contents/MacOS/MorainePet"),*map(str,args)],capture_output=True,text=True,timeout=timeout)
        self.assertEqual(p.returncode,expected,p.stderr)
        pids=[int(x) for x in re.findall(r"test-child-pid=(\d+)",p.stdout)]
        self.assertTrue(pids,p.stdout)
        for pid in pids:
            with self.assertRaises(ProcessLookupError):os.kill(pid,0)
        return p
    def test_real_signed_hidden_window_and_native_roundtrip(self):
        app=self.root/"Pet.app";self.builder.build(app)
        subprocess.run(["codesign","--verify","--strict","--deep",str(app)],check=True,timeout=10)
        png=self.root/"view.png"
        r=self.launch(app,"--self-test",png)
        self.assertIn("PASS native AppKit button sequence",r.stdout)
        self.assertIn("animation, native chat, cancelled timers",r.stdout)
        self.assertIn("timers-stopped=true",r.stdout)
        a=(self.root/"view-tick0.png").read_bytes();b=(self.root/"view-tick1.png").read_bytes()
        self.assertNotEqual(a,b)
        self.assertEqual(len({(self.root/f"view-{state}.png").read_bytes() for state in ("idle","waiting","error","reply","rest")}),5)
        self.assertTrue(png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(png.stat().st_size,10000)
        self.assertEqual((app/"Contents/Resources/pet-state.zh").read_bytes(),(ROOT/"examples/chinese/pet-state.zh").read_bytes())
        with self.assertRaises(ValueError):self.builder.build(app)
        # Only this temporary test bundle is tampered. Host must reject before spawn.
        with (app/"Contents/Resources/PetEngine").open("ab") as f:f.write(b"tamper")
        probe=subprocess.run([str(app/"Contents/MacOS/MorainePet"),"--self-test",str(self.root/"tamper.png")],capture_output=True,text=True,timeout=10)
        self.assertEqual(probe.returncode,1,probe.stderr)
        self.assertNotIn("test-child-pid=",probe.stdout)
        self.assertFalse((self.root/"tamper.png").exists())
    def test_actual_timeout_and_cancel_reap(self):
        # Independent synthetic native engine: endless deterministic loop without output.
        source=self.root/"endless.zh"
        source.write_text("函数 主() 返回 整数\n    设 n: 整数 = 0\n    当 真\n        n = 0\n    返回 n\n")
        app=self.root/"Timeout.app";self.builder.build(app,source=source)
        start=time.monotonic();r=self.launch(app,"--self-test",self.root/"none.png",expected=1)
        elapsed=time.monotonic()-start
        self.assertGreaterEqual(elapsed,4.9);self.assertLess(elapsed,12)
        self.assertIn("FAIL: initial native state",r.stderr)
        self.assertFalse((self.root/"none.png").exists())
        start=time.monotonic();cancel=self.launch(app,"--self-test-cancel");self.assertIn("timers-stopped=true",cancel.stdout)
        self.assertLess(time.monotonic()-start,5)
    def test_real_excess_output_reaped(self):
        source=self.root/"excess.zh"
        source.write_text('函数 主() 返回 整数\n    当 真\n        输出 "'+"A"*256+'"\n    返回 0\n')
        app=self.root/"Excess.app";self.builder.build(app,source=source)
        r=self.launch(app,"--self-test",self.root/"none.png",expected=1)
        self.assertIn("FAIL: initial native state",r.stderr)
        self.assertFalse((self.root/"none.png").exists())
