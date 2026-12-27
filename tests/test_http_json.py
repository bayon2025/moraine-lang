"""Real native loopback GET/POST, strict framing, bounded Unicode JSON and locked consumers."""
from concurrent.futures import ThreadPoolExecutor
import json,pathlib,re,select,shutil,socket,struct,subprocess,tempfile,time,unittest
from test_lsp import Client,p
ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'
FIX=ROOT/'examples/json-service'
class HttpJsonTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
        self.archive=self.root/'records.morpkg'
        self.cmd(CLI,'package','pack','--project',FIX/'provider','-o',self.archive)
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=60)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',r.stderr);return r
    def install(self,name):
        app=self.root/name;shutil.copytree(FIX/name,app)
        if name=='zh-app':
            (app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,app/'main.zh').stdout)
        self.cmd(CLI,'package','install','--project',app,'--alias','records',self.archive)
        self.cmd(CLI,'project','lock','--project',app)
        return app
    def start(self,argv):
        proc=subprocess.Popen(list(map(str,argv)),cwd=self.root,stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0)
        def cleanup():
            if proc.poll() is None:proc.terminate()
            try:proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:proc.kill();proc.communicate(timeout=5)
        self.addCleanup(cleanup)
        self.assertTrue(select.select([proc.stdout],[],[],30)[0])
        line=proc.stdout.readline()
        if line=="本机记录摘要服务\n".encode():
            self.assertTrue(select.select([proc.stdout],[],[],30)[0]);line=proc.stdout.readline()
        self.assertRegex(line,rb'^port=\d+\n$')
        return proc,int(line.split(b'=')[1])
    def native(self):
        app=self.install('app');self.cmd(CLI,'project','build','--project',app,'--locked')
        return self.start([app/'.moraine/morrecords'])
    def finish(self,proc,port,code=0):
        _,err=proc.communicate(timeout=25);self.assertEqual(proc.returncode,code,err)
        with self.assertRaises(OSError):socket.create_connection(('127.0.0.1',port),timeout=1)
    def get(self,path=b'/health',host=b'localhost'):
        return b'GET '+path+b' HTTP/1.1\r\nHost: '+host+b'\r\n\r\n'
    def post(self,body,path=b'/api/summary',length=None,ctype=b'application/json',host=b'localhost',extra=b''):
        length=str(len(body)).encode() if length is None else length
        h=b'POST '+path+b' HTTP/1.1\r\nHost: '+host+b'\r\n'
        if ctype is not None:h+=b'Content-Type: '+ctype+b'\r\n'
        if length is not False:h+=b'Content-Length: '+length+b'\r\n'
        return h+extra+b'\r\n'+body
    def exchange(self,port,raw,fragment=False,eof=False):
        with socket.create_connection(('127.0.0.1',port),timeout=5) as c:
            c.settimeout(5)
            if fragment:
                for at in range(0,len(raw),7):
                    c.sendall(raw[at:at+7]);time.sleep(.002)
            else:c.sendall(raw)
            if eof:c.shutdown(socket.SHUT_WR)
            buf=bytearray()
            while True:
                try:chunk=c.recv(16384)
                except ConnectionResetError:break
                if not chunk:break
                buf.extend(chunk);self.assertLess(len(buf),16384)
        head,body=bytes(buf).split(b'\r\n\r\n',1)
        self.assertIn(b'Connection: close',head)
        self.assertEqual(int(re.search(rb'Content-Length: (\d+)',head)[1]),len(body))
        code=int(head.split(b' ')[1])
        if code==200:self.assertIn(b'Content-Type: application/json',head)
        else:self.assertEqual(body,b'')
        return code,body
    def test_real_native_concurrent_and_fragmented(self):
        proc,port=self.native()
        label='你好😀é👩‍💻'
        data=json.dumps({'value':7,'label':label},ensure_ascii=False).encode()
        self.assertEqual(self.exchange(port,self.post(data),fragment=True),(200,b'{"result":29}\n'))
        raw=b'{"text":"'+label.encode()+b'","nul":"\\u0000"}'
        self.assertEqual(self.exchange(port,self.post(raw,path=b'/api/echo')),(200,raw))
        # 8192 byte boundary and exact, not C-string-truncated JSON.
        maxbody=b'"'+b'a'*8190+b'"'
        self.assertEqual(self.exchange(port,self.post(maxbody,path=b'/api/echo')),(200,maxbody))
        if shutil.which('curl'):
            self.assertEqual(self.cmd('curl','--disable','--noproxy','*','--max-time','3','--fail','--silent','--show-error',
                '-H','Content-Type: application/json','--data-binary',data.decode(),f'http://127.0.0.1:{port}/api/summary').stdout,b'{"result":29}\n')
        else:
            self.assertEqual(self.exchange(port,self.get(host=f'127.0.0.1:{port}'.encode())),(200,b'{"ok":1}\n'))
        cases=[(self.post(json.dumps({'value':n,'label':'😀'}).encode()),{'result':n*3+1}) for n in range(10)]
        with ThreadPoolExecutor(max_workers=5) as clients:
            for (code,body),(_,want) in zip(clients.map(lambda c:self.exchange(port,c[0]),cases),cases):
                self.assertEqual((code,json.loads(body)),(200,want))
        self.assertEqual(self.exchange(port,self.post(b'{}',path=b'/missing'))[0],404)
        self.assertEqual(self.exchange(port,self.get(b'/missing'))[0],404)
        self.finish(proc,port)
    def test_reject_framing_and_recover(self):
        proc,port=self.native()
        data=b'{"value":7,"label":"hello"}'
        cases=[
            (self.post(data,length=False),400),
            (self.post(data,extra=b'content-length: 26\r\n'),400),
            (self.post(data,extra=b'Transfer-Encoding: chunked\r\n'),400),
            (self.post(data,length=b'01'),400),
            (self.post(data,length=b'+26'),400),
            (self.post(b'',length=b'8193'),413),
            (self.post(b'',length=b'99999999999999999'),413),
            (self.post(data,ctype=None),415),
            (self.post(data,ctype=b'text/plain'),415),
            (self.post(data,extra=b'Content-Encoding: gzip\r\n'),415),
            (self.post(data,extra=b'Expect: 100-continue\r\n'),417),
            (self.post(data,host=b'other.example'),400),
            (self.post(data,extra=b'Origin: http://evil.invalid\r\n'),400),
            (b'PUT /api/summary HTTP/1.1\r\nHost: localhost\r\n\r\n',405),
            (b'GET /health HTTP/1.1\r\nHost: localhost\r\nX-Large: '+b'x'*(2048-len(b'GET /health HTTP/1.1\r\nHost: localhost\r\nX-Large: ')),431),
            (self.get(),200)]
        for raw,status in cases:
            self.assertEqual(self.exchange(port,raw)[0],status,raw)
        self.finish(proc,port)
    def test_reject_body_and_client_abort(self):
        proc,port=self.native()
        for raw,status in [
            (self.post(b'{"x":1',path=b'/api/echo'),400),
            (self.post(b'"\xc0\x80"',path=b'/api/echo'),400),
            (self.post(b'"\\ud800"',path=b'/api/echo'),400),
            (self.post(b'{} {}',path=b'/api/echo'),400),
            (self.post(b'',path=b'/api/echo'),400),
            (self.post(b'{"value":1,"value":2,"label":"x"}'),400),
            (self.post(b'{"value":1,"label":true}'),400),
            (self.post(b'{"value":-1,"label":"x"}'),400),
            (self.post(b'{"value":1000001,"label":"x"}'),400),
            (self.post(b'{"value":1,"label":"'+b'a'*257+b'"}'),400),
            (self.post(b'{}',path=b'/api/%65cho'),400),
            (self.post(b'{}',path=b'/api/echo?x=1'),404),
            (self.post(b'{}',length=b'4'),408),
        ]:
            self.assertEqual(self.exchange(port,raw)[0],status,raw)
        self.assertEqual(self.exchange(port,self.post(b'{}',length=b'4'),eof=True)[0],400)
        with socket.create_connection(('127.0.0.1',port),timeout=3) as c:
            c.sendall(self.post(b'{}',path=b'/api/echo'))
            c.setsockopt(socket.SOL_SOCKET,socket.SO_LINGER,struct.pack('ii',1,0))
        self.assertEqual(self.exchange(port,self.get())[0],200)
        self.finish(proc,port)
    def test_chinese_locked_capability(self):
        app=self.install('zh-app')
        report=json.loads(self.cmd(CLI,'project','capabilities','--project',app).stdout)
        self.assertIn('net.loopback',report['required']);self.assertFalse(report['missing'])
        command=[CLI,'zh','run','--project',app,'--locked',app/'main.zh']
        self.assertIn(b'--serve',self.cmd(*command,code=1).stderr)
        proc,port=self.start(command+['--serve'])
        data=json.dumps({'value':7,'label':'你好😀é👩‍💻'},ensure_ascii=True).encode()
        self.assertEqual(self.exchange(port,self.post(data)),(200,b'{"result":36}\n'))
        self.assertEqual(self.exchange(port,self.post(data,path=b'/api/echo')),(200,data))
        self.assertEqual(self.exchange(port,self.post(b'{}'))[0],400)
        self.assertEqual(self.exchange(port,self.get())[0],200)
        self.finish(proc,port)
        config=json.loads((app/'moraine.json').read_text());config['capabilities'].remove('net.loopback')
        (app/'moraine.json').write_text(json.dumps(config))
        self.assertIn(b'missing capabilities',self.cmd(CLI,'project','lock','--project',app,code=1).stderr)
        self.cmd(*command,'--serve',code=1)
    def test_lsp_and_format(self):
        f=self.root/'main.mor';source='''import http "std:http";
fn run(socket:i32,before:u64)->i32 {
    using header=alloc_u8(2048u32);using body=alloc_u8(8192u32);
    return http.request_json(socket,borrow mut header,borrow mut body,before);
}
export fn moraine_main(argc:i32)->i32{return 0;}
'''
        f.write_text(source);self.cmd(CLI,'fmt',f);formatted=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(f.read_bytes(),formatted)
        self.cmd(CLI,'check',f)
        c=Client(self.root);self.addCleanup(c.stop);c.init(self.root);c.open(f,source);self.assertEqual(c.diag(f,1),[])
        result=c.ask('hover',f,p(source,'request_json',4))['result'];self.assertIn('request_json',json.dumps(result))
        c.change(f,2,{'text':source.replace('borrow mut body','borrow mut header')})
        self.assertTrue(any('borrow' in d['message'] for d in c.diag(f,2)))
