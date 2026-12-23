import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
CLI=[sys.executable,str(ROOT/'moraine.py')]
SAMPLE=ROOT/'examples/kernel-console/main.mor'
GNU=sys.platform.startswith('linux') and all(shutil.which(x) for x in ('as','ld','nm','objdump'))
QEMU=shutil.which('qemu-system-i386') or shutil.which('qemu-system-x86_64')

class KernelTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.work=Path(t.name)

    def command(self,*args):
        return subprocess.run([*CLI,*map(str,args)],capture_output=True,text=True,cwd=self.work,timeout=35)

    def ok(self,*args):
        result=self.command(*args)
        self.assertEqual(result.returncode,0,(result.stdout,result.stderr))
        return result.stdout

    def image(self):
        image=self.work/'kernel.elf'
        self.ok('bare','build','kernel-x86',SAMPLE,'-o',image)
        return image

    def test_bounded_mutable_fixed_array(self):
        sample=self.work/'array.mor';binary=self.work/'array'
        sample.write_text('export fn main() -> i32 {var a:[i32;2]=[0,0]; a[1u32]=7; return a[1u32];}')
        self.ok('build',sample,'-o',binary)
        self.assertEqual(subprocess.run([binary],timeout=4).returncode,7)
        sample.write_text('export fn main() -> i32 {let a:[i32;2]=[0,0]; a[1u32]=7; return 0;}')
        self.assertIn('mutable fixed array',self.command('check',sample).stderr)
        sample.write_text('export fn main() -> i32 {var a:[i32;2]=[0,0]; a[2u32]=7; return 0;}')
        self.ok('build',sample,'-o',binary)
        import resource
        def no_core(): resource.setrlimit(resource.RLIMIT_CORE,(0,0))
        self.assertLess(subprocess.run([binary],cwd=self.work,preexec_fn=no_core,timeout=4).returncode,0)

    @unittest.skipUnless(GNU,'GNU Linux assembler/linker required')
    def test_kernel_layout_and_exception_instructions(self):
        image=self.image()
        check=self.ok('bare','check','kernel-x86',image)
        self.assertIn('idt_bytes=2048',check)
        self.assertIn('undefined=0 relocations=0 dynamic=False',check)
        self.assertIn('stack_bytes=16384',check)
        self.assertIn('page_slot_bytes=16384',check)
        self.assertIn('scheduler_bytes=140',check)
        self.assertIn('paging_probe_bytes=16',check)
        self.assertIn('tss_bytes=104 user_trap_stack_bytes=16384',check)
        self.assertEqual(subprocess.check_output(['nm','-u',image],text=True),'')
        disasm=subprocess.check_output(['objdump','-d',image],text=True)
        for instruction in ('lgdt','lidt','iret','int3','ud2','pusha','popa','invlpg','%cr0','%cr2','%cr3','ltr','0x80'):
            self.assertIn(instruction,disasm)

    @unittest.skipUnless(GNU and QEMU,'Linux GNU tools and QEMU system x86 required')
    def test_kernel_qemu_page_capacity_depends_on_ram(self):
        image=self.image()
        firmware=os.environ.get('MORAINE_QEMU_FIRMWARE')
        flags=['--firmware-dir',firmware] if firmware else []
        capacities=[]
        for memory in (8,32):
            with self.subTest(memory=memory):
                normal=self.ok('bare','console',image,'--test','--ram-mib',memory,*flags)
                found=re.search(r'PAGES base=(\d+) count=(\d+) records=(\d+) usable-mib=(\d+)',normal)
                self.assertIsNotNone(found)
                base,count,records,usable=map(int,found.groups())
                self.assertGreater(records,0); self.assertGreater(usable,0)
                self.assertLessEqual(base+count*4096,memory*1048576)
                self.assertEqual(normal.count('PAGECHECK PASS'),3)
                self.assertEqual(normal.count('SCHED PASS overlap=1 wake=1 reaped=2'),4)
                self.assertEqual(normal.count('PAGING PASS cr0-restored=1 invlpg=1'),2)
                self.assertEqual(normal.count('PF kernel-ro addr=1048576 error=3'),2)
                self.assertIn('PAGING unavailable rollback=4',normal)
                self.assertEqual(normal.count('USER PASS cr0-restored=1'),4)
                self.assertIn('USER cpl=3 status=exit code=42 report=1337 denied=1 irqs=',normal)
                self.assertIn('USER cpl=3 status=pf addr=1048576 error=5',normal)
                self.assertIn('USER cpl=3 status=gp ip=',normal)
                self.assertIn('USER unavailable rollback=4',normal)
                self.assertIn(f'EXHAUST PASS count={count}',normal)
                capacities.append(count)
        self.assertEqual(len(capacities),2)
        self.assertLess(capacities[0],capacities[1])
        self.assertEqual(capacities[1],4096)

    @unittest.skipUnless(GNU and QEMU,'Linux GNU tools and QEMU system x86 required')
    def test_kernel_qemu_irq_serial_trap_and_panic(self):
        image=self.image()
        firmware=os.environ.get('MORAINE_QEMU_FIRMWARE')
        flags=['--firmware-dir',firmware] if firmware else []
        normal=self.ok('bare','console',image,'--test',*flags)
        for marker in ('MORAINE KERNEL READY','MEM rx=','ERR line-too-long','ERR unknown-command',
                       'Confirmed asynchronous IRQ0 during idle','TRAP vector=3','TRAP returned','status 33',
                       'SCHED unavailable rollback=1','SCHED PASS overlap=1 wake=1 reaped=2'):
            self.assertIn(marker,normal)
        panic=self.ok('bare','console',image,'--test','--panic',*flags)
        self.assertIn('PANIC vector=6',panic)
        self.assertIn('status 37',panic)
        self.assertNotIn('TRAP returned',panic)
        page_panic=self.ok('bare','console',image,'--test','--page-panic',*flags)
        self.assertIn('PANIC #PF addr=1073750016 error=0',page_panic)
        self.assertIn('status 37',page_panic)

if __name__=='__main__':unittest.main()
