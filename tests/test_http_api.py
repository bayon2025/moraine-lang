import json
import pathlib
import random
import select
import shutil
import socket
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'

class HttpApiTests(unittest.TestCase):
    def cmd(self,*args,code=0):
        result=subprocess.run(list(map(str,args)),capture_output=True,timeout=30)
        self.assertEqual(result.returncode,code,result.stderr)
        self.assertNotIn(b'Traceback',result.stderr)
        return result.stdout
    def test_native_packaged_api(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td).resolve();demo=root/'demo';shutil.copytree(ROOT/'examples/morapi',demo)
            app=demo/'app';cache=root/'cache';archive=root/'square.morpkg'
            self.cmd(CLI,'package','pack','--project',demo/'square','-o',archive)
            self.cmd(CLI,'package','cache-add','--cache',cache,archive)
            self.cmd(CLI,'package','resolve','--project',app,'--cache',cache)
            self.cmd(CLI,'project','lock','--project',app)
            self.assertIn(b'2/2',self.cmd(CLI,'project','test','--locked','--project',app))
            binary=app/'.moraine/morapi'
            def req(target):return b'GET '+target+b' HTTP/1.1\r\nHost: localhost\r\n\r\n'
            rng=random.Random(45)
            cases=[(req(b'/health'),200,{'ok':1}),(req(b'/missing'),404,None)]
            for n in [0,1,65535]+[rng.randrange(65536) for _ in range(25)]:
                cases.append((req(f'/api/square?n={n}'.encode()),200,{'result':n*n}))
            for target in [b'/api/square',b'/api/square?n=',b'/api/square?n=-1',b'/api/square?n=65536',
                           b'/api/square?n=4294967296',b'/api/square?n=1&n=2',b'/api/square?x=2',b'/api/square?n=1&x=2',
                           b'/api/square?n=12.3',b'/api/square?n=%32',b'/api/square?n=2#x',b'/api/square?n=\xc0\x80',
                           b'/health?x=1',b'/api/square?n=12345678901']:
                cases.append((req(target),400,None))
            cases += [(b'POST /api/square HTTP/1.1\r\nHost: x\r\n\r\n',405,None),
                      (b'GET /health HTTP/1.1\r\nHost: x\r\nContent-Length: 0\r\n\r\n',400,None),
                      (b'GET /health HTTP/1.1\r\nHost: x\r\nTransfer-Encoding: chunked\r\n\r\n',400,None),
                      (b'GET /health HTTP/1.1\r\nHost: x\r\nX-A: a\r\nx-a: b\r\n\r\n',400,None),
                      (b'GET /health HTTP/1.1\r\nHost: x\r\nX: '+b'x'*2048,431,None),
                      (req(b'/health')+req(b'/api/square?n=3'),200,{'ok':1})]
            server=subprocess.Popen([str(binary),'0',str(len(cases))],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            try:
                self.assertTrue(select.select([server.stdout],[],[],5)[0])
                port=int(server.stdout.readline().split(b'=')[1])
                for request,status,body in cases:
                    with socket.create_connection(('127.0.0.1',port),timeout=4) as client:
                        client.sendall(request);data=bytearray()
                        while True:
                            try:chunk=client.recv(1024)
                            except ConnectionResetError:break
                            if not chunk:break
                            data.extend(chunk);self.assertLess(len(data),4096)
                        header,raw=bytes(data).split(b'\r\n\r\n',1)
                        self.assertIn(f'HTTP/1.1 {status} '.encode(),header,(request,data))
                        fields=dict(line.split(b': ',1) for line in header.split(b'\r\n')[1:])
                        self.assertEqual(fields[b'Connection'],b'close')
                        self.assertEqual(int(fields[b'Content-Length']),len(raw))
                        if body is None:self.assertEqual(raw,b'')
                        else:
                            self.assertEqual(fields[b'Content-Type'],b'application/json')
                            self.assertEqual(json.loads(raw),body)
                self.assertEqual(server.wait(timeout=5),0)
                with self.assertRaises(OSError):socket.create_connection(('127.0.0.1',port),timeout=1)
            finally:
                if server.poll() is None:server.kill()
                server.communicate(timeout=2)
            # Capability denial remains project-root policy.
            config=json.loads((app/'moraine.json').read_text());config['capabilities'].remove('net.loopback')
            (app/'moraine.json').write_text(json.dumps(config))
            report=json.loads(self.cmd(CLI,'project','capabilities','--project',app))
            self.assertIn('net.loopback',report['missing'])
            self.cmd(CLI,'project','check','--project',app,code=1)
