"""Bounded native binary copy with exclusive transactional output."""
import json
import os
import pathlib
import random
import shutil
import stat
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/"moraine"

class StreamCopyTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root=pathlib.Path(td.name).resolve()
        self.dest=self.root/"dest"; self.dest.mkdir()
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=40)
        self.assertEqual(r.returncode,code,r.stderr)
        return r.stdout
    def test_native_copy_and_denials(self):
        p=self.root/"project"
        shutil.copytree(ROOT/"examples/morstreamcopy",p)
        self.cmd(CLI,"project","lock","--project",p)
        self.cmd(CLI,"project","test","--locked","--project",p)
        exe=pathlib.Path(self.cmd(CLI,"project","build","--locked","--project",p).decode().strip())
        src=self.root/"原始 😀.bin"
        rng=random.Random(59)
        samples=[b"",b"\0\xff",b"abc\r\n"] + [rng.randbytes(n) for n in (1,4095,4096,4097,80000,1048576)]
        for i,data in enumerate(samples):
            src.write_bytes(data); name=f"副本{i}.bin"
            self.assertEqual(self.cmd(exe,src,self.dest,name),b"published\n")
            out=self.dest/name
            self.assertEqual(out.read_bytes(),data)
            self.assertEqual(src.read_bytes(),data)
            self.assertEqual(stat.S_IMODE(out.stat().st_mode),0o600)
            self.assertEqual(self.cmd(exe,src,self.dest,name,code=4),b"")
            self.assertEqual(out.read_bytes(),data)
        self.assertEqual(self.cmd(exe,src,self.root,src.name,code=4),b"")
        src.write_bytes(b"\0"*1048577)
        self.assertEqual(self.cmd(exe,src,self.dest,"oversize",code=5),b"")
        self.assertFalse((self.dest/"oversize").exists())
        (self.dest/"link").symlink_to(src)
        (self.dest/"dir").mkdir()
        os.mkfifo(self.dest/"pipe")
        for name in ("link","dir","pipe","../outside","a/b",".",".."):
            self.cmd(exe,src,self.dest,name,code=4)
        self.cmd(exe,self.root/"missing",self.dest,"missing",code=3)
        self.cmd(exe,self.root,self.dest,"directory",code=3)
        alias=self.root/"alias";alias.symlink_to(self.dest)
        self.cmd(exe,src,alias,"alias",code=3)
        if os.geteuid()!=0:
            self.dest.chmod(0o500)
            try:self.cmd(exe,src,self.dest,"denied",code=4)
            finally:self.dest.chmod(0o700)
        # Two distinct complete sources, one target: there must be exactly one winner.
        src.write_bytes(b"A"*32768)
        other=self.root/"other";other.write_bytes(b"B"*32768)
        racers=[subprocess.Popen([exe,f,self.dest,"race"],stdout=subprocess.PIPE,stderr=subprocess.PIPE) for f in (src,other)]
        for child in racers: child.communicate(timeout=30)
        self.assertEqual(sum(c.returncode==0 for c in racers),1)
        self.assertIn((self.dest/"race").read_bytes(),(src.read_bytes(),other.read_bytes()))
        self.assertFalse(list(self.dest.glob(".moraine-stage-*")))
        # Linux /dev/full injects acknowledgement flush failure after actual publish.
        if pathlib.Path("/dev/full").exists():
            with open("/dev/full","wb") as sink:
                r=subprocess.run([exe,src,self.dest,"flushed"],stdout=sink,stderr=subprocess.PIPE,timeout=30)
            self.assertEqual(r.returncode,8)
            self.assertEqual((self.dest/"flushed").read_bytes(),src.read_bytes())
        report=json.loads(self.cmd(CLI,"project","capabilities","--project",p))
        self.assertEqual(set(report["required"]),{"args","file.read","file.write","fs.directory","heap","stdout","stderr"})
        config=json.loads((p/"moraine.json").read_text())
        for cap in ("file.read","file.write"):
            changed=dict(config,capabilities=[c for c in config["capabilities"] if c!=cap])
            (p/"moraine.json").write_text(json.dumps(changed))
            self.assertEqual(json.loads(self.cmd(CLI,"project","capabilities","--project",p))["missing"],[cap])
            self.cmd(CLI,"project","check","--project",p,code=1)
    def test_chunk_range_and_poison(self):
        src=self.root/"probe.mor"
        src.write_text('''import fs "std:fs";
export fn moraine_main(argc:i32)->i32 {
    using data=alloc_u8(2u32);
    if !buffer_ok(data) {return 1;}
    data[0u32]=65u8; data[1u32]=0u8;
    let dir:i32=fs.open_arg(1);
    if dir<0 {return 2;}
    let tx:i32=fs.atomic_begin(dir,2);
    if tx<0 {return 3;}
    match fs.atomic_write_chunk(tx,borrow data,3u32) {ok(n) {return 4;} err(e) {if e!=1u8 {return 4;}}}
    match fs.atomic_write_chunk(tx,borrow data,0u32) {ok(n) {if n!=0u32 {return 5;}} err(e) {return 5;}}
    match fs.atomic_write_chunk(tx,borrow data,2u32) {ok(n) {if n!=2u32 {return 6;}} err(e) {return 6;}}
    if fs.atomic_commit(tx)!=0 {return 7;}
    match fs.atomic_write_chunk(tx,borrow data,1u32) {ok(n) {return 8;} err(e) {if e!=2u8 {return 8;}}}
    return fs.close(dir);
}
''')
        exe=self.root/"probe"
        self.cmd(CLI,"build",src,"-o",exe)
        self.cmd(exe,self.dest,"probe")
        self.assertEqual((self.dest/"probe").read_bytes(),b"A\0")
        # The existing host transaction must poison itself on an actual short write.
        c=self.root/"fault.c"
        c.write_text(r'''
#include <stdint.h>
#include <unistd.h>
static int writes;
ssize_t fixture_write(int fd,const void *data,size_t n) {
    if (++writes==2) return 0;
    return write(fd,data,n);
}
extern int32_t moraine_fs_root_arg(int32_t);
extern int32_t moraine_fs_close(int32_t);
extern int32_t moraine_fs_atomic_begin(int32_t,int32_t);
extern int32_t moraine_fs_atomic_write(int32_t,uint64_t);
extern int32_t moraine_fs_atomic_commit(int32_t);
int32_t moraine_main(int32_t argc) {
    int32_t dir=moraine_fs_root_arg(1),tx=moraine_fs_atomic_begin(dir,2);
    if(tx<0 || moraine_fs_atomic_write(tx,65)!=0) return 1;
    if(moraine_fs_atomic_write(tx,66)>=0) return 2;
    if(moraine_fs_atomic_commit(tx)>=0) return 3;
    return moraine_fs_close(dir);
}
''')
        host=self.root/"host.o"; fault=self.root/"fault"
        cc=os.environ.get("CC","cc")
        self.cmd(cc,"-Dwrite=fixture_write","-c",ROOT/"stdlib/host.c","-o",host)
        self.cmd(cc,host,c,"-o",fault)
        self.cmd(fault,self.dest,"failed")
        self.assertFalse((self.dest/"failed").exists())
        self.assertFalse(list(self.dest.glob(".moraine-stage-*")))
