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

    def test_process(self):
        self.build('process')
        env = {'FLAG':'yes'}
        self.assertEqual(self.cmd(self.exe,'FLAG','/bin/echo','a;$HOME',env=env), b'a;$HOME\n')
        self.cmd(self.exe,'NONE','/bin/echo',env=env,code=2)
        self.cmd(self.exe,'FLAG','echo',env=env,code=3)
        self.cmd(self.exe,'FLAG','/bin/sleep','3',env=env,code=3)
        self.cmd(self.exe,'FLAG','/usr/bin/false',env=env,code=1)
        self.assertEqual(self.cmd(self.exe,'FLAG','/usr/bin/env',env=env),b'')

    def test_collections(self):
        self.build('collections')
        self.cmd(self.exe)
        bad = self.work/'bad.mor'
        bad.write_text('export fn moraine_main(argc:i32)->i32 {using m=map_utf8_u32();let i:u32=map_next(m,0u32);return 0;}')
        self.cmd(ROOT/'moraine','check',bad,code=1)

    def test_traits(self):
        self.build('traits')
        self.cmd(self.exe)
        for token, replacement in [('impl u32=positive','impl u32=nonnegative'),
                                   ('impl i32','impl u32'), ('T.accept','T.unknown'),
                                   ('check::<i32>(0)','check::<u64>(0u64)')]:
            bad = self.work/'bad.mor'
            bad.write_text((EX/'traits.mor').read_text().replace(token,replacement))
            self.cmd(ROOT/'moraine','check',bad,code=1)

    def test_options(self):
        self.build('options')
        self.cmd(self.exe)
        bad = self.work/'bad.mor'
        for wrong in ['none::<u32>(1u32)','some::<bool>(true)','some::<u32>()']:
            bad.write_text((EX/'options.mor').read_text().replace('none::<u32>()',wrong))
            self.cmd(ROOT/'moraine','check',bad,code=1)

    def test_tasks(self):
        self.build('tasks')
        for _ in range(10):
            self.cmd(self.exe)
        bad = self.work/'bad.mor'
        bad.write_text((EX/'tasks.mor').read_text().replace('borrow mut b','borrow mut a'))
        self.cmd(ROOT/'moraine','check',bad,code=1)

    def test_network(self):
        import socket
        self.build('network')
        for frame,code in [(b'\x82\x83abcd\x00\x00\x00',0),(b'\x82\x00',6)]:
            with subprocess.Popen([self.exe],stdout=subprocess.PIPE) as server:
                with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
                    sock.settimeout(5)
                    sock.sendto(b'\x00hello',('127.0.0.1',int(server.stdout.readline())))
                    self.assertEqual(sock.recv(32),b'\x00hello')
                with socket.create_connection(('127.0.0.1',int(server.stdout.readline())),5) as client:
                    client.sendall(frame)
                    if not code:
                        self.assertEqual(client.recv(5,socket.MSG_WAITALL),b'\x82\x03abc')
                self.assertEqual(server.wait(timeout=6),code)

    def test_ffi(self):
        import shutil
        import sys
        cli = ROOT/'moraine'
        self.cmd(cli,'project','init','--template','c-library','--project','demo')
        self.cmd(cli,'project','lock','--project','demo')
        self.cmd(cli,'project','build','--shared','--project','demo',code=2)
        lib = Path(self.cmd(cli,'project','build','--locked','--shared','--project','demo').decode().strip())
        self.assertEqual(self.cmd(sys.executable,EX/'native.py',lib),b'42\n')
        link = ['clang','-I',lib.parent,EX/'native.c',lib,'-Wl,-rpath,'+str(lib.parent)]
        self.cmd(*link,'-o',self.exe)
        self.assertEqual(self.cmd(self.exe),b'42\n')
        node = shutil.which('node')
        if node:
            headers = Path(node).resolve().parents[1]/'include/node'
            if (headers/'node_api.h').is_file():
                flags = ['-bundle','-undefined','dynamic_lookup'] if sys.platform=='darwin' else ['-fPIC','-shared']
                self.cmd(*link,*flags,'-DMORAINE_NODE','-I',headers,'-o','demo.node')
                self.assertEqual(self.cmd(node,'-p',"require('./demo.node')"),b'42\n')

    def test_buttons(self):
        import os
        from test_desktop import available
        if not available():
            self.skipTest('SDL2 unavailable')
        self.build('buttons')
        self.cmd(self.exe,env={**os.environ,'SDL_VIDEODRIVER':'dummy','SDL_RENDER_DRIVER':'software',
                               'SDL_MAC_BACKGROUND_APP':'1'})

    def test_matrix(self):
        import hashlib
        import json
        import os
        import platform
        args = [ROOT/'moraine','sdk','matrix',EX/'targets.json','-o','targets']
        self.cmd(*args)
        folder = self.work/'targets'
        rows = json.loads((folder/'targets.json').read_text())['objects']
        self.assertEqual(len(rows),4)
        for row in rows:
            self.assertEqual(hashlib.sha256((folder/row['file']).read_bytes()).hexdigest(),row['sha256'])
        self.cmd(*args,code=1)
        if platform.system()=='Darwin' or platform.machine()=='x86_64':
            suffix = 'apple' if platform.system()=='Darwin' else 'unknown-linux'
            obj = next(folder/r['file'] for r in rows if r['target'].startswith(platform.machine()+'-'+suffix))
            (self.work/'link.c').write_text('extern int clamp_level(int); int main(void){return clamp_level(101)!=100;}')
            self.cmd('clang','link.c',obj,'-o',self.exe)
            self.cmd(self.exe)
