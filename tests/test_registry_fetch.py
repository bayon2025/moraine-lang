"""Real local TLS fixture, strict signed-before-download and transactional denial paths."""
import contextlib
import hashlib
import http.server
import json
import os
import pathlib
import shutil
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT=pathlib.Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'

@unittest.skipUnless(shutil.which('openssl'),'OpenSSL unavailable')
class FetchTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=pathlib.Path(temp.name).resolve()
        self.demo=self.root/'demo';shutil.copytree(ROOT/'examples/package-resolver-demo',self.demo)
        self.app=self.demo/'app';self.cache=self.root/'cache';self.trust=self.root/'trust.json'
        self.key=self.root/'signing.pem';pub=self.root/'public.pem'
        self.cmd('openssl','genpkey','-algorithm','Ed25519','-out',self.key);os.chmod(self.key,0o600)
        self.cmd('openssl','pkey','-in',self.key,'-pubout','-out',pub)
        fp=json.loads(self.cmd(CLI,'registry','fingerprint','--public-key',pub))['fingerprint']
        self.cmd(CLI,'registry','trust','--repo','demo','--public-key',pub,'--fingerprint',fp,'--trust',self.trust)
        self.one=self.root/'one.morpkg';self.two=self.root/'two.morpkg'
        self.cmd(CLI,'package','pack','--project',self.demo/'number-1','-o',self.one)
        self.cmd(CLI,'package','pack','--project',self.demo/'number-2','-o',self.two)
        self.r1=self.sign('r1',1,self.one);self.r2=self.sign('r2',2,self.one,self.two)
        self.tls_key,self.cert=self.cert_for('tls','IP:127.0.0.1')
    def cmd(self,*args,code=0,env=None):
        r=subprocess.run(list(map(str,args)),capture_output=True,timeout=75,env=env)
        self.assertEqual(r.returncode,code,(args,r.stderr));self.assertNotIn(b'Traceback',r.stderr)
        return r.stdout if code==0 else r.stderr
    def cert_for(self,label,san):
        key=self.root/(label+'-key.pem');cert=self.root/(label+'-cert.pem')
        self.cmd('openssl','req','-x509','-newkey','rsa:2048','-nodes','-keyout',key,'-out',cert,
                 '-days','2','-subj','/CN=synthetic-loopback','-addext','subjectAltName='+san)
        os.chmod(key,0o600);return key,cert
    def sign(self,name,sequence,*archives,expires=None):
        path=self.root/name
        self.cmd(CLI,'registry','sign','--repo','demo','--sequence',sequence,'--expires',expires or int(time.time())+3600,
                 '--private-key',self.key,'--output',path,*archives)
        return path
    @contextlib.contextmanager
    def server(self,repo,key=None,cert=None,mutate=None,peers=None):
        requests=[]
        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version='HTTP/1.1'
            def log_message(self,*args):pass
            def do_GET(self):
                if peers is not None:peers.append(self.client_address)
                requests.append((self.path,dict(self.headers)))
                name=self.path.removeprefix('/repo/')
                path=repo/name
                if self.path!='/repo/'+name or '/' in name or not path.is_file():
                    self.send_error(404);return
                data=path.read_bytes();status=200;headers=[('Content-Length',str(len(data))),('Connection','close')]
                if peers is not None:headers.pop()
                if mutate:status,headers,data=mutate(name,status,headers,data)
                try:
                    self.send_response(status)
                    for k,v in headers:self.send_header(k,v)
                    self.end_headers();self.wfile.write(data)
                except (OSError,ssl.SSLError):pass
                self.close_connection=peers is None
        server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.load_cert_chain(str(cert or self.cert),str(key or self.tls_key))
        server.socket=context.wrap_socket(server.socket,server_side=True)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:yield f'https://127.0.0.1:{server.server_port}/repo',requests
        finally:server.shutdown();server.server_close();thread.join(timeout=3)
    def fetch(self,url,code=0,ca=None,allow=True,env=None):
        return self.cmd(CLI,'registry','fetch','--url',url,'--trust',self.trust,'--cache',self.cache,
                        '--ca-file',ca or self.cert,*(['--allow-loopback'] if allow else []),code=code,env=env)
    def publisher(self,trust,name,seq,*archives,previous=None,expires=None,code=0,key=None):
        return self.cmd(CLI,'registry','publish','--repo','demo','--sequence',seq,
                        '--expires',expires if expires is not None else int(time.time())+3600,
                        '--private-key',key or self.key,'--trust',trust,'--output',self.root/name,
                        *(['--previous',previous] if previous else []),*archives,code=code)

    def test_publisher_native_https_update_and_reproducibility(self):
        publisher=self.root/'publisher.json';shutil.copyfile(self.trust,publisher)
        other=self.root/'publisher2.json';shutil.copyfile(self.trust,other)
        expires=int(time.time())+3600
        out=json.loads(self.publisher(publisher,'p1',1,self.one,expires=expires))
        self.publisher(other,'p1-copy',1,self.one,expires=expires)
        self.assertEqual(out['status'],'published-local')
        p1=self.root/'p1';p2=self.root/'p2'
        self.assertEqual({p.name:p.read_bytes() for p in p1.iterdir()},
                         {p.name:p.read_bytes() for p in (self.root/'p1-copy').iterdir()})
        with self.server(p1) as (url,_):self.fetch(url)
        self.cmd(CLI,'package','resolve','--project',self.app,'--cache',self.cache,'--trust',self.trust)
        self.cmd(CLI,'project','lock','--project',self.app)
        lock=(self.app/'moraine.lock').read_bytes()
        self.assertEqual(self.cmd(CLI,'project','run','--locked','--project',self.app),b'value=42\n')
        self.publisher(publisher,'p2',2,self.two,previous=p1,expires=expires)
        self.assertEqual(len(list(p2.iterdir())),4)
        with self.server(p2) as (url,_):self.fetch(url)
        self.cmd(CLI,'package','resolve','--project',self.app,'--cache',self.cache,'--trust',self.trust)
        self.assertEqual(lock,(self.app/'moraine.lock').read_bytes())
        self.assertEqual(self.cmd(CLI,'project','run','--locked','--project',self.app),b'value=42\n')
        self.cmd(CLI,'package','resolve','--project',self.app,'--cache',self.cache,'--trust',self.trust,'--update')
        self.cmd(CLI,'project','lock','--project',self.app)
        self.assertEqual(self.cmd(CLI,'project','run','--locked','--project',self.app),b'value=43\n')

    def test_signed_update_alias_downgrade_and_used_remove(self):
        opts=['--project',self.app,'--cache',self.cache,'--trust',self.trust]
        with self.server(self.r1) as (url,_):self.fetch(url)
        self.cmd(CLI,'package','resolve',*opts)
        self.cmd(CLI,'project','lock','--project',self.app)
        before=(self.app/'moraine.lock').read_bytes()
        with self.server(self.r2) as (url,_):self.fetch(url)
        self.cmd(CLI,'update','number',*opts,'--dry-run')
        self.assertEqual(before,(self.app/'moraine.lock').read_bytes())
        self.cmd(CLI,'update','number@1.1.0',*opts)
        after=(self.app/'moraine.lock').read_bytes()
        self.assertNotEqual(before,after)
        self.assertIn(b'cannot downgrade',self.cmd(CLI,'update','number@1.0.0',*opts,code=1))
        self.cmd(CLI,'remove','number',*opts,code=1)
        self.assertEqual(after,(self.app/'moraine.lock').read_bytes())
        self.assertEqual(self.cmd(CLI,'project','run','--locked','--project',self.app),b'value=43\n')

    def test_publisher_rejects_conflict_and_stale_floor(self):
        publisher=self.root/'publisher.json';shutil.copyfile(self.trust,publisher)
        expires=int(time.time())+3600
        self.publisher(publisher,'p1',1,self.one,expires=expires)
        p1=self.root/'p1';state=publisher.read_bytes()
        altered=self.demo/'number-1'
        source=next(altered.rglob('*.mor'));source.write_text(source.read_text()+'\n// changed\n')
        conflict=self.root/'conflict.morpkg';self.cmd(CLI,'package','pack','--project',altered,'-o',conflict)
        self.assertIn(b'replaces existing package',self.publisher(publisher,'bad',2,conflict,previous=p1,code=1))
        self.assertIn(b'previous signed snapshot required',self.publisher(publisher,'bad',2,self.two,code=1))
        self.assertIn(b'expiry',self.publisher(publisher,'bad',2,self.two,previous=p1,expires=1,code=1))
        wrong=self.root/'wrong.pem';self.cmd('openssl','genpkey','-algorithm','Ed25519','-out',wrong);os.chmod(wrong,0o600)
        self.assertIn(b'pinned trust',self.publisher(publisher,'bad',2,self.two,previous=p1,key=wrong,code=1))
        self.assertEqual(publisher.read_bytes(),state);self.assertFalse((self.root/'bad').exists())
        self.publisher(publisher,'p2',2,self.two,previous=p1,expires=expires)
        state=publisher.read_bytes()
        self.assertIn(b'rollback floor',self.publisher(publisher,'bad',3,self.one,previous=p1,code=1))
        self.assertEqual(publisher.read_bytes(),state);self.assertFalse((self.root/'bad').exists())
        # Retry exact signed bytes in a new directory, e.g. after floor-first rename failure.
        self.publisher(publisher,'retry',2,self.two,previous=p1,expires=expires)
        self.assertEqual(publisher.read_bytes(),state)
        self.assertEqual((self.root/'retry/index.json').read_bytes(),(self.root/'p2/index.json').read_bytes())
        self.assertIn(b'same sequence',self.publisher(publisher,'bad',2,self.two,previous=p1,expires=expires+1,code=1))

    def test_publisher_rotation_and_rename_failure_retry(self):
        from moraine_registry import publish
        publisher=self.root/'publisher.json';shutil.copyfile(self.trust,publisher)
        expires=int(time.time())+3600
        self.publisher(publisher,'p1',1,self.one,expires=expires)
        p1=self.root/'p1'
        key=self.root/'next.pem';pub=self.root/'next-public.pem';cert=self.root/'rotation'
        self.cmd('openssl','genpkey','-algorithm','Ed25519','-out',key);os.chmod(key,0o600)
        self.cmd('openssl','pkey','-in',key,'-pubout','-out',pub)
        fp=json.loads(self.cmd(CLI,'registry','fingerprint','--public-key',pub))['fingerprint']
        self.cmd(CLI,'registry','rotation-sign','--repo','demo','--epoch',1,'--old-private-key',self.key,
                 '--new-private-key',key,'--output',cert)
        self.cmd(CLI,'registry','rotate','--trust',publisher,'--certificate',cert,'--fingerprint',fp)
        self.assertIn(b'pinned trust',self.publisher(publisher,'bad',2,self.two,previous=p1,code=1))
        target=self.root/'p2'
        real_rename=os.rename
        def fail_final(src,dst):
            if pathlib.Path(dst)==target:raise OSError('synthetic final rename failure')
            return real_rename(src,dst)
        with patch('moraine_registry.os.rename',side_effect=fail_final):
            with self.assertRaisesRegex(OSError,'synthetic final rename failure'):
                publish('demo',2,expires,key,[self.two],target,publisher,p1)
        self.assertFalse(target.exists())
        self.assertEqual(json.loads(publisher.read_bytes())['sequence'],2)
        result=json.loads(self.publisher(publisher,'p2',2,self.two,previous=p1,expires=expires,key=key))
        self.assertEqual(result['epoch'],2)
        self.cmd(CLI,'registry','verify','--trust',publisher,'--repository',target)
        self.cmd(CLI,'registry','revoke','--trust',publisher,'--fingerprint',fp)
        self.assertIn(b'revoked',self.publisher(publisher,'p3',3,self.two,previous=target,key=key,code=1))

    def test_real_tls_signed_fetch_native_offline_and_no_proxy(self):
        with self.server(self.r1) as (url,requests):
            env={**os.environ,'HTTPS_PROXY':'http://127.0.0.1:1','HTTP_PROXY':'http://127.0.0.1:1','ALL_PROXY':'http://127.0.0.1:1'}
            result=json.loads(self.fetch(url,env=env));self.assertEqual(result['transport'],'https')
            self.assertEqual([r[0] for r in requests[:2]],['/repo/index.json','/repo/index.sig'])
            self.assertEqual(len(requests),3)
            for _,headers in requests:self.assertFalse({'Authorization','Proxy-Authorization','Cookie'}&set(headers))
        self.cmd(CLI,'package','resolve','--project',self.app,'--cache',self.cache,'--trust',self.trust)
        self.cmd(CLI,'project','lock','--project',self.app)
        self.assertEqual(self.cmd(CLI,'project','run','--locked','--project',self.app),b'value=42\n')
        old=(self.app/'moraine.lock').read_bytes()
        with self.server(self.r2) as (url,requests):
            self.fetch(url);self.assertEqual(len(requests),4)
        self.cmd(CLI,'package','resolve','--project',self.app,'--cache',self.cache,'--trust',self.trust)
        self.assertEqual(self.cmd(CLI,'project','run','--locked','--project',self.app),b'value=42\n')
        self.assertEqual((self.app/'moraine.lock').read_bytes(),old)
        self.cmd(CLI,'package','resolve','--project',self.app,'--cache',self.cache,'--trust',self.trust,'--update')
        self.cmd(CLI,'project','lock','--project',self.app)
        self.assertEqual(self.cmd(CLI,'project','run','--locked','--project',self.app),b'value=43\n')
        # Stale signed index rejected before any archive GET.
        with self.server(self.r1) as (url,requests):
            self.assertIn(b'rollback',self.fetch(url,code=1));self.assertEqual(len(requests),2)
    def test_tls_denials_and_no_archive_before_verified_index(self):
        with self.server(self.r1) as (url,requests):
            self.assertIn(b'non-public',self.fetch(url,code=1,allow=False));self.assertEqual(requests,[])
            for bad in ('http'+url[5:],url+'?x=1',url+'#x',url+'/../escape',url+'/%2e%2e'):
                self.fetch(bad,code=1)
            self.assertEqual(requests,[])
        wrong_key,wrong_cert=self.cert_for('wrong-san','DNS:localhost')
        with self.server(self.r1,key=wrong_key,cert=wrong_cert) as (url,requests):
            self.fetch(url,ca=wrong_cert,code=1);self.assertEqual(requests,[])
        with self.server(self.r1) as (url,requests):
            self.fetch(url,ca=wrong_cert,code=1);self.assertEqual(requests,[])
        def bad_sig(name,status,headers,data):
            return status,headers,(bytes([data[0]^1])+data[1:] if name=='index.sig' else data)
        with self.server(self.r1,mutate=bad_sig) as (url,requests):
            self.assertIn(b'OpenSSL',self.fetch(url,code=1));self.assertEqual(len(requests),2)
        expired=self.sign('expired',3,self.one,self.two,expires=int(time.time())-1)
        with self.server(expired) as (url,requests):
            self.assertIn(b'expired',self.fetch(url,code=1));self.assertEqual(len(requests),2)
        def redirect(name,status,headers,data):return 302,[('Location','https://127.0.0.1:1/escape'),('Content-Length','0')],b''
        with self.server(self.r1,mutate=redirect) as (url,requests):
            self.assertIn(b'redirects refused',self.fetch(url,code=1));self.assertEqual(len(requests),1)
        def delayed(name,status,headers,data):
            time.sleep(2)
            return status,headers,data
        with self.server(self.r1,mutate=delayed) as (url,requests):
            from moraine_fetch import fetch
            with patch('moraine_fetch.IO_TIMEOUT',0.5), self.assertRaises(TimeoutError):
                fetch(url,self.trust,self.cache,self.cert,True)
            self.assertEqual([path for path,_ in requests],['/repo/index.json']*2)
        self.assertFalse(self.cache.exists())
        self.assertEqual(json.loads(self.trust.read_text())['sequence'],0)
    def test_archive_failure_preserves_floor_cache_and_lock(self):
        with self.server(self.r1) as (url,_):self.fetch(url)
        self.cmd(CLI,'package','resolve','--project',self.app,'--cache',self.cache,'--trust',self.trust)
        self.cmd(CLI,'project','lock','--project',self.app)
        state=self.trust.read_bytes();index=(self.cache/'index.json').read_bytes();lock=(self.app/'moraine.lock').read_bytes()
        def wrong_archive(name,status,headers,data):
            return status,headers,(bytes([data[0]^1])+data[1:] if name.endswith('.morpkg') else data)
        def dual_length(name,status,headers,data):
            return status,headers+[('Content-Length',str(len(data)))],data
        def encoding(name,status,headers,data):
            return status,headers+[('Content-Encoding','gzip')],data
        def transfer(name,status,headers,data):
            return status,headers+[('Transfer-Encoding','chunked')],data
        def oversized(name,status,headers,data):
            return status,[('Content-Length','99999999')],data
        def truncated(name,status,headers,data):
            return status,headers,data[:-1]
        for failure in (wrong_archive,dual_length,encoding,transfer,oversized,truncated):
            with self.server(self.r2,mutate=failure) as (url,requests):self.fetch(url,code=1)
            self.assertEqual(self.trust.read_bytes(),state)
            self.assertEqual((self.cache/'index.json').read_bytes(),index)
            self.assertEqual((self.app/'moraine.lock').read_bytes(),lock)
        self.assertEqual(self.cmd(CLI,'project','run','--locked','--project',self.app),b'value=42\n')
    def test_retry_only_transient_disconnect_once(self):
        from http.client import RemoteDisconnected
        from moraine_fetch import Fetcher
        client=Fetcher('example.invalid',443,'/',None,None)
        with patch.object(client,'_once',side_effect=[RemoteDisconnected(),b'ok']) as request:
            self.assertEqual(client.get('index.json',100),b'ok')
            self.assertEqual(request.call_count,2)
        with patch.object(client,'_once',side_effect=ConnectionResetError) as request:
            with self.assertRaises(ConnectionResetError):client.get('index.json',100)
            self.assertEqual(request.call_count,2)
        with patch.object(client,'_once',side_effect=ssl.SSLCertVerificationError) as request:
            with self.assertRaises(ssl.SSLCertVerificationError):client.get('index.json',100)
            self.assertEqual(request.call_count,1)

    def test_keepalive_snapshot(self):
        peers=[]
        with self.server(self.r2,peers=peers) as (url,requests):
            self.fetch(url)
        self.assertEqual(len(peers),4)
        self.assertEqual(len(set(peers)),1)
        self.assertEqual(self.cache.joinpath('index.json').read_bytes(),(self.r2/'index.json').read_bytes())

    def test_retry_timeout_with_fresh_connection(self):
        from moraine_fetch import Fetcher,FetchDeadline
        from unittest.mock import MagicMock
        client=Fetcher('example.invalid',443,'/',None,None)
        first,second=MagicMock(),MagicMock()
        for conn in (first,second):
            response=conn.getresponse.return_value
            response.status=200
            response.headers.get_all.side_effect=lambda key:['3'] if key=='Content-Length' else None
        first.getresponse.return_value.read1.side_effect=[b'x',TimeoutError()]
        second.getresponse.return_value.read1.return_value=b'abc'
        remaining=client.remaining
        with patch.object(client,'_connect',side_effect=[first,second]):
            self.assertEqual(client.get('index.json',100),b'abc')
        first.close.assert_called_once()
        self.assertEqual(client.remaining,remaining-3)
        client.close()
        second.close.assert_called_once()
        for error,count in [(FetchDeadline,1),(TimeoutError,2),(ValueError,1)]:
            with patch.object(client,'_once',side_effect=error) as request:
                with self.assertRaises(error):client.get('index.json',100)
                self.assertEqual(request.call_count,count)

    def test_checked_failover_without_reresolution(self):
        import socket
        from moraine_fetch import Fetcher
        def answer(ip):
            return socket.AF_INET,socket.SOCK_STREAM,socket.IPPROTO_TCP,'',(ip,443)
        for host,last in [('bayon2025.github.io','8.8.4.4'),('example.invalid','8.8.8.8')]:
            with patch('socket.getaddrinfo',return_value=[answer('8.8.8.8')]*2+[answer('8.8.4.4')]) as dns:
                client=Fetcher.for_origin(host,443,'/',False,None,None)
                with patch.object(client,'_once',side_effect=[TimeoutError(),b'ok']):
                    self.assertEqual(client.get('index.json',99),b'ok')
                self.assertEqual(client.pinned[3],(last,443))
                dns.assert_called_once()
        with patch('socket.getaddrinfo',return_value=[answer('8.8.8.8'),answer('127.0.0.1')]):
            with self.assertRaises(ValueError):
                Fetcher.for_origin('bayon2025.github.io',443,'/',False,None,None)

    def test_dns_policy_without_any_external_lookup(self):
        import sys,socket
        sys.path.insert(0,str(ROOT))
        from moraine_fetch import pin_ipv4,origin
        def answer(ip):return (socket.AF_INET,socket.SOCK_STREAM,socket.IPPROTO_TCP,'',(ip,443))
        for ip in ['10.0.0.1','127.0.0.2','169.254.169.254','224.0.0.1','0.0.0.0']:
            with patch('moraine_fetch.socket.getaddrinfo',return_value=[answer(ip)]):
                with self.assertRaises(ValueError):pin_ipv4('example.invalid',443,False)
        with patch('moraine_fetch.socket.getaddrinfo',return_value=[answer('8.8.8.8'),answer('127.0.0.1')]):
            with self.assertRaises(ValueError):pin_ipv4('example.invalid',443,False)
        with patch('moraine_fetch.socket.getaddrinfo',return_value=[answer('8.8.8.8')]) as resolve:
            self.assertEqual(pin_ipv4('example.invalid',443,False)[3],('8.8.8.8',443));resolve.assert_called_once()
        from moraine_online import site_address
        fixed=site_address(dict(url='https://bayon2025.github.io/moraine-lang',loopback=False))
        self.assertIsNone(site_address(dict(url='https://other.github.io/moraine-lang',loopback=False)))
        with patch('moraine_fetch.socket.getaddrinfo',return_value=[answer('198.18.0.81')]):
            with self.assertRaises(ValueError):pin_ipv4('example.invalid',443,False)
            with self.assertRaises(ValueError):pin_ipv4('example.invalid',443,False,'127.0.0.1')
            self.assertEqual(pin_ipv4('bayon2025.github.io',443,False,fixed)[3],(fixed,443))
        for other in ('10.0.0.1','8.8.8.8','127.0.0.1'):
            with patch('moraine_fetch.socket.getaddrinfo',return_value=[answer('198.18.0.81'),answer(other)]):
                with self.assertRaises(ValueError):pin_ipv4('bayon2025.github.io',443,False,fixed)
        for url in ['https://user@host.test','https://host.test:0','https://host.test:/a','https://host.test//a',
                    'https://host.test/a%2fb','https://[::1]/','https://127.0.0.1/']:
            with self.assertRaises(ValueError):origin(url,False,None)
