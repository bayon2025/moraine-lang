"""End-to-end Chinese system programming examples."""
import contextlib, socket, subprocess
import unittest
import test_zh_stdlib as std

EX = std.ROOT / 'examples/zh-systems'
CLI = std.CLI


class Systems(unittest.TestCase):
    setUp = std.ChineseStdlibTests.setUp
    project = std.ChineseStdlibTests.project
    cmd = std.ChineseStdlibTests.cmd

    def locked(self, name, caps):
        app, path = self.project(name, (EX / (name+'.zh')).read_text(), caps)
        return [CLI, 'zh', 'run', '--project', app, '--locked', path]

    def test_files(self):
        run = self.locked('files', ['args','file.read','fs.directory','file.write'])
        (self.root/'src').write_text('中文')
        args = ['--arg='+str(a) for a in (self.root,'src','tmp','dst','out')]
        self.assertIn(b'--directory', self.cmd(*run,*args,code=1).stderr)
        run.append('--directory')
        self.assertIn(b'--file-write', self.cmd(*run,*args,code=1).stderr)
        self.assertFalse((self.root/'tmp').exists())
        run.append('--file-write')
        self.cmd(*run,*args)
        self.assertEqual((self.root/'dst').read_text(),'中文')
        self.assertTrue((self.root/'out').is_dir())
        self.cmd(*run,*args,code=3)

    def test_process(self):
        run = self.locked('process', ['args','env.read','process.spawn'])
        run.extend(['--arg=PATH','--arg=/bin/echo','--arg=ABC'])
        self.assertIn(b'--env-read', self.cmd(*run,code=1).stderr)
        self.assertIn(b'--spawn', self.cmd(*run,'--env-read',code=1).stderr)
        self.cmd(*run,'--env-read','--spawn')
        self.cmd(*run[:-1],'--arg=BAD','--env-read','--spawn',code=3)

    def test_options(self):
        self.cmd(CLI,'zh','run',EX/'options.zh')
        src = self.root/'check.zh'
        code = (EX/'options.zh').read_text()
        src.write_text(code.replace('有值(', '有值<无符号整数>(').replace('无值()', '无值<无符号整数>()'))
        self.cmd(CLI,'zh','check',src)
        src.write_text(code.replace('无值()', '无值(0u32)'))
        self.assertIn('无值不能携带参数', self.cmd(CLI,'zh','check',src,code=1).stderr.decode())
        src.write_text(code.replace('可选<无符号整数>', '可选<文本>'))
        self.cmd(CLI,'zh','check',src,code=1)

    def test_tasks(self):
        self.assertIn(b'task.parallel', self.cmd(CLI,'zh','check',EX/'tasks.zh',code=1).stderr)
        run = self.locked('tasks', ['heap','task.parallel'])
        self.cmd(*run)
        src = run[-1]
        src.write_text(src.read_text().replace('借用 可变 目标','借用 可变 原始'))
        error = self.cmd(CLI,'zh','lower','--project',src.parent,src,code=1)
        self.assertIn('不能使用同一向量',error.stderr.decode())

    def test_buttons(self):
        from test_desktop import available
        from unittest.mock import patch
        import os
        if not available():
            self.skipTest('SDL2 unavailable')
        run = self.locked('buttons',['heap','ui.desktop'])
        self.assertIn(b'--desktop',self.cmd(*run,code=1).stderr)
        with patch.dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_RENDER_DRIVER='software',
                        SDL_MAC_BACKGROUND_APP='1'):
            self.cmd(*run,'--desktop')

    def test_network(self):
        import socket
        import subprocess
        run = self.locked('network',['stdout','stderr','net.loopback'])
        self.assertIn(b'--serve',self.cmd(*run,code=1).stderr)
        with subprocess.Popen([*run,'--serve'],stdout=subprocess.PIPE) as server:
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as udp:
                udp.settimeout(5)
                udp.sendto(b'\x00hello',('127.0.0.1',int(server.stdout.readline())))
                self.assertEqual(udp.recv(32),b'\x00hello')
            port = int(server.stdout.readline())
            with socket.create_connection(('127.0.0.1',port),timeout=5) as client:
                request = (f'GET / HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n'
                           'Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\n'
                           'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n')
                client.sendall(request.encode())
                with client.makefile('rb') as stream:
                    self.assertIn(b' 101 ',stream.readline())
                    while (line:=stream.readline()) != b'\r\n':
                        self.assertTrue(line)
                    client.sendall(b'\x82\x83abcd\x00\x00\x00')
                    self.assertEqual(stream.read(5),b'\x82\x03abc')
            self.assertEqual(server.wait(timeout=6),0)

    def test_rules(self):
        source = EX/'rules.mor'
        binary = self.root/'rules'
        self.cmd(CLI,'build',source,'-o',binary)
        self.cmd(binary)
        bad = self.root/'bad.mor'
        for old, new, why in [
            ('twice=signed_twice;', '', b'missing trait methods'),
            ('twice=signed_twice;', 'valid=signed_valid;', b'duplicate method implementation'),
            ('twice=signed_twice;', 'other=signed_twice;', b'unknown trait method'),
            ('fn twice(', 'fn valid(', b'duplicate trait method'),
            ('twice=signed_twice;', 'twice=unsigned_twice;', b'signature mismatch'),
            ('{valid=signed_valid; twice=signed_twice;}', '=signed_valid;', b'named implementations')
        ]:
            with self.subTest(why=why):
                bad.write_text(source.read_text().replace(old,new))
                self.assertIn(why,self.cmd(CLI,'check',bad,code=1).stderr)

    def test_chinese_traits(self):
        source = EX/'rules.zh'
        self.cmd(CLI,'zh','run',source)
        bad = self.root/'bad.zh'
        for old,new,why in [
            (', 翻倍 = 整数翻倍','','缺少特征方法'),
            ('翻倍 = 整数翻倍','合法 = 非负','重复绑定'),
            ('翻倍 = 整数翻倍','未知 = 非负','未声明'),
            ('元素: 数值规则','元素: 未声明','需要已声明的特征'),
            ('翻倍 = 整数翻倍','翻倍 = 无符号翻倍','signature mismatch'),
            ('处理::<无符号整数>(4u32)','处理::<长整数>(4i64)','bad.zh:')
        ]:
            with self.subTest(why=why):
                bad.write_text(source.read_text().replace(old,new))
                error = self.cmd(CLI,'zh','check',bad,code=1).stderr.decode()
                self.assertIn(why,error)

    @contextlib.contextmanager
    def peer(self, run, code=0, ws=False):
        with subprocess.Popen([*run,'--serve'],stdout=subprocess.PIPE) as proc:
            try:
                port=int(proc.stdout.readline())
                with socket.create_connection(('127.0.0.1',port),timeout=6) as client, client.makefile('rb') as stream:
                    if ws:
                        request=(f'GET / HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n'
                                 'Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\n'
                                 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n')
                        client.sendall(request.encode())
                        self.assertIn(b' 101 ',stream.readline())
                        while (line:=stream.readline())!=b'\r\n':self.assertTrue(line)
                    yield client,stream
                self.assertEqual(proc.wait(timeout=8),code)
            finally:
                if proc.poll() is None:proc.terminate()

    def test_records(self):
        run=self.locked('records',['stdout','stderr','net.loopback'])
        with self.peer(run) as (client,stream):
            data=b'\0\0\0\x03a\0b'+(1200).to_bytes(2,'big')+b'z'*1200
            client.sendall(data[:1])
            client.sendall(data[1:])
            self.assertEqual(stream.read(len(data)),data)
        for data in (b'\x04\xb1',b'\x00\x04abc'):
            with self.peer(run,3) as (client,stream):
                client.sendall(data)
                client.shutdown(socket.SHUT_WR)
                self.assertEqual(stream.read(),b'')

    @staticmethod
    def frame(op,data):
        mask=b'abcd'
        return bytes([op,128+len(data)])+mask+bytes(v^mask[i%4] for i,v in enumerate(data))

    def test_session(self):
        run=self.locked('session',['stdout','stderr','net.loopback'])
        with self.peer(run,ws=True) as (client,stream):
            msg='你好🙂'.encode()
            client.sendall(self.frame(1,msg[:2])+self.frame(137,b'x')+self.frame(128,msg[2:]))
            self.assertEqual(stream.read(3),b'\x8a\x01x')
            self.assertEqual(stream.read(len(msg)+2),bytes([129,len(msg)])+msg)
            client.sendall(self.frame(130,b'\xff')+self.frame(129,b''))
            self.assertEqual(stream.read(5),b'\x82\x01\xff\x81\0')
            self.assertEqual(stream.read(4),b'\x88\x02\x03\xe8')
            client.sendall(self.frame(136,b'\x03\xe8'))
            self.assertEqual(stream.read(),b'')
        with self.peer(run,4,ws=True) as (client,stream):
            client.sendall(self.frame(129,b'\xed\xa0\x80'))
            self.assertEqual(stream.read(),b'')

    def test_close_session(self):
        run=self.locked('session',['stdout','stderr','net.loopback'])
        reason=b'\x03\xe8'+'完成'.encode()
        with self.peer(run,ws=True) as (client,stream):
            client.sendall(self.frame(136,reason))
            self.assertEqual(stream.read(),bytes([136,len(reason)])+reason)
        for data in (b'x',b'\x03\xed',b'\x03\xe8\xff'):
            with self.peer(run,4,ws=True) as (client,stream):
                client.sendall(self.frame(136,data))
                self.assertEqual(stream.read(),b'')

    def test_receive_file(self):
        run=self.locked('receive',['args','fs.directory','file.write','stdout','stderr','net.loopback'])
        run.extend(['--directory','--arg='+str(self.root),'--arg=out.bin'])
        self.assertIn(b'--file-write',self.cmd(*run,'--serve',code=1).stderr)
        run.append('--file-write')
        target=self.root/'out.bin'
        for data in (b'\x00\x10\x00\x01',b'\0\0\0\x03ab',b'\0\0\0\x01a\x00'):
            with self.peer(run,6) as (client,stream):
                client.sendall(data)
                client.shutdown(socket.SHUT_WR)
            self.assertFalse(target.exists())
            self.assertFalse(list(self.root.glob('.moraine-stage-*')))
        data=bytes(range(256))*100
        with self.peer(run) as (client,stream):
            client.sendall(len(data).to_bytes(4,'big')+data+b'\x01')
        with self.peer(run,6) as (client,stream):
            client.sendall(bytes(4)+b'\x01')
        self.assertEqual(target.read_bytes(),data)

    def test_transfer(self):
        receiver=self.locked('receive',['args','fs.directory','file.write','stdout','stderr','net.loopback'])
        sender=self.locked('send',['args','fs.directory','file.read','net.loopback'])
        flags=['--directory','--serve','--arg='+str(self.root)]
        target=self.root/'copy.bin'
        source=self.root/'source.bin'
        for data in (b'',bytes(range(256))*4096):
            source.write_bytes(data)
            with subprocess.Popen([*receiver,*flags,'--file-write','--arg=copy.bin'],stdout=subprocess.PIPE) as proc:
                try:
                    port=int(proc.stdout.readline())
                    self.cmd(*sender,*flags,'--arg=source.bin','--arg='+str(port))
                    self.assertEqual(proc.wait(timeout=10),0)
                finally:
                    if proc.poll() is None:proc.terminate()
            self.assertEqual(target.read_bytes(),data)
            target.unlink()
        self.cmd(*sender,*flags,'--arg=source.bin','--arg=65536',code=3)

    def test_sender_rejects_nonfiles_and_oversize(self):
        run=self.locked('send',['args','fs.directory','file.read','net.loopback'])
        big=self.root/'big'
        big.write_bytes(bytes(1048577))
        (self.root/'link').symlink_to(big)
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0))
            listener.listen()
            listener.settimeout(5)
            for name in ('big','link','../big'):
                self.cmd(*run,'--directory','--serve','--arg='+str(self.root),
                         '--arg='+name,'--arg='+str(listener.getsockname()[1]),code=6)
                with listener.accept()[0] as client:
                    self.assertEqual(client.recv(1),b'')
