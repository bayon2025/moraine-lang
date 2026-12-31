"""Build and execute published systems examples in isolated directories."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / 'examples/systems'


class Systems(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.exe = self.work/'app'

    def cmd(self, *args, code=0, **kwargs):
        result = subprocess.run(args, cwd=self.work, capture_output=True, timeout=60, **kwargs)
        self.assertEqual(result.returncode, code, result.stderr.decode(errors='replace'))
        return result.stdout

    def build(self, name):
        self.cmd(ROOT/'moraine','build',EX/(name+'.mor'),'-o',self.exe)

    def test_files(self):
        self.build('files')
        data = bytes(range(256))*256
        (self.work/'原件').write_bytes(data)
        self.cmd(self.exe, self.work, '原件','copy','moved','folder')
        self.assertEqual((self.work/'moved').read_bytes(), data)
        self.assertTrue((self.work/'folder').is_dir())
        self.cmd(self.exe,self.work,'原件','copy','moved','other',code=4)
        (self.work/'link').symlink_to('原件')
        for bad in ['link','../foo','.', 'folder']:
            self.cmd(self.exe,self.work,bad,'another','out','more',code=3)
        self.assertFalse((self.work/'another').exists())
