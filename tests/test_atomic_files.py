"""Atomic creation, real native output, collision and fault-injected cleanup."""
import json
import os
import pathlib
import shutil
import stat
import subprocess
import tempfile
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/'moraine'
class AtomicTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup)
        self.root=pathlib.Path(td.name).resolve();self.dst=self.root/'out';self.dst.mkdir()
    def cmd(self,*args,code=0):
        r=subprocess.run([a if isinstance(a,bytes) else str(a) for a in args],cwd=self.root,capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr)
        return r.stdout
    def clean(self):
        self.assertFalse(list(self.dst.glob('.moraine-stage-*')))
    def test_native_and_capability(self):
        p=self.root/'project';shutil.copytree(ROOT/'examples/morproduce',p)
        self.cmd(CLI,'project','lock','--project',p);self.cmd(CLI,'project','test','--locked','--project',p)
        exe=pathlib.Path(self.cmd(CLI,'project','build','--locked','--project',p).decode().strip())
        name='报告😀.txt';payload='中文\n😀e\u0301'
        self.assertEqual(self.cmd(exe,self.dst,name,payload),b'published\n')
        target=self.dst/name;self.assertEqual(target.read_bytes(),payload.encode())
        self.assertEqual(stat.S_IMODE(target.stat().st_mode),0o600)
        self.cmd(exe,self.dst,name,'overwrite',code=4);self.assertEqual(target.read_bytes(),payload.encode())
        (self.dst/'link').symlink_to(target);(self.dst/'dir').mkdir();os.mkfifo(self.dst/'pipe')
        for bad in ('link','dir','pipe','../bad','a/b','.','..','.moraine-stage-bad'):
            self.cmd(exe,self.dst,bad,'x',code=4)
        self.cmd(exe,self.dst,b'bad-\xff','x',code=2)
        self.cmd(exe,self.dst,'bad',b'\xff',code=2)
        self.cmd(exe,self.dst,'empty','');self.assertEqual((self.dst/'empty').read_bytes(),b'')
        alias=self.root/'alias';alias.symlink_to(self.dst)
        self.cmd(exe,alias,'new','x',code=3)
        if os.geteuid()!=0:
            self.dst.chmod(0o500)
            try:self.cmd(exe,self.dst,'denied','x',code=4)
            finally:self.dst.chmod(0o700)
        # Two actual processes targeting the same missing file; exactly one complete winner.
        racers=[subprocess.Popen([exe,self.dst,'race',value],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                for value in ('a'*4000,'b'*4000)]
        for child in racers:child.communicate(timeout=10)
        self.assertEqual(sum(child.returncode==0 for child in racers),1)
        self.assertIn((self.dst/'race').read_bytes(),(b'a'*4000,b'b'*4000))
        self.clean()
        report=json.loads(self.cmd(CLI,'project','capabilities','--project',p))
        self.assertIn('file.write',report['required']);self.assertNotIn('file.read',report['required'])
        config=json.loads((p/'moraine.json').read_text());config['capabilities'].remove('file.write');(p/'moraine.json').write_text(json.dumps(config))
        r=subprocess.run([CLI,'project','check','--project',p],capture_output=True)
        self.assertEqual(r.returncode,1);self.assertIn(b'missing capabilities: file.write',r.stderr)
    def test_race_fault_limit_and_cleanup(self):
        s=self.root/'probe.c';s.write_text(r'''
#include <stdio.h>
#include <stdint.h>
#include <unistd.h>
#include <errno.h>
static int fail_sync;
int fixture_fsync(int fd){if(fail_sync){errno=EIO;return -1;}return 0;}
extern int32_t moraine_fs_root_arg(int32_t);
extern int32_t moraine_fs_close(int32_t);
extern int32_t moraine_fs_atomic_begin(int32_t,int32_t);
extern int32_t moraine_fs_atomic_write(int32_t,uint64_t);
extern int32_t moraine_fs_atomic_commit(int32_t);
extern int32_t moraine_fs_atomic_abort(int32_t);
int32_t moraine_main(int32_t argc) {
    int32_t d=moraine_fs_root_arg(1);
    int32_t a=moraine_fs_atomic_begin(d,2),b=moraine_fs_atomic_begin(d,2);
    if(a<0 || b<0 || a==b) return 1;
    if(moraine_fs_atomic_write(a,65) || moraine_fs_atomic_write(b,66)) return 2;
    if(moraine_fs_atomic_commit(a)!=0) return 3;
    if(moraine_fs_atomic_commit(b)!=-4 || moraine_fs_atomic_write(a,1)>=0) return 4;
    int32_t c=moraine_fs_atomic_begin(d,3);
    if(c<0 || moraine_fs_atomic_write(c,1)) return 5;
    fail_sync=1;
    if(moraine_fs_atomic_commit(c)>=0) return 6;
    fail_sync=0;
    c=moraine_fs_atomic_begin(d,3);
    if(c<0) return 7;
    if(moraine_fs_atomic_write(c,256)>=0 || moraine_fs_atomic_commit(c)>=0) return 8;
    c=moraine_fs_atomic_begin(d,3);
    if(c<0) return 9;
    for(int i=0;i<1048576;i++) if(moraine_fs_atomic_write(c,1)) return 10;
    if(moraine_fs_atomic_write(c,1)>=0 || moraine_fs_atomic_commit(c)>=0) return 11;
    c=moraine_fs_atomic_begin(d,3);
    if(c<0 || moraine_fs_atomic_abort(c)) return 12;
    c=moraine_fs_atomic_begin(d,3);
    if(c<0 || moraine_fs_atomic_write(c,1)) return 13;
    // Normal process return cleans active transaction even after directory close.
    return moraine_fs_close(d);
}
''')
        exe=self.root/'probe';self.cmd(os.environ.get('CC','cc'),'-Dfsync=fixture_fsync',ROOT/'stdlib/host.c',s,'-o',exe)
        self.cmd(exe,self.dst,'complete','failed')
        self.assertEqual((self.dst/'complete').read_bytes(),b'A')
        self.assertFalse((self.dst/'failed').exists());self.clean()
