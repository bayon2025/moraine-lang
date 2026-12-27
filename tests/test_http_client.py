"""Native HTTP(S) transport: real local ephemeral CA, bounded JSON, locked Chinese and no redirect/proxy."""
import importlib.util,json,os,pathlib,shutil,socket,subprocess,tempfile,time,unittest
from test_lsp import Client,p
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/'moraine';FIX=ROOT/'examples/http-client'
spec=importlib.util.spec_from_file_location('client_fixture',FIX/'fixture.py');fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
class HttpClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.root=pathlib.Path(cls.tmp.name).resolve()
        cls.certs=cls.root/'certs';cls.certs.mkdir(mode=0o700)
        fixture.certificates(cls.certs)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def setUp(self):
        td=tempfile.TemporaryDirectory(dir=self.root);self.addCleanup(td.cleanup);self.work=pathlib.Path(td.name)
        self.archive=self.work/'localclient.morpkg'
        self.cmd(CLI,'package','pack','--project',FIX/'provider','-o',self.archive)
    def cmd(self,*args,code=0,env=None):
        r=subprocess.run(list(map(str,args)),cwd=self.work,env=env,capture_output=True,timeout=60)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',r.stderr);return r
    def install(self,name,port=0,tls=False):
        app=self.work/name;shutil.copytree(FIX/name,app)
        if name=='zh-app':
            z=app/'main.zh';text=z.read_text().replace('端口: 整数 = 0',f'端口: 整数 = {port}')
            if tls:text=text.replace('安全连接: 布尔 = 假','安全连接: 布尔 = 真').replace('证书: 文本 = ""','证书: 文本 = '+json.dumps(self.ca(),ensure_ascii=False))
            z.write_text(text)
            (app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,z).stdout)
        self.cmd(CLI,'package','install','--project',app,'--alias','service',self.archive)
        self.cmd(CLI,'project','lock','--project',app)
        return app
    def native(self):
        app=self.install('app');self.cmd(CLI,'project','build','--project',app,'--locked')
        return app,app/'.moraine/morclient'
    def ca(self,name='ca'):return (self.certs/(name+'.pem')).read_text()
    def request(self,binary,port,path='/health',body='',tls=False,ca=None,code=0,env=None):
        result=self.cmd(binary,'https' if tls else 'http',port,path,'post' if body else 'get',body,self.ca() if tls and ca is None else ca or '',code=code,env=env)
        if code:
            self.assertEqual(result.stdout,b'');return None
        status,raw=result.stdout.split(b'\n',1);return int(status),json.loads(raw)
    def test_actual_http_and_tls_and_status(self):
        app,binary=self.native()
        for mode in (None,'valid'):
            with fixture.running(self.certs,mode) as server:
                port=server.server_port
                self.assertEqual(self.request(binary,port,tls=bool(mode)),(200,{'ok':1}))
                msg='你好😀é👩‍💻\x00\n"\\'
                self.assertEqual(self.request(binary,port,'/echo',json.dumps({'text':msg},ensure_ascii=False),tls=bool(mode)),(200,{'text':'回声: '+msg}))
                self.assertEqual(self.request(binary,port,'/status',tls=bool(mode)),(422,{'error':'synthetic'}))
                self.assertEqual(self.request(binary,port,'/max',tls=bool(mode)),(200,'a'*8190))
                # Real ambient proxy is ignored, even with NO_PROXY cleared. No attempt to proxy.
                env=dict(os.environ,http_proxy='http://127.0.0.1:1',https_proxy='http://127.0.0.1:1',ALL_PROXY='http://127.0.0.1:1',NO_PROXY='',no_proxy='')
                self.assertEqual(self.request(binary,port,tls=bool(mode),env=env),(200,{'ok':1}))
                self.assertEqual(len(server.seen),5)
        config=json.loads((app/'moraine.json').read_text());report=json.loads(self.cmd(CLI,'project','capabilities','--project',app).stdout)
        self.assertIn('net.loopback.client',report['required']);self.assertNotIn('net.loopback',report['required']);self.assertNotIn('ffi',report['required']);self.assertFalse(report['missing'])
        config['capabilities'].remove('net.loopback.client');config['capabilities'].append('net.loopback');(app/'moraine.json').write_text(json.dumps(config))
        self.assertIn(b'net.loopback.client',self.cmd(CLI,'project','lock','--project',app,code=1).stderr)
        del config['capabilities'];(app/'moraine.json').write_text(json.dumps(config))
        self.assertIn(b'explicit capabilities',self.cmd(CLI,'project','check','--project',app,code=1).stderr)
    def test_tls_trust_denials(self):
        _,binary=self.native()
        for name in ('wronghost','expired'):
            with fixture.running(self.certs,name) as server:
                self.request(binary,server.server_port,tls=True,code=12)
                self.assertFalse(server.seen)
        with fixture.running(self.certs,'valid') as server:
            self.request(binary,server.server_port,tls=True,ca=self.ca('wrong'),code=12)
            self.request(binary,server.server_port,tls=True,ca='',code=12)
            self.request(binary,server.server_port,tls=True,ca='not a certificate',code=12)
            self.assertFalse(server.seen)
            self.assertEqual(self.request(binary,server.server_port,tls=True),(200,{'ok':1}))
    def test_bounds_and_no_redirect_or_log(self):
        _,binary=self.native()
        with fixture.running() as server:
            port=server.server_port
            for path,code in [('/duplicate',11),('/badtype',11),('/chunk',11),('/short',11),('/longheader',15),('/encoded',11),('/badjson',16),('/badutf8',16),('/large',15),('/redirect',11),('/slow',13)]:
                self.request(binary,port,path,code=code)
            self.assertNotIn(('GET','/trap'),server.seen)
            count=len(server.seen)
            for path in ['http://127.0.0.1:1/x','//localhost/x','/a/../x','/x%0d%0a','/x#x','/x\nX: a']:
                self.request(binary,port,path,code=11)
            self.request(binary,port,'/echo',body='bad',code=11)
            keylog=self.work/'must-not-exist'
            self.request(binary,port,code=11,env=dict(os.environ,SSLKEYLOGFILE=str(keylog)))
            self.assertFalse(keylog.exists());self.assertEqual(len(server.seen),count)
            self.assertEqual(self.request(binary,port),(200,{'ok':1}))
    def test_locked_chinese_real_tls(self):
        with fixture.running(self.certs,'valid') as server:
            app=self.install('zh-app',server.server_port,True);source=app/'main.zh';cmd=[CLI,'zh','run','--project',app,'--locked',source]
            self.assertIn(b'--connect',self.cmd(*cmd,code=1).stderr)
            self.assertEqual(self.cmd(*cmd,'--connect').stdout,'回声: 你好😀é👩‍💻\n'.encode())
            self.assertEqual(server.seen,[('POST','/echo')])
            self.cmd(*cmd,'--serve',code=1)
    def test_lsp_fmt_and_core(self):
        f=self.work/'main.mor'
        source='''import client "std:httpclient";
export fn moraine_main(argc:i32)->i32 {
    using path=string_utf8();using body=string_utf8();using ca=string_utf8();
    if !str_append(path,"/health") {return 1;}
    using reply=client.request(false,false,12345,borrow path,borrow body,borrow ca);
    match move reply {ok(data) {return 0;} err(e) {return 2;}}
}
'''
        f.write_text(source);self.cmd(CLI,'fmt',f);before=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(before,f.read_bytes())
        self.cmd(CLI,'check',f);self.cmd(CLI,'check',f,'--profile','core',code=1)
        c=Client(self.work);self.addCleanup(c.stop);c.init(self.work);c.open(f,source);self.assertEqual(c.diag(f,1),[])
        self.assertIn('request',json.dumps(c.ask('hover',f,p(source,'request',2))['result']))
        c.change(f,2,{'text':source.replace('borrow path','path')})
        self.assertTrue(any('borrow' in d['message'] for d in c.diag(f,2)))
