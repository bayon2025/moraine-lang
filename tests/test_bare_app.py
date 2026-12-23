"""Independent MAPP image format and host launcher checks."""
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


class BareAppTests(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work=Path(work.name)

    def app(self,name='probe.mapp',payload=b'\xcc',magic=bare.APP_MAGIC,version=1,length=None):
        app=self.work/name
        app.write_bytes(struct.pack('<III',magic,version,len(payload) if length is None else length)+payload)
        return app

    def test_header_and_size(self):
        self.assertEqual(bare.inspect_app(self.app())['entry_offset'],0)
        for kwargs in ({'magic':0},{'version':2},{'length':2},{'payload':b''},{'payload':b'x'*4097},{'length':1,'payload':b'xx'}):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):
                bare.inspect_app(self.app(**kwargs))

    def test_single_module_argument(self):
        with patch.object(bare,'emulator',return_value='/test/qemu'):
            app=self.app()
            args=bare.qemu_args(self.work/'kernel.elf',app=app)
            self.assertEqual(args.count('-initrd'),1)
            self.assertEqual(args[args.index('-initrd')+1],str(app.resolve()))
            for filename in ('a,b.mapp','a b.mapp'):
                with self.assertRaises(ValueError):
                    bare.qemu_args(self.work/'kernel.elf',app=self.app(filename))

    @unittest.skipUnless(sys.platform.startswith('linux') and all(shutil.which(x) for x in ('as','ld','objcopy')),
                         'requires GNU Linux tools')
    def test_build_two_independent_apps(self):
        builds=[]
        for name in ('probe','hello'):
            app=self.work/(name+'.mapp')
            result=subprocess.run([sys.executable,str(ROOT/'moraine.py'),'bare','app-build',
                str(ROOT/'examples/user-apps'/(name+'.mor')),'-o',str(app)],capture_output=True,text=True,timeout=35)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertGreater(bare.inspect_app(app)['payload_bytes'],0)
            builds.append(app.read_bytes())
        self.assertNotEqual(builds[0],builds[1])
        source=self.work/'invalid.mor'
        source.write_text('extern "C" fn unexpected()->u32; export fn moraine_user_program(mode:u32)->u32 { unsafe { return unexpected(); } }')
        out=self.work/'invalid.mapp'
        result=subprocess.run([sys.executable,str(ROOT/'moraine.py'),'bare','app-build',str(source),'-o',str(out)],
                              capture_output=True,text=True,timeout=35)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('unsupported ring3 external ABI',result.stderr)
        self.assertFalse(out.exists())


if __name__=='__main__':unittest.main()
