import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
CLI=[sys.executable,str(ROOT/'moraine.py')]
SAMPLE=ROOT/'examples/freestanding-boot/main.mor'
GNU=sys.platform.startswith('linux') and all(shutil.which(x) for x in ('as','ld','nm','readelf'))
QEMU=shutil.which('qemu-system-i386') or shutil.which('qemu-system-x86_64')

class BareTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.work=Path(t.name)
    def command(self,*args):
        return subprocess.run([*CLI,*map(str,args)],cwd=self.work,capture_output=True,text=True,timeout=25)
    def ok(self,*args):
        result=self.command(*args);self.assertEqual(result.returncode,0,result.stderr);return result.stdout
    def build(self,kind,name,negative=False):
        path=self.work/name
        output=self.ok('bare','build',kind,SAMPLE,'-o',path,*(['--negative'] if negative else []))
        self.assertIn('undefined=0 relocations=0 dynamic=False',output)
        return path
    def test_same_core_ir_has_no_heap_or_host_runtime(self):
        for triple in ('i386-unknown-none-elf','x86_64-unknown-linux-gnu'):
            ir=self.ok('ir',SAMPLE,'--target',triple)
            self.assertIn('define i32 @moraine_entry(i32',ir)
            self.assertIn('declare void @platform_write(ptr)',ir)
            self.assertIn('getelementptr i8',ir)
            for symbol in ('@calloc','@free','@moraine_os_','@memcpy','@printf'):
                self.assertNotIn(symbol,ir)
        obj=self.work/'not-a-kernel.o'
        self.ok('obj',SAMPLE,'--target','i386-unknown-none-elf','-o',obj)
        rejected=self.command('bare','check','multiboot-x86',obj)
        self.assertNotEqual(rejected.returncode,0)
        self.assertIn('ET_EXEC',rejected.stderr)
    @unittest.skipUnless(GNU,'GNU Linux assembler/linker required')
    def test_linked_multiboot_image_structure_and_corruption(self):
        elf=self.build('multiboot-x86','kernel.elf')
        summary=self.ok('bare','check','multiboot-x86',elf)
        self.assertIn('multiboot_offset=4096 stack_bytes=16384',summary)
        self.assertEqual(subprocess.check_output(['nm','-u',elf],text=True),'')
        self.assertIn('Intel 80386',subprocess.check_output(['readelf','-h',elf],text=True))
        corrupt=bytearray(elf.read_bytes());corrupt[4096+8]^=1
        bad=self.work/'bad-header.elf';bad.write_bytes(corrupt)
        self.assertIn('magic, flags or checksum',self.command('bare','check','multiboot-x86',bad).stderr)
        bad_entry=bytearray(elf.read_bytes());struct.pack_into('<I',bad_entry,24,0)
        bad=self.work/'bad-entry.elf';bad.write_bytes(bad_entry)
        self.assertIn('entry is not mapped',self.command('bare','check','multiboot-x86',bad).stderr)
    @unittest.skipUnless(GNU,'GNU Linux assembler/linker required')
    def test_linux_no_libc_exec_positive_and_negative(self):
        for negative in (False,True):
            elf=self.build('linux-x86_64','negative' if negative else 'positive',negative)
            self.ok('bare','check','linux-x86_64',elf)
            ph=subprocess.check_output(['readelf','-l',elf],text=True)
            self.assertNotIn('INTERP',ph)
            self.assertNotIn('DYNAMIC',ph)
            self.assertEqual(subprocess.check_output(['nm','-u',elf],text=True),'')
            p=subprocess.run([elf],capture_output=True,text=True,timeout=4)
            self.assertEqual((p.returncode,p.stdout,p.stderr),
                             (1 if negative else 0,'MORAINE FAIL sum=30\n' if negative else 'MORAINE PASS sum=30\n',''))
    @unittest.skipUnless(GNU and QEMU,'Linux GNU tools and installed QEMU system x86 required')
    def test_qemu_machine_boot_positive_and_negative(self):
        firmware=os.environ.get('MORAINE_QEMU_FIRMWARE')
        for negative in (False,True):
            elf=self.build('multiboot-x86','negative.elf' if negative else 'positive.elf',negative)
            output=self.ok('bare','boot',elf,*(['--negative'] if negative else []),
                           *(['--firmware-dir',firmware] if firmware else []))
            self.assertIn('MORAINE FAIL sum=30' if negative else 'MORAINE PASS sum=30',output)
            self.assertIn('status 35' if negative else 'status 33',output)

if __name__=='__main__':unittest.main()
