"""Real HTTP+SQLite synthetic CRUD, transaction/authorization failures and restarts."""
from concurrent.futures import ThreadPoolExecutor
import json,pathlib,re,select,shutil,socket,sqlite3,subprocess,tempfile,unittest
from test_lsp import Client,p
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/'moraine';FIX=ROOT/'examples/record-crud'
LABEL="你好😀é👩‍💻' ; DROP TABLE items;--\x00\n\"\\"
class CrudTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
        self.archive=self.root/'records.morpkg'
        self.cmd(CLI,'package','pack','--project',FIX/'provider','-o',self.archive)
    def cmd(self,*args,code=0,cwd=None):
        r=subprocess.run(list(map(str,args)),cwd=cwd or self.root,capture_output=True,timeout=60)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',r.stderr);return r
    def install(self,name):
        app=self.root/name;shutil.copytree(FIX/name,app);app.chmod(0o700)
        if name=='zh-app':(app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,app/'main.zh').stdout)
        self.cmd(CLI,'package','install','--project',app,'--alias','records',self.archive)
        self.cmd(CLI,'project','lock','--project',app)
        return app
    def start(self,argv,cwd=None):
        proc=subprocess.Popen(list(map(str,argv)),cwd=cwd or self.root,stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0)
        def cleanup():
            if proc.poll() is None:proc.terminate()
            try:proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:proc.kill();proc.communicate(timeout=5)
        self.addCleanup(cleanup)
        self.assertTrue(select.select([proc.stdout],[],[],30)[0])
        line=proc.stdout.readline()
        if line=="本机记录管理\n".encode():
            self.assertTrue(select.select([proc.stdout],[],[],30)[0]);line=proc.stdout.readline()
        self.assertRegex(line,rb'^port=\d+\n$')
        return proc,int(line.split(b'=')[1])
    def finish(self,proc,port,code=0):
        _,err=proc.communicate(timeout=25);self.assertEqual(proc.returncode,code,err)
        with self.assertRaises(OSError):socket.create_connection(('127.0.0.1',port),timeout=1)
    def request(self,port,path,data=None,extra=b'',raw=None):
        if raw is None:
            if data is None:raw=b'GET '+path.encode()+b' HTTP/1.1\r\nHost: localhost\r\n'+extra+b'\r\n'
            else:
                body=data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False).encode()
                raw=b'POST '+path.encode()+b' HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: '+str(len(body)).encode()+b'\r\n'+extra+b'\r\n'+body
        with socket.create_connection(('127.0.0.1',port),timeout=5) as sock:
            sock.settimeout(5);sock.sendall(raw);buf=bytearray()
            while True:
                try:chunk=sock.recv(16384)
                except ConnectionResetError:break
                if not chunk:break
                buf+=chunk;self.assertLess(len(buf),16384)
        head,body=bytes(buf).split(b'\r\n\r\n',1)
        code=int(head.split(b' ')[1]);self.assertIn(b'Connection: close',head)
        self.assertEqual(int(re.search(rb'Content-Length: (\d+)',head)[1]),len(body))
        if code in (200,201):
            self.assertIn(b'application/json',head)
            return code,json.loads(body)
        self.assertEqual(body,b'');return code,None
    def test_native_persistent_crud_restart_and_policy(self):
        app=self.install('app');self.cmd(CLI,'project','build','--project',app,'--locked');binary=app/'.moraine/morcrud'
        proc,port=self.start([binary,'write'],app)
        put={'id':1,'value':-2147483648,'label':LABEL}
        self.assertEqual(self.request(port,'/health'),(200,{'ok':1}))
        self.assertEqual(self.request(port,'/records'),(200,[]))
        self.assertEqual(self.request(port,'/records/create',put),(201,{'ok':1}))
        self.assertEqual(self.request(port,'/record?id=1'),(200,put))
        self.assertEqual(self.request(port,'/records/create',put)[0],409)
        updated=dict(put,value=2147483647,label=LABEL+'改')
        self.assertEqual(self.request(port,'/records/update',updated)[0],200)
        self.assertEqual(self.request(port,'/record?id=1'),(200,updated))
        self.assertEqual(self.request(port,'/records/update',dict(put,id=999))[0],404)
        self.assertEqual(self.request(port,'/records/delete',{'id':999})[0],404)
        entries=[{'id':n,'value':n*2,'label':str(n)} for n in range(2,7)]
        with ThreadPoolExecutor(max_workers=5) as pool:
            self.assertEqual(list(pool.map(lambda e:self.request(port,'/records/create',e)[0],entries)),[201]*5)
        self.assertEqual(self.request(port,'/records'),(200,[updated,*entries[:3]]))
        self.assertEqual(self.request(port,'/records?after=4'),(200,entries[3:]))
        self.assertEqual(self.request(port,'/records/delete',{'id':2})[0],200)
        self.assertEqual(self.request(port,'/record?id=2')[0],404)
        if shutil.which('curl'):
            reply=self.cmd('curl','--disable','--noproxy','*','--max-time','5','--fail','--silent','--show-error',f'http://127.0.0.1:{port}/record?id=1').stdout
            self.assertEqual(json.loads(reply),updated)
        else:self.assertEqual(self.request(port,'/record?id=1'),(200,updated))
        self.assertEqual(self.request(port,'/records/create',dict(put,id=9),extra=b'Origin: http://bad.invalid\r\n')[0],400)
        self.finish(proc,port)
        # Exact independent SQLite verification, followed by actual restarted server.
        with sqlite3.connect(app/'items.db') as conn:
            self.assertEqual(conn.execute('SELECT id,value,label FROM items ORDER BY id').fetchall(),[(e['id'],e['value'],e['label']) for e in [updated,*entries[1:]]])
        self.assertFalse((app/'items.db-journal').exists())
        proc,port=self.start([binary,'query'],app)
        self.assertEqual(self.request(port,'/record?id=1'),(200,updated))
        self.assertEqual(self.request(port,'/records/delete',{'id':1})[0],403)
        self.assertEqual(self.request(port,'/records/create',dict(put,id=9))[0],403)
        self.assertEqual(self.request(port,'/record?id=1'),(200,updated))
        self.finish(proc,port)
        report=json.loads(self.cmd(CLI,'project','capabilities','--project',app).stdout)
        self.assertTrue({'net.loopback','db.local'}<=set(report['required']));self.assertFalse(report['missing'])
        self.assertFalse({'unsafe','ffi'}&set(report['required']))
        config=json.loads((app/'moraine.json').read_text())
        for cap in ('net.loopback','db.local'):
            (app/'moraine.json').write_text(json.dumps(dict(config,capabilities=[c for c in config['capabilities'] if c!=cap])))
            self.assertIn(cap.encode(),self.cmd(CLI,'project','lock','--project',app,code=1).stderr)
    def test_conventional_rest_persistent_crud(self):
        app=self.install('app');self.cmd(CLI,'project','build','--project',app,'--locked')
        binary=app/'.moraine/morcrud'
        def request(port,method,path,data=None):
            raw=method.encode()+b' '+path.encode()+b' HTTP/1.1\r\nHost: localhost\r\n'
            body=b''
            if data is not None:
                body=json.dumps(data,ensure_ascii=False).encode()
                raw+=b'Content-Type: application/json\r\nContent-Length: '+str(len(body)).encode()+b'\r\n'
            return self.request(port,path,raw=raw+b'\r\n'+body)
        p,port=self.start([binary,'rest-write'],app)
        first=dict(id=7,value=42,label=LABEL)
        changed=dict(id=7,value=99,label='新值😀')
        self.assertEqual(request(port,'GET','/records'),(200,[]))
        self.assertEqual(request(port,'POST','/records',first),(201,{'ok':1}))
        self.assertEqual(request(port,'GET','/records/7'),(200,first))
        self.assertEqual(request(port,'PUT','/records/7',dict(value=99,label='新值😀')),(200,{'ok':1}))
        self.assertEqual(request(port,'GET','/records/7'),(200,changed))
        self.assertEqual(request(port,'PATCH','/records/7',dict(value=0))[0],405)
        self.assertEqual(request(port,'PUT','/records/7',dict(value=0))[0],400)
        self.assertEqual(request(port,'GET','/records/7'),(200,changed))
        self.assertEqual(request(port,'POST','/records',dict(first,id=8))[0],201)
        self.assertEqual(request(port,'DELETE','/records/8')[0],200)
        self.assertEqual(request(port,'GET','/records/8')[0],404)
        self.assertEqual(request(port,'GET','/records?after=0'),(200,[changed]))
        self.finish(p,port)
        with sqlite3.connect(app/'items.db') as conn:
            self.assertEqual(conn.execute('SELECT id,value,label FROM items').fetchall(),[(7,99,'新值😀')])
        p,port=self.start([binary,'rest-query'],app)
        self.assertEqual(request(port,'GET','/records/7'),(200,changed))
        self.assertEqual(request(port,'DELETE','/records/7')[0],403)
        self.assertEqual(request(port,'PUT','/records/7',dict(value=0,label='x'))[0],403)
        self.finish(p,port)
    def test_errors_limits_and_busy_transaction(self):
        app=self.install('app');self.cmd(CLI,'project','build','--project',app,'--locked');binary=app/'.moraine/morcrud'
        proc,port=self.start([binary,'write'],app)
        put={'id':1,'value':0,'label':'\x00'*256}
        cases=[('/records/create',dict(put,id=0),400),('/records/create',dict(put,id=1000001),400),
            ('/records/create',dict(put,value=2147483648),400),('/records/create',dict(put,label='中'*86),400),
            ('/records/create',dict(put,label=None),400),('/records/create',b'{"id":1,"id":2,"value":0,"label":"x"}',400),
            ('/records/create',b'{"id":1,"value":1.0,"label":"x"}',400),('/records/create',b'{"id":1,"value":0,"label":"\\ud800"}',400),
            ('/records/create',b'{"id":1,"value":0,"label":"\xc0\x80"}',400),('/records/create?x=1',put,404)]
        for path,data,status in cases:self.assertEqual(self.request(port,path,data)[0],status)
        self.assertEqual(self.request(port,'/records'),(200,[]))
        with sqlite3.connect(app/'items.db',timeout=1) as lock:
            lock.execute('BEGIN IMMEDIATE')
            self.assertEqual(self.request(port,'/records/create',put)[0],503)
            lock.rollback()
        self.assertEqual(self.request(port,'/records/create',put)[0],201)
        for i in range(2,5):self.assertEqual(self.request(port,'/records/create',dict(put,id=i))[0],201)
        self.assertEqual(self.request(port,'/records'),(200,[dict(put,id=i) for i in range(1,5)]))
        self.assertEqual(self.request(port,'/records?after=4'),(200,[]))
        self.assertEqual(self.request(port,'/record?id=1&x=2')[0],400)
        self.assertEqual(self.request(port,'/records/delete',{'id':1})[0],200)
        self.finish(proc,port)
        with sqlite3.connect(app/'items.db') as conn:self.assertEqual(conn.execute('SELECT id,label FROM items ORDER BY id').fetchall(),[(i,put['label']) for i in range(2,5)])
    def test_chinese_locked_controls_mutation(self):
        app=self.install('zh-app');source=app/'main.zh'
        command=[CLI,'zh','run','--project',app,'--locked',source]
        self.assertIn(b'--serve',self.cmd(*command,code=1).stderr)
        proc,port=self.start(command+['--serve'])
        data={'id':7,'value':-4,'label':LABEL}
        self.assertEqual(self.request(port,'/records/create',data)[0],201)
        self.assertEqual(self.request(port,'/record?id=7'),(200,data))
        self.assertEqual(self.request(port,'/records/delete',{'id':7})[0],200)
        self.assertEqual(self.request(port,'/records'),(200,[]))
        self.finish(proc,port);self.assertFalse((app/'items.db').exists())
        source.write_text(source.read_text().replace('= 真','= 假'))
        (app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,source).stdout)
        self.cmd(CLI,'project','lock','--project',app)
        proc,port=self.start(command+['--serve'])
        self.assertEqual(self.request(port,'/records/create',data)[0],403)
        self.assertEqual(self.request(port,'/records'),(200,[]))
        self.assertEqual(self.request(port,'/record?id=7')[0],404)
        self.assertEqual(self.request(port,'/health')[0],200)
        self.finish(proc,port)
    def test_jsonwriter_and_lsp(self):
        f=self.root/'main.mor'
        source='''import writer "std:jsonwrite";import io "std:io";
export fn moraine_main(argc:i32)->i32 {
    using label=alloc_u8(2u32);
    if !buffer_ok(label) {return 1;}
    label[0u32]=192u8;label[1u32]=128u8;
    using bad=writer.quote(borrow label);
    match move bad {ok(data) {return 9;} err(e) {if e!=1u8 {return 8;}}}
    using n=writer.integer(-2147483648);
    match move n {
        ok(value) {match io.write_chunk(1,borrow value,len(value)) {ok(count) {return 0;} err(e) {return 2;}}}
        err(e) {return 3;}
    }
}
'''
        f.write_text(source);self.cmd(CLI,'fmt',f);old=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(old,f.read_bytes())
        binary=self.root/'probe';self.cmd(CLI,'build',f,'-o',binary);self.assertEqual(self.cmd(binary).stdout,b'-2147483648')
        c=Client(self.root);self.addCleanup(c.stop);c.init(self.root);c.open(f,source);self.assertEqual(c.diag(f,1),[])
        self.assertIn('quote',json.dumps(c.ask('hover',f,p(source,'quote',2))['result']))
        c.change(f,2,{'text':source.replace('borrow label','label')});self.assertTrue(any('borrow' in d['message'] for d in c.diag(f,2)))
