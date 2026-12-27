"""Real local TLS chat-completions subset, checked Bearer, typed responses and token hygiene."""
import importlib.util,json,pathlib,random,shutil,subprocess,tempfile,unittest
from test_lsp import Client,p
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/'moraine';FIX=ROOT/'examples/model-client'
spec=importlib.util.spec_from_file_location('model_fixture',FIX/'fixture.py');fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
PROMPT='你好😀é👩‍💻 " / \\ \n'
SYSTEM='合成系统指令'
class ModelClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.root=pathlib.Path(cls.tmp.name).resolve()
        cls.certs=cls.root/'certs';cls.certs.mkdir(mode=0o700);fixture.certificates(cls.certs)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def setUp(self):
        td=tempfile.TemporaryDirectory(dir=self.root);self.addCleanup(td.cleanup);self.work=pathlib.Path(td.name)
        self.archive=self.work/'model.morpkg';self.cmd(CLI,'package','pack','--project',FIX/'provider','-o',self.archive)
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.work,capture_output=True,timeout=60)
        self.assertEqual(r.returncode,code,r.stderr.decode(errors='replace'));self.assertNotIn(b'Traceback',r.stderr);return r
    def ca(self,name='ca'):return (self.certs/(name+'.pem')).read_text()
    def install(self,name,port=0):
        app=self.work/name;shutil.copytree(FIX/name,app)
        if name=='zh-app':
            z=app/'main.zh';text=z.read_text().replace('端口: 整数 = 0',f'端口: 整数 = {port}').replace('证书: 文本 = ""','证书: 文本 = '+json.dumps(self.ca()))
            text=text.replace('用户文本: 文本 = "你好😀é👩‍💻"','用户文本: 文本 = '+json.dumps('你好😀é👩‍💻\x00',ensure_ascii=False))
            z.write_text(text)
            (app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,z).stdout)
        self.cmd(CLI,'package','install','--project',app,'--alias','model',self.archive)
        self.cmd(CLI,'project','lock','--project',app)
        return app
    def native(self):
        app=self.install('app');self.cmd(CLI,'project','build','--project',app,'--locked')
        return app,app/'.moraine/morchat'
    def chat(self,binary,port,model='fixture-echo',prompt=PROMPT,mode='fixture',ca=None,code=0):
        r=self.cmd(binary,port,self.ca() if ca is None else ca,model,prompt,mode,code=code)
        if code:self.assertEqual(r.stdout,b'')
        self.assertNotIn(b'fixture-moraine-token',r.stdout+r.stderr)
        return r.stdout
    def want(self,prompt,answer,finish='stop'):
        a=len(SYSTEM)+len(prompt);b=len(answer)
        return (answer+f'\nusage={a},{b},{a+b}\nfinish={finish}\n').encode()
    def test_real_native_model_success_and_typed_errors(self):
        app,binary=self.native()
        with fixture.running(self.certs) as server:
            port=server.server_port
            self.assertEqual(self.chat(binary,port),self.want(PROMPT,'模拟回复: '+PROMPT))
            self.assertEqual(server.requests[-1],{'model':'fixture-echo','messages':[{'role':'system','content':SYSTEM},{'role':'user','content':PROMPT}],'stream':False})
            self.assertEqual(self.chat(binary,port,'fixture-length'),self.want(PROMPT,'模拟回','length'))
            self.assertEqual(self.chat(binary,port,'fixture-empty'),self.want(PROMPT,''))
            self.chat(binary,port,mode='wrong',code=21)
            self.chat(binary,port,'fixture-forbidden',code=21)
            self.chat(binary,port,'fixture-rate',code=22)
            self.chat(binary,port,'fixture-error',code=23)
            self.chat(binary,port,'fixture-redirect',code=25)
            self.assertEqual(server.traps,0)
            seen=server.attempts
            self.chat(binary,port,mode='inject',code=20)
            self.chat(binary,port,model='bad/model',code=20)
            self.chat(binary,port,prompt='',code=20)
            self.chat(binary,port,prompt='x'*1025,code=20)
            self.assertEqual(server.attempts,seen)
            self.chat(binary,port,ca=self.ca('wrong'),code=25)
            self.assertEqual(server.attempts,seen)
            self.assertEqual(self.chat(binary,port),self.want(PROMPT,'模拟回复: '+PROMPT))
        report=json.loads(self.cmd(CLI,'project','capabilities','--project',app).stdout)
        self.assertIn('net.loopback.client',report['required']);self.assertFalse({'ffi','unsafe','net.loopback'}&set(report['required']))
        config=json.loads((app/'moraine.json').read_text());config['capabilities'].remove('net.loopback.client');config['capabilities'].append('net.loopback')
        (app/'moraine.json').write_text(json.dumps(config))
        self.assertIn(b'net.loopback.client',self.cmd(CLI,'project','lock','--project',app,code=1).stderr)
    def test_schema_fail_closed(self):
        _,binary=self.native()
        with fixture.running(self.certs) as server:
            for case in ('wrongmodel','emptychoices','manychoices','index','role','null','finish','missingusage','negative','overflow','total','duplicate','malformed','big'):
                self.chat(binary,server.server_port,'fixture-'+case,code=24)
            prompt='中'*340+'abcd' # exactly 1024 UTF-8 bytes
            self.assertEqual(self.chat(binary,server.server_port,prompt=prompt),self.want(prompt,'模拟回复: '+prompt))
    def test_chinese_locked_model(self):
        with fixture.running(self.certs) as server:
            app=self.install('zh-app',server.server_port);source=app/'main.zh'
            cmd=[CLI,'zh','run','--project',app,'--locked',source]
            self.assertIn(b'--connect',self.cmd(*cmd,code=1).stderr)
            prompt='你好😀é👩‍💻\x00';answer='模拟回复: '+prompt
            self.assertEqual(self.cmd(*cmd,'--connect').stdout,(answer+'\n'+str(len(SYSTEM)+len(prompt)+len(answer))+'\n').encode())
            self.assertEqual(server.requests[-1]['messages'][1]['content'],prompt)
            source.write_text(source.read_text().replace('fixture-moraine-token','fixture-wrong-token'))
            (app/'main.mor').write_bytes(self.cmd(CLI,'zh','lower','--project',app,source).stdout)
            self.cmd(CLI,'project','lock','--project',app)
            self.assertEqual(self.cmd(*cmd,'--connect',code=21).stdout,b'')
    def test_json_array_at_and_lsp(self):
        rng=random.Random(91);lines=['import j "std:json"; export fn main()->i32 {']
        for case in range(32):
            values=[rng.choice([None,False,rng.randint(-999,999),{"nested":[1,2]},["中",1],"a,]"]) for _ in range(case%7)]
            parts=[json.dumps(v,ensure_ascii=False,separators=(',',':')) for v in values]
            raw='[ '+', '.join(parts)+' ]';offset=2
            lines.append('if true { using text=string_utf8();if !str_append(text,'+json.dumps(raw,ensure_ascii=False)+') {return 1;}')
            for i,item in enumerate(parts):
                lines.append(f'if j.array_at(borrow text,0u32,len(text),{i}u32)!={offset}u32 {{return 2;}}')
                offset+=len(item.encode())+2
            lines.append(f'if j.array_at(borrow text,0u32,len(text),{len(parts)}u32)!=j.absent() {{return 3;}}')
            lines.append('if j.array_at(borrow text,4294967295u32,len(text),0u32)!=j.invalid() {return 4;} }')
        lines.append('using bad=string_utf8(); if !str_append(bad,"[1,2") {return 1;} if j.array_at(borrow bad,0u32,len(bad),0u32)!=j.invalid() {return 5;} return 0;}')
        f=self.work/'array.mor';f.write_text('\n'.join(lines));exe=self.work/'array'
        self.cmd(CLI,'build',f,'-o',exe);self.cmd(exe)
        source='''import j "std:json"; export fn main()->i32 {
    using data=string_utf8();if !str_append(data,"[1]") {return 1;}
    let offset:u32=j.array_at(borrow data,0u32,len(data),0u32);
    if offset!=1u32 {return 2;} return 0;
}
'''
        f.write_text(source);self.cmd(CLI,'fmt',f);old=f.read_bytes();self.cmd(CLI,'fmt',f);self.assertEqual(old,f.read_bytes())
        c=Client(self.work);self.addCleanup(c.stop);c.init(self.work);c.open(f,source);self.assertEqual(c.diag(f,1),[])
        self.assertIn('array_at',json.dumps(c.ask('hover',f,p(source,'array_at',2))['result']))
        c.change(f,2,{'text':source.replace('borrow data','data')});self.assertTrue(any('borrow' in d['message'] for d in c.diag(f,2)))
    def test_bearer_not_reused_same_process(self):
        source='''import c "std:httpclient";import io "std:io";import text "std:text";
export fn moraine_main(argc:i32)->i32 {
    using p=alloc_u8(16u32);let n:u32=io.read_arg(argc,1,borrow mut p);
    var port:i32=0; match text.parse_i32(borrow p,0u32,n) {ok(v) {port=v;} err(e) {return 1;}}
    using raw=alloc_u8(16384u32);let size:u32=io.read_arg(argc,2,borrow mut raw);
    using ca=string_utf8();if !str_append(ca,borrow raw,size) {return 1;}
    using path=string_utf8();if !str_append(path,"/v1/chat/completions") {return 1;}
    using body=string_utf8();if !str_append(body,"{}") {return 1;}
    using tok=string_utf8();if !str_append(tok,"fixture-moraine-token") {return 1;}
    using first=c.request_bearer(port,borrow path,borrow body,borrow ca,borrow tok);
    match move first {ok(reply) {if reply.status!=400 {return 2;}} err(e) {return 3;}}
    using second=c.request(true,true,port,borrow path,borrow body,borrow ca);
    match move second {ok(reply) {if reply.status!=401 {return 4;}} err(e) {return 5;}}
    return 0;
}
'''
        f=self.work/'reuse.mor';f.write_text(source);exe=self.work/'reuse';self.cmd(CLI,'build',f,'-o',exe)
        with fixture.running(self.certs) as server:
            self.cmd(exe,server.server_port,self.ca());self.assertEqual(server.attempts,2);self.assertEqual(server.requests,[])
