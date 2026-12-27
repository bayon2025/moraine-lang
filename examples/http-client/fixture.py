"""Synthetic local-only HTTP/TLS fixture. All certificate material created in temporary directory."""
import argparse,contextlib,http.server,json,pathlib,ssl,subprocess,tempfile,threading,time

def openssl(root,*args):
    subprocess.run(['openssl',*map(str,args)],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,check=True,timeout=20)
def certificates(root):
    root=pathlib.Path(root)
    (root/'ca.cnf').write_text('[req]\ndistinguished_name=dn\nx509_extensions=ca_ext\nprompt=no\n[dn]\nCN=Moraine synth CA\n[ca_ext]\nbasicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign,cRLSign\n')
    for name in ('ca','wrong'):
        openssl(root,'req','-x509','-newkey','rsa:2048','-nodes','-days','1','-config','ca.cnf','-keyout',name+'.key','-out',name+'.pem')
    for name,hostname in [('valid','localhost'),('wronghost','not-localhost.invalid'),('expired','localhost')]:
        openssl(root,'req','-newkey','rsa:2048','-nodes','-subj','/CN='+hostname,'-keyout',name+'.key','-out',name+'.csr')
        ext=f'subjectAltName=DNS:{hostname}\nextendedKeyUsage=serverAuth\nbasicConstraints=critical,CA:FALSE\n'
        if name!='expired':
            (root/'leaf.ext').write_text(ext)
            openssl(root,'x509','-req','-in',name+'.csr','-CA','ca.pem','-CAkey','ca.key','-CAcreateserial','-days','1','-extfile','leaf.ext','-out',name+'.pem')
        else:
            (root/'index.txt').write_text('');(root/'serial').write_text('0100\n');(root/'newcerts').mkdir()
            (root/'expired.cnf').write_text('[ca]\ndefault_ca=test\n[test]\ndatabase=index.txt\nnew_certs_dir=newcerts\ncertificate=ca.pem\nprivate_key=ca.key\nserial=serial\ndefault_md=sha256\npolicy=policy_any\ndefault_days=1\nx509_extensions=leaf\n[policy_any]\ncommonName=supplied\n[leaf]\n'+ext)
            openssl(root,'ca','-batch','-config','expired.cnf','-startdate','20240101000000Z','-enddate','20240102000000Z','-notext','-in',name+'.csr','-out',name+'.pem')

class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def log_message(self,*args):pass
    def setup(self):
        super().setup();self.connection.settimeout(4)
    def emit(self,status,body,headers=()):
        self.send_response(status)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Connection','close')
        for key,val in headers:self.send_header(key,val)
        self.end_headers()
        try:self.wfile.write(body)
        except OSError:pass
        self.close_connection=True
    def do_POST(self):
        self.server.seen.append((self.command,self.path))
        try:
            n=int(self.headers.get('Content-Length','-1'))
            if not 0<n<=8192:raise ValueError
            data=json.loads(self.rfile.read(n))
            if self.path!='/echo' or not isinstance(data,dict) or not isinstance(data.get('text'),str):raise ValueError
            # The prefix is generated on the actual server, not a static client reply.
            body=json.dumps({'text':'回声: '+data['text']},ensure_ascii=False).encode()
            self.emit(200,body)
        except (ValueError,TypeError,OSError):self.emit(400,b'{"error":"invalid"}')
    def do_GET(self):
        self.server.seen.append((self.command,self.path))
        if self.path=='/status':self.emit(422,b'{"error":"synthetic"}');return
        if self.path=='/redirect':self.emit(302,b'{}',[('Location',f'http://127.0.0.1:{self.server.server_port}/trap')]);return
        if self.path=='/slow':
            time.sleep(3.6)
            try:self.emit(200,b'{}')
            except (BrokenPipeError,ConnectionResetError,ssl.SSLError):pass
            return
        if self.path=='/badjson':self.emit(200,b'{"bad":1');return
        if self.path=='/badutf8':self.emit(200,b'"\xc0\x80"');return
        if self.path=='/max':self.emit(200,b'"'+b'a'*8190+b'"');return
        if self.path=='/large':self.emit(200,b'"'+b'a'*8191+b'"');return
        responses={
            '/duplicate':b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\ncontent-length: 2\r\nConnection: close\r\n\r\n{}',
            '/badtype':b'HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}',
            '/chunk':b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n2\r\n{}\r\n0\r\n\r\n',
            '/short':b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 3\r\nConnection: close\r\n\r\n{}',
            '/longheader':b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\nX-Large: '+b'x'*4096+b'\r\n\r\n{}',
            '/encoded':b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\nContent-Encoding: gzip\r\n\r\n{}',
        }
        if self.path in responses:
            try:self.wfile.write(responses[self.path])
            except OSError:pass
            self.close_connection=True;return
        self.emit(200,b'{"ok":1}')

@contextlib.contextmanager
def running(root=None,certificate=None):
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler)
    server.seen=[]
    server.daemon_threads=False # join bounded fixture workers on close
    if certificate:
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(pathlib.Path(root)/(certificate+'.pem'),pathlib.Path(root)/(certificate+'.key'))
        server.socket=ctx.wrap_socket(server.socket,server_side=True)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:yield server
    finally:server.shutdown();server.server_close();thread.join(timeout=5)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--tls',action='store_true');p.add_argument('--seconds',type=int,default=30)
    args=p.parse_args()
    if not 1<=args.seconds<=60:p.error('seconds must be 1–60')
    with tempfile.TemporaryDirectory(prefix='moraine-loopback-fixture-') as name:
        root=pathlib.Path(name)
        if args.tls:certificates(root)
        with running(root,'valid' if args.tls else None) as server:
            print(f'port={server.server_port}',flush=True)
            if args.tls:print(f'ca={root/"ca.pem"}',flush=True)
            time.sleep(args.seconds)
