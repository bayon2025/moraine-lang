"""Explicit cooperative compare-and-replace with exact old bytes."""
import json
import os
import pathlib
import shutil
import stat
import subprocess
import tempfile
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/'moraine'
class AtomicUpdateTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup)
        self.root=pathlib.Path(td.name).resolve();self.dst=self.root/'out';self.dst.mkdir()
    def cmd(self,*args,code=0):
        r=subprocess.run([a if isinstance(a,bytes) else str(a) for a in args],cwd=self.root,capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr);return r.stdout
    def target(self,name='report',data=b'old'):
        p=self.dst/name;p.write_bytes(data);p.chmod(0o600);return p
    def clean(self):self.assertFalse(list(self.dst.glob('.moraine-stage-*')))
    def test_native_version_permissions_and_race(self):
        p=self.root/'project';shutil.copytree(ROOT/'examples/morupdate',p)
        self.cmd(CLI,'project','lock','--project',p);self.cmd(CLI,'project','test','--locked','--project',p)
        exe=pathlib.Path(self.cmd(CLI,'project','build','--locked','--project',p).decode().strip())
        target=self.target('报告😀.txt','原始😀'.encode())
        self.assertEqual(self.cmd(exe,self.dst,target.name,'原始😀','新内容'),b'updated\n')
        self.assertEqual(target.read_bytes(),'新内容'.encode());self.assertEqual(stat.S_IMODE(target.stat().st_mode),0o600)
        self.cmd(exe,self.dst,target.name,'原始😀','bad',code=4)
        self.assertEqual(target.read_bytes(),'新内容'.encode())
        self.cmd(exe,self.dst,target.name,'新内容','');self.assertEqual(target.read_bytes(),b'')
        self.cmd(exe,self.dst,target.name,'','next')
        racers=[subprocess.Popen([exe,self.dst,target.name,'next',v],stdout=subprocess.PIPE,stderr=subprocess.PIPE) for v in ('a'*4000,'b'*4000)]
        for child in racers:child.communicate(timeout=10)
        self.assertEqual(sum(c.returncode==0 for c in racers),1)
        self.assertIn(target.read_bytes(),[b'a'*4000,b'b'*4000])
        self.target('public').chmod(0o644)
        self.target('hard');os.link(self.dst/'hard',self.dst/'peer')
        (self.dst/'link').symlink_to(target);(self.dst/'dir').mkdir();os.mkfifo(self.dst/'pipe')
        for bad in ('public','hard','link','dir','pipe','missing','../escape','a/b'):
            self.cmd(exe,self.dst,bad,'old','new',code=4)
        self.cmd(exe,self.dst,b'invalid-\xff','x','y',code=2)
        self.cmd(exe,self.dst,target.name,b'\xff','y',code=2)
        self.clean()
        cfg=json.loads((p/'moraine.json').read_text())
        report=json.loads(self.cmd(CLI,'project','capabilities','--project',p))
        self.assertIn('file.read',report['required']);self.assertIn('file.write',report['required'])
        for cap in ('file.read','file.write'):
            c={**cfg,'capabilities':[v for v in cfg['capabilities'] if v!=cap]};(p/'moraine.json').write_text(json.dumps(c))
            r=subprocess.run([CLI,'project','check','--project',p],capture_output=True)
            self.assertEqual(r.returncode,1);self.assertIn(('missing capabilities: '+cap).encode(),r.stderr)
    def test_cooperative_lock_version_conflict_and_fault(self):
        s=self.root/'probe.c';s.write_text(r'''
#include <stdio.h>
#include <stdint.h>
#include <unistd.h>
#include <errno.h>
#include <sys/stat.h>
static int fail;
int fixture_renameat(int a,const char *b,int c,const char *d){
    (void)a;(void)b;(void)c;(void)d;
    if(fail){errno=EIO;return -1;} errno=EIO;return -1;
}
extern int32_t moraine_fs_root_arg(int32_t);
extern int32_t moraine_fs_close(int32_t);
extern int32_t moraine_fs_atomic_update_begin(int32_t,int32_t,int32_t);
extern int32_t moraine_fs_atomic_write(int32_t,uint64_t);
extern int32_t moraine_fs_atomic_commit(int32_t);
extern int32_t moraine_fs_atomic_abort(int32_t);
int32_t moraine_main(int32_t argc) {
    int32_t d=moraine_fs_root_arg(1);
    int32_t a=moraine_fs_atomic_update_begin(d,2,3);
    if(a<0) return 1;
    if(moraine_fs_atomic_update_begin(d,2,3)>=0) return 2;
    if(moraine_fs_atomic_write(a,65)) return 3;
    // Noncooperating changed bytes at the same pathname: precommit check detects it.
    FILE *f=fopen("out/report","wb");if(!f) return 4;
    if(fputs("new",f)<0 || fclose(f)) return 5;
    if(moraine_fs_atomic_commit(a)!=-4) return 6;
    a=moraine_fs_atomic_update_begin(d,2,4);
    if(a<0 || moraine_fs_atomic_write(a,66)) return 7;
    fail=1;
    if(moraine_fs_atomic_commit(a)>=0) return 8;
    a=moraine_fs_atomic_update_begin(d,2,4);
    if(a<0 || moraine_fs_atomic_abort(a)) return 9;
    a=moraine_fs_atomic_update_begin(d,2,4);
    if(a<0 || moraine_fs_atomic_write(a,256)>=0 || moraine_fs_atomic_commit(a)>=0) return 10;
    return moraine_fs_close(d);
}
''')
        target=self.target();exe=self.root/'probe'
        self.cmd(os.environ.get('CC','cc'),'-Drenameat=fixture_renameat',ROOT/'stdlib/host.c',s,'-o',exe)
        self.cmd(exe,self.dst,'report','old','new')
        self.assertEqual(target.read_bytes(),b'new');self.clean()
