"""Read-only archive packaging and strict host format checks."""
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import moraine_bare as bare


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work=Path(work.name)
        self.app=self.work/'probe.mapp'
        self.app.write_bytes(bare.APP_HEADER.pack(bare.APP_MAGIC,1,1)+b'x')
        self.file=self.work/'sample.txt'
        self.file.write_bytes(b'hello\n')
        self.empty=self.work/'empty.txt'
        self.empty.write_bytes(b'')
        self.archive=self.work/'test.mfs'

    def pack(self):
        return bare.pack_archive(self.archive,['cat='+str(self.app)],['sample.txt='+str(self.file),'empty.txt='+str(self.empty)])

    def test_pack_exact_layout(self):
        result=self.pack()
        blob=self.archive.read_bytes()
        self.assertEqual(result,bare.inspect_archive(self.archive))
        self.assertEqual(result['apps'],1);self.assertEqual(result['files'],2)
        self.assertEqual(struct.unpack_from('<IIII',blob),(0x3153464d,1,3,144))
        offset=160
        for i,(name,kind,content) in enumerate(((b'cat',1,self.app.read_bytes()),(b'sample.txt',2,b'hello\n'),(b'empty.txt',2,b''))):
            actual=struct.unpack_from('<32sIIII',blob,16+i*48)
            self.assertEqual(actual,(name.ljust(32,b'\0'),kind,offset,len(content),0))
            offset+=len(content)
        self.assertEqual(offset,len(blob))

    def test_bad_entries_rejected_and_output_preserved(self):
        self.pack();original=self.archive.read_bytes()
        for apps,files in (
            ([],[]), (['cat='+str(self.app)],['cat='+str(self.file)]),
            (['../bad='+str(self.app)],[]), (['CAT='+str(self.app)],[]),
            (['notapp='+str(self.file)],[]), ([],['x'*32+'='+str(self.file)]),
            ([],['file='+str(self.archive)]), ([],[str(i)+'='+str(self.file) for i in range(17)])):
            with self.subTest(apps=apps,files=files),self.assertRaises(ValueError):
                bare.pack_archive(self.archive,apps,files)
            self.assertEqual(self.archive.read_bytes(),original)
        self.file.write_bytes(b'x'*4097)
        with self.assertRaises(ValueError):self.pack()
        self.assertEqual(self.archive.read_bytes(),original)

    def test_malformed_archive_rejected(self):
        self.pack();original=self.archive.read_bytes()
        cases=[(0,0),(4,2),(8,17),(12,0),(16+32,99),(16+36,0),(16+40,0xffffffff),(16+44,1),(16+48+36,160),(160,0)]
        for pos,value in cases:
            blob=bytearray(original);struct.pack_into('<I',blob,pos,value)
            with self.subTest(pos=pos,value=value),self.assertRaises(ValueError):
                bare.inspect_archive_bytes(blob)
        for blob in (original[:-1],original+b'x',original[:15]):
            with self.assertRaises(ValueError):bare.inspect_archive_bytes(blob)
        duplicate=bytearray(original);duplicate[64:96]=duplicate[16:48]
        with self.assertRaises(ValueError):bare.inspect_archive_bytes(duplicate)
        padding=bytearray(original);padding[21]=1
        with self.assertRaises(ValueError):bare.inspect_archive_bytes(padding)

    def test_cli_and_single_boot_module(self):
        cli=[sys.executable,str(ROOT/'moraine.py'),'bare']
        for args in (['archive-pack','-o',str(self.archive),'--app','cat='+str(self.app),'--file','sample.txt='+str(self.file)],['archive-check',str(self.archive)]):
            result=subprocess.run(cli+args,capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        with patch.object(bare,'emulator',return_value='/test/qemu'):
            args=bare.qemu_args(self.work/'kernel.elf',archive=self.archive)
            self.assertEqual(args.count('-initrd'),1)
            self.assertEqual(args[args.index('-initrd')+1],str(self.archive.resolve()))
            with self.assertRaises(ValueError):
                bare.qemu_args(self.work/'kernel.elf',app=self.app,archive=self.archive)

    @unittest.skipUnless(sys.platform.startswith('linux') and all(shutil.which(x) for x in ('as','ld','objcopy')),
                         'requires GNU Linux tools')
    def test_compile_independent_cat_count_and_pack(self):
        apps=[]
        for name in ('cat','count'):
            app=self.work/(name+'.mapp')
            result=bare.build_app(ROOT/'examples/user-apps'/(name+'.mor'),app)
            self.assertGreater(result['payload_bytes'],0)
            apps.append(name+'='+str(app))
        self.assertNotEqual((self.work/'cat.mapp').read_bytes(),(self.work/'count.mapp').read_bytes())
        result=bare.pack_archive(self.archive,apps,['sample.txt='+str(ROOT/'examples/boot-files/sample.txt')])
        self.assertEqual((result['apps'],result['files']),(2,1))


if __name__=='__main__':unittest.main()
