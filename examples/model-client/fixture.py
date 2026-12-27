"""Local synthetic chat-completions protocol fixture. No real model/credential/cloud service."""
import argparse,contextlib,http.server,importlib.util,json,pathlib,ssl,sys,tempfile,threading,time
base=pathlib.Path(__file__).resolve().parents[1]/'http-client'/'fixture.py'
spec=importlib.util.spec_from_file_location('moraine_tls_fixture',base)
tls_fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(tls_fixture)
certificates=tls_fixture.certificates
FIXTURE_BEARER='Bearer fixture-moraine-token'

class Handler(tls_fixture.Handler):
    def do_POST(self):
        self.server.attempts+=1
        if self.path!='/v1/chat/completions':
            self.emit(404,b'{"error":"path"}');return
        if self.headers.get_all('Authorization')!=[FIXTURE_BEARER]:
            self.emit(401,b'{"error":"synthetic authorization"}');return
        try:
            if self.headers.get_all('Content-Type')!=['application/json']:raise ValueError
            n=int(self.headers.get('Content-Length','-1'))
            if not 0<n<=8192:raise ValueError
            data=json.loads(self.rfile.read(n))
            if set(data)!= {'model','messages','stream'} or data['stream'] is not False:raise ValueError
            name,msg=data['model'],data['messages']
            if not isinstance(name,str) or not isinstance(msg,list) or len(msg) not in (2,4):raise ValueError
            if any(set(x)!= {'role','content'} or not isinstance(x['content'],str) for x in msg):raise ValueError
            if [x['role'] for x in msg] not in (['system','user'],['system','user','assistant','user']):raise ValueError
            if len(msg[0]['content'].encode())>256 or not 0<len(msg[-1]['content'].encode())<=1024:raise ValueError
            if len(msg)==4 and (not 0<len(msg[1]['content'].encode())<=256 or len(msg[2]['content'].encode())>1024):raise ValueError
        except (ValueError,TypeError,KeyError,AttributeError,OSError):
            self.emit(400,b'{"error":"synthetic request shape"}');return
        # Store only fixture request shape, never bearer token. All data synthetic.
        self.server.requests.append(data)
        if name=='fixture-slow-once' and sum(item['model']==name for item in self.server.requests)==1:time.sleep(2.8)
        if name=='fixture-timeout':time.sleep(3.6)
        if name=='fixture-rate':self.emit(429,b'{"error":"synthetic quota"}');return
        if name=='fixture-error':self.emit(503,b'{"error":"synthetic service"}');return
        if name=='fixture-forbidden':self.emit(403,b'{"error":"synthetic forbidden"}');return
        if name=='fixture-redirect':
            self.emit(302,b'{}',[('Location',f'https://localhost:{self.server.server_port}/trap')]);return
        if name=='fixture-malformed':self.emit(200,b'{"broken":');return
        answer='模拟回复: '+msg[-1]['content']
        finish='stop'
        if name=='fixture-length':answer=answer[:3];finish='length'
        if name=='fixture-empty':answer=''
        if name=='fixture-big':answer='a'*4097
        count=sum(len(m['content']) for m in msg)
        completion=len(answer)
        value={'model':name,'choices':[{'index':0,'message':{'role':'assistant','content':answer},'finish_reason':finish}],
               'usage':{'prompt_tokens':count,'completion_tokens':completion,'total_tokens':count+completion}}
        if name=='fixture-wrongmodel':value['model']='other'
        if name=='fixture-emptychoices':value['choices']=[]
        if name=='fixture-manychoices':value['choices']*=2
        if name=='fixture-index':value['choices'][0]['index']=1
        if name=='fixture-role':value['choices'][0]['message']['role']='user'
        if name=='fixture-null':value['choices'][0]['message']['content']=None
        if name=='fixture-finish':value['choices'][0]['finish_reason']='tool_calls'
        if name=='fixture-missingusage':del value['usage']
        if name=='fixture-negative':value['usage']['prompt_tokens']=-1
        if name=='fixture-overflow':value['usage']={'prompt_tokens':2147483647,'completion_tokens':1,'total_tokens':2147483647}
        if name=='fixture-total':value['usage']['total_tokens']+=1
        body=json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()
        if name=='fixture-duplicate':body=body.replace(b'"content":',b'"content":"first","con\\u0074ent":',1)
        self.emit(200,body)
    def do_GET(self):
        self.server.traps+=1
        self.emit(404,b'{"error":"unexpected"}')

class Server(http.server.ThreadingHTTPServer):
    daemon_threads=False
    def __init__(self,root,certificate):
        super().__init__(('127.0.0.1',0),Handler)
        self.ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);self.ctx.minimum_version=ssl.TLSVersion.TLSv1_2
        self.ctx.load_cert_chain(pathlib.Path(root)/(certificate+'.pem'),pathlib.Path(root)/(certificate+'.key'))
        self.attempts=self.traps=0;self.requests=[]
    def get_request(self):
        conn,address=super().get_request()
        try:
            conn.settimeout(4)
            return self.ctx.wrap_socket(conn,server_side=True),address
        except OSError:
            conn.close();raise
    def handle_error(self,request,client_address):
        if isinstance(sys.exc_info()[1],(BrokenPipeError,ConnectionResetError,ssl.SSLError)):return
        super().handle_error(request,client_address)

@contextlib.contextmanager
def running(root,certificate='valid'):
    server=Server(root,certificate)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:yield server
    finally:server.shutdown();server.server_close();thread.join(timeout=5)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--seconds',type=int,default=60);args=p.parse_args()
    if not 1<=args.seconds<=60:p.error('seconds must be 1–60')
    with tempfile.TemporaryDirectory(prefix='moraine-model-fixture-') as d:
        root=pathlib.Path(d);certificates(root)
        with running(root) as server:
            print(f'port={server.server_port}',flush=True);print(f'ca={root/"ca.pem"}',flush=True)
            time.sleep(args.seconds)
