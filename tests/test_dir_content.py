"""Read-only directory-relative files, synthetic race and resource checks."""
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'
class DirContentTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup)
        self.root=pathlib.Path(td.name).resolve()
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr)
        return r.stdout if code==0 else r.stderr
    def test_native_summary_caps_limits_and_links(self):
        p=self.root/'project';shutil.copytree(ROOT/'examples/mordirstat',p)
        self.cmd(CLI,'project','lock','--project',p)
        self.cmd(CLI,'project','test','--locked','--project',p)
        exe=pathlib.Path(self.cmd(CLI,'project','build','--locked','--project',p).decode().strip())
        tree=self.root/'tree';tree.mkdir()
        (tree/'中文😀.txt').write_bytes(b'a\x00\xff\n')
        (tree/'e.txt').write_bytes(b'')
        (tree/'sub.txt').mkdir()
        (tree/'sub.txt'/'hidden.txt').write_bytes(b'not counted')
        (tree/'link.txt').symlink_to(tree/'中文😀.txt')
        os.mkfifo(tree/'pipe.txt')
        self.assertEqual(self.cmd(exe,tree,'.txt'),b'files=2 bytes=4 lf=1\n')
        self.assertEqual((tree/'中文😀.txt').read_bytes(),b'a\x00\xff\n')
        (tree/'big.txt').write_bytes(b'x'*1048577)
        self.cmd(exe,tree,'.txt',code=4)
        config=json.loads((p/'moraine.json').read_text())
        report=json.loads(self.cmd(CLI,'project','capabilities','--project',p))
        self.assertIn('file.read',report['required']);self.assertNotIn('file.write',report['required'])
        config['capabilities'].remove('file.read');(p/'moraine.json').write_text(json.dumps(config))
        self.assertIn(b'missing capabilities: file.read',self.cmd(CLI,'project','check','--project',p,code=1))
    def test_handle_reuse_and_metadata(self):
        tree=self.root/'tree';tree.mkdir();leaf=tree/'data';leaf.write_bytes(b'A\n');os.utime(leaf,(1700000000,1700000000))
        src=self.root/'probe.mor';src.write_text('''import fs "std:fs";
import io "std:io";
export fn moraine_main(argc: i32) -> i32 {
    let dir:i32=fs.open_arg(1);
    if dir<0 { return 1; }
    if fs.next(dir)!=1 { return 2; }
    if fs.modified_seconds(dir)!=1700000000u64 { return 3; }
    if fs.file_size(dir)!=2u64 { return 4; }
    let a:i32=fs.open_file(dir);
    let b:i32=fs.open_file(dir);
    let c:i32=fs.open_file(dir);
    let d:i32=fs.open_file(dir);
    if a<0 { return 5; } if b<0 { return 5; } if c<0 { return 5; } if d<0 { return 5; }
    if fs.open_file(dir)>=0 { return 6; }
    if io.read_byte(a)!=65u64 { return 7; }
    if io.close(a)!=0 { return 8; }
    let e:i32=fs.open_file(dir);
    if e<0 { return 9; } if e==a { return 9; }
    if !io.is_error(io.read_byte(a)) { return 10; }
    if fs.close(dir)!=0 { return 11; }
    if io.read_byte(e)!=65u64 { return 12; }
    if fs.modified_seconds(dir)!=fs.unknown_size() { return 13; }
    if fs.open_file(dir)>=0 { return 14; }
    if io.close(b)!=0 { return 15; } if io.close(c)!=0 { return 15; } if io.close(d)!=0 { return 15; }
    return io.close(e);
}
''')
        exe=self.root/'probe';self.cmd(CLI,'build',src,'-o',exe);self.cmd(exe,tree)
    def test_deterministic_replace_denial(self):
        src=self.root/'race.c'
        src.write_text(r'''
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>
extern int32_t moraine_fs_root_arg(int32_t);
extern int32_t moraine_fs_next(int32_t);
extern int32_t moraine_fs_open_file(int32_t);
extern int32_t moraine_fs_close(int32_t);
int32_t moraine_main(int32_t argc) {
    int32_t d=moraine_fs_root_arg(1);
    if(d<0 || moraine_fs_next(d)!=1) return 1;
    if(rename("tree/data","tree/old")) return 2;
    if(argc==2) { FILE *f=fopen("tree/data","wb"); if(!f) return 3; fclose(f); }
    else if(symlink("../other","tree/data")) return 4;
    if(moraine_fs_open_file(d)!=-4) return 5;
    return moraine_fs_close(d);
}
''')
        exe=self.root/'race';self.cmd(os.environ.get('CC','cc'),ROOT/'stdlib/host.c',src,'-o',exe)
        tree=self.root/'tree';tree.mkdir();(tree/'data').write_bytes(b'one');(self.root/'other').write_bytes(b'two')
        self.cmd(exe,'tree')
        (tree/'data').unlink();(tree/'old').rename(tree/'data')
        self.cmd(exe,'tree','symlink')
