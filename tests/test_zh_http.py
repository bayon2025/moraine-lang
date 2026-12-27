"""Real locked Chinese loopback HTTP, bounded lifetime and exact JSON byte encoding."""
from html.parser import HTMLParser
import hashlib
import json
import os
import pathlib
import re
import selectors
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1];CLI=ROOT/"moraine"
class ZhHttpTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=pathlib.Path(td.name).resolve()
        fixture=ROOT/"examples/zh-http-demo"
        self.app=self.root/"app";self.package=self.root/"petapi"
        shutil.copytree(fixture/"app",self.app);shutil.copytree(fixture/"petapi",self.package)
        self.source=self.app/"main.zh";self.source.write_text(self.source.read_text().replace("serve_page(0, 8","serve(0, 6"));self.entry=self.app/"main.mor";self.archive=self.root/"petapi.morpkg"
        self.cmd(CLI,"package","pack","--project",self.package,"-o",self.archive)
        self.entry.write_bytes(self.cmd(CLI,"zh","lower","--project",self.app,self.source)[0])
        self.cmd(CLI,"package","install","--project",self.app,"--alias","petapi",self.archive)
        self.cmd(CLI,"project","lock","--project",self.app)
    def cmd(self,*args,code=0):
        r=subprocess.run(list(map(str,args)),cwd=self.root,capture_output=True,timeout=30)
        self.assertEqual(r.returncode,code,r.stderr);self.assertNotIn(b"Traceback",r.stderr);return r.stdout,r.stderr
    def command(self,serve=True):
        return [str(CLI),"zh","run","--project",str(self.app),"--locked",str(self.source)]+(["--serve"] if serve else [])
    def snapshot(self):
        return {str(p.relative_to(self.app)):hashlib.sha256(p.read_bytes()).hexdigest() for p in self.app.rglob("*") if p.is_file()}
    def relock(self,text):
        self.source.write_text(text)
        self.entry.write_bytes(self.cmd(CLI,"zh","lower","--project",self.app,self.source)[0])
        self.cmd(CLI,"project","lock","--project",self.app)
    def start(self,argv=None):
        proc=subprocess.Popen(argv or self.command(),cwd=self.root,stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0)
        def clean():
            if proc.poll() is None:proc.kill()
            proc.communicate(timeout=10)
        self.addCleanup(clean)
        selector=selectors.DefaultSelector();selector.register(proc.stdout,selectors.EVENT_READ)
        output=bytearray();deadline=time.monotonic()+30
        try:
            while True:
                left=deadline-time.monotonic()
                if left<=0 or not selector.select(left):self.fail("port announcement timed out")
                chunk=os.read(proc.stdout.fileno(),4096)
                if not chunk:self.fail("service exited before port announcement: "+proc.stderr.read().decode(errors="replace"))
                output.extend(chunk)
                match=re.search(rb'port=(\d+)\n',output)
                if match:return proc,int(match[1]),bytes(output)
        finally:selector.close()
    def request(self,port,raw,slow=False):
        with socket.create_connection(("127.0.0.1",port),timeout=3) as c:
            c.settimeout(4);c.sendall(raw)
            data=bytearray()
            while True:
                try:block=c.recv(4096)
                except ConnectionResetError:
                    if not data:raise
                    break
                if not block:break
                data+=block
        head,body=bytes(data).split(b"\r\n\r\n",1)
        status=int(head.split(b" ")[1]);length=int(re.search(rb'(?i)content-length: (\d+)',head)[1])
        self.assertEqual(len(body),length)
        self.assertIn(b"Connection: close",head)
        return status,body,head
    def get(self,port,path):
        return self.request(port,b"GET "+path+b" HTTP/1.1\r\nHost: localhost\r\n\r\n")
    def finish(self,proc,port,code=0):
        out,err=proc.communicate(timeout=10)
        self.assertEqual(proc.returncode,code,err)
        with self.assertRaises(OSError):socket.create_connection(("127.0.0.1",port),timeout=1)
    def test_real_service_chinese_business_and_utf8(self):
        before=self.snapshot()
        no=self.cmd(*self.command(serve=False),code=1)
        self.assertIn(b"--serve",no[1])
        proc,port,started=self.start();self.assertIn("合成桌宠服务".encode(),started)
        for path,want in ((b"/health",{"ok":1}),(b"/api/pet",{"score":25}),(b"/api/label",{"label":"你好😀é👩‍💻"})):
            status,body,head=self.get(port,path)
            self.assertEqual(status,200);self.assertEqual(json.loads(body),want)
            self.assertIn(b"Content-Type: application/json",head)
            if path==b"/api/label":self.assertIn("你好😀é👩‍💻".encode(),body)
        self.assertEqual(self.get(port,b"/api/pet?bad=1")[0],400)
        self.assertEqual(self.get(port,b"/missing")[0],404)
        self.assertEqual(self.request(port,b"POST /api/pet HTTP/1.1\r\nHost: localhost\r\n\r\n")[0],405)
        self.finish(proc,port)
        self.assertEqual(self.snapshot(),before);self.assertFalse((self.app/".moraine").exists())
    def test_edited_chinese_score_label_and_bad_framing(self):
        text=self.source.read_text().replace("10u32","60u32").replace("你好😀é👩‍💻",'A\\u0000\\\\\\"\\n中😀').replace("serve(0, 6","serve(0, 6")
        self.relock(text)
        proc,port,_=self.start()
        self.assertEqual(json.loads(self.get(port,b"/api/pet")[1]),{"score":100})
        status,body,_=self.get(port,b"/api/label")
        self.assertEqual(status,200);self.assertEqual(json.loads(body),{"label":'A\x00\\"\n中😀'})
        self.assertEqual(self.request(port,b"GET /api/pet HTTP/1.1\r\nHost: localhost\r\nContent-Length: 1\r\n\r\n")[0],400)
        prefix=b"GET /api/pet HTTP/1.1\r\nHost: localhost\r\nX-Large: "
        self.assertEqual(self.request(port,prefix+b"a"*(2048-len(prefix)))[0],431)
        # A client flooding unread trailing bytes may observe a TCP reset rather
        # than the rejected response. Never acknowledge it as a successful request.
        try:
            self.assertEqual(self.request(port,prefix+b"a"*2100+b"\r\n\r\n")[0],431)
        except ConnectionResetError:pass
        self.assertEqual(self.request(port,b"GET /api/pet HTTP/1.1\r\nHost: localhost\r\n",slow=True)[0],408)
        self.finish(proc,port)
    def test_occupied_port_and_invalid_capability(self):
        original=self.source.read_text()
        with socket.socket() as blocker:
            blocker.bind(("127.0.0.1",0));blocker.listen(1)
            port=blocker.getsockname()[1]
            self.relock(original.replace("serve(0, 6",f"serve({port}, 6"))
            out,err=self.cmd(*self.command(),code=3)
            self.assertNotIn(b"port=",out)
        # A valid zero-contact session with bad configured count must refuse before binding.
        self.relock(original.replace("serve(0, 6","serve(0, 9"))
        out,_=self.cmd(*self.command(),code=2);self.assertNotIn(b"port=",out)
        self.relock(original.replace("你好😀é👩‍💻","a"*257))
        out,_=self.cmd(*self.command(),code=2);self.assertNotIn(b"port=",out)
        self.relock(original)
        manifest=self.app/"moraine.json";config=json.loads(manifest.read_text());config["capabilities"].remove("net.loopback")
        manifest.write_text(json.dumps(config))
        self.assertIn(b"missing capabilities",self.cmd(CLI,"project","lock","--project",self.app,code=1)[1])
        self.cmd(*self.command(),code=1)
    def test_native_utf8_preflight_before_any_bytes(self):
        source=self.root/"probe.mor"
        source.write_text('''import io "std:io";
import net "std:net";
import http "std:http";
export fn moraine_main(argc:i32)->i32 {
    using data=alloc_u8(2u32);
    if !buffer_ok(data) {return 1;}
    data[0u32]=192u8; data[1u32]=128u8;
    let key:[u8;1]=[120u8];
    let listener:i32=net.listen(0);
    if listener<0 {return 2;}
    if io.print("port=")!=0 {return 3;}
    if io.write_i32(1,net.local_port(listener))!=0 {return 3;}
    if io.println("")!=0 {return 3;}
    if io.flush(1)!=0 {return 3;}
    let stream:i32=net.accept(listener,net.deadline(3000));
    if stream<0 {let done:i32=net.close(listener);return 4;}
    let before:u64=net.deadline(1000);
    if http.respond_html(stream,borrow data,2u32,before)!=-2 {return 9;}
    if http.respond_html(stream,borrow data,3u32,before)!=-2 {return 10;}
    if http.respond_utf8(stream,slice(key,0u32,1u32),borrow data,2u32,before)!=-2 {return 5;}
    if http.respond_utf8(stream,slice(key,0u32,1u32),borrow data,3u32,before)!=-2 {return 6;}
    if http.respond_utf8(stream,slice(key,0u32,1u32),borrow data,0u32,before)!=0 {return 7;}
    if net.close(stream)!=0 {return 8;}
    return net.close(listener);
}
''')
        exe=self.root/"probe";self.cmd(CLI,"build",source,"-o",exe)
        proc,port,_=self.start([str(exe)])
        status,body,_=self.request(port,b"")
        self.assertEqual(status,200)
        self.assertEqual(body,b'{"x":""}\n')
        self.finish(proc,port)

    def test_native_page_and_api_use_same_chinese_data(self):
        self.relock(self.source.read_text().replace("serve(0, 6","serve_page(0, 4"))
        before=self.snapshot()
        proc,port,_=self.start()
        status,body,headers=self.get(port,b"/")
        self.assertEqual(status,200)
        self.assertIn(b"Content-Type: text/html; charset=utf-8",headers)
        self.assertIn(b"default-src 'none'; style-src 'unsafe-inline'",headers)
        self.assertIn(b"frame-ancestors 'none'",headers)
        self.assertIn(b"Cache-Control: no-store",headers)
        self.assertIn(b"X-Content-Type-Options: nosniff",headers)
        self.assertIn(b'<h1 id="label">'+ "你好😀é👩‍💻".encode()+b"</h1>",body)
        self.assertIn(b'id="score">25</strong>',body)
        self.assertNotIn(b"<script",body)
        self.assertEqual(json.loads(self.get(port,b"/api/pet")[1]),{"score":25})
        self.assertEqual(json.loads(self.get(port,b"/api/label")[1]),{"label":"你好😀é👩‍💻"})
        self.assertEqual(self.get(port,b"/?a=1")[0],400)
        self.finish(proc,port)
        self.assertEqual(self.snapshot(),before)

    def test_page_escapes_markup_and_chinese_edit_changes_value(self):
        label='你好 <script>alert(1)</script><img src=x onerror=alert(1)> & " \' 😀é👩‍💻\r\x00'
        text=self.source.read_text().replace("10u32","60u32").replace('"你好😀é👩‍💻"',json.dumps(label,ensure_ascii=False)).replace("serve(0, 6","serve_page(0, 3")
        self.relock(text)
        proc,port,_=self.start()
        status,body,_=self.get(port,b"/")
        self.assertEqual(status,200)
        class Parsed(HTMLParser):
            def __init__(self): super().__init__(convert_charrefs=True);self.value=None;self.label="";self.score="";self.tags=[]
            def handle_starttag(self,tag,attrs): self.tags.append(tag);self.value=dict(attrs).get("id")
            def handle_endtag(self,tag): self.value=None
            def handle_data(self,data):
                if self.value=="label":self.label+=data
                if self.value=="score":self.score+=data
        parsed=Parsed();parsed.feed(body.decode("utf-8"))
        self.assertEqual(parsed.label,label.replace("\x00","\ufffd"))
        self.assertEqual(parsed.score,"100")
        self.assertNotIn("script",parsed.tags);self.assertNotIn("img",parsed.tags)
        self.assertEqual(json.loads(self.get(port,b"/api/pet")[1]),{"score":100})
        self.assertEqual(json.loads(self.get(port,b"/api/label")[1]),{"label":label})
        self.finish(proc,port)

    def test_explicit_stop_closes_listener(self):
        proc,port,_=self.start()
        proc.terminate()
        self.finish(proc,port,code=143)

    def test_idle_exit_and_borrow_rejection(self):
        original=self.source.read_text();self.relock(original.replace("serve(0, 6","serve(0, 1"))
        proc,port,_=self.start();self.finish(proc,port,code=4)
        self.source.write_text(original.replace("借用 标签","借用 能量"))
        self.assertIn("拥有文本".encode(),self.cmd(CLI,"zh","diagnose","--project",self.app,"--locked",self.source,code=1)[1])
