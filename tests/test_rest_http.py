"""Real loopback REST dispatch; both blocking and incrementally parsed headers."""
import pathlib, re, select, socket, subprocess, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLI = ROOT / "moraine"
PROGRAM = r'''
import net "std:net";
import io "std:io";
import http "std:http";
fn reply(socket:i32,header:borrow [u8],body:borrow [u8],count:i32)->i32 {
    let before:u64=net.deadline(1000);
    if count<0 {return http.respond_rest_error(socket,-count,before);}
    let size:u32=http.received_size(borrow header);
    let method:i32=http.rest_method(borrow header,size);
    let route:[u8;5]=[47u8,105u8,116u8,101u8,109u8];
    let key:[u8;2]=[105u8,100u8];
    var found:u32=0u32;
    if http.rest_route_is(borrow header,size,slice(route,0u32,5u32)) {
      if !http.rest_has_query(borrow header,size) {return http.respond_rest_error(socket,400,before);}
      match http.rest_query_u32(borrow header,size,slice(key,0u32,2u32)) {
        ok(id) {found=id;}
        err(e) {return http.respond_rest_error(socket,400,before);}
      }
    } else {
      let prefix:[u8;6]=[47u8,105u8,116u8,101u8,109u8,47u8];
      match http.rest_path_u32(borrow header,size,slice(prefix,0u32,6u32)) {
        ok(id) {found=id;}
        err(e) {if e==1u8 {return http.respond_rest_error(socket,404,before);} return http.respond_rest_error(socket,400,before);}
      }
    }
    if found!=42u32 {return http.respond_rest_error(socket,404,before);}
    if method==1 || method==5 {
        return http.respond_u32(socket,slice(key,0u32,2u32),to_u32(to_f64(method)),before);
    }
    if method==2 {return http.respond_json_status(socket,201,borrow body,to_u32(to_f64(count)),before);}
    return http.respond_json_status(socket,200,borrow body,to_u32(to_f64(count)),before);
}
fn incremental(socket:i32,header:borrow mut [u8],body:borrow mut [u8],before:u64)->i32 {
    var used:u32=0u32;
    while used<2048u32 {
        let byte:u64=net.read_byte(socket,before);
        if net.read_timed_out(byte) {return -408;}
        if byte>255u64 {return -400;}
        let status:i32=http.rest_header_byte(borrow mut header,used,narrow_u8(narrow_u32(byte)));
        if status<0 {return status;}
        used=used+1u32;
        if status==1 {
            let count:i32=http.rest_body_size(borrow header,used);
            if count<=0 {return count;}
            let n:u32=to_u32(to_f64(count));
            var i:u32=0u32;
            while i<n {
                let value:u64=net.read_byte(socket,before);
                if net.read_timed_out(value) {return -408;}
                if value>255u64 {return -400;}
                let body_status:i32=http.json_body_byte(borrow mut body,i,n,narrow_u8(narrow_u32(value)));
                if body_status<0 {return body_status;}
                i=i+1u32;
            }
            return count;
        }
    }
    return -431;
}
export fn moraine_main(argc:i32)->i32 {
    let listener:i32=net.listen(0);
    if listener<0 {return 1;}
    if io.print("port=")!=0 {return 2;}
    if io.write_i32(1,net.local_port(listener))!=0 {return 2;}
    if io.println("")!=0 {return 2;}
    if io.flush(1)!=0 {return 2;}
    let client:i32=net.accept(listener,net.deadline(5000));
    if client<0 {return 3;}
    using header=alloc_u8(2048u32);
    using body=alloc_u8(8192u32);
    if !buffer_ok(header) || !buffer_ok(body) {return 4;}
    let before:u64=net.deadline(1500);
    var count:i32=0;
    if argc==2 {count=incremental(client,borrow mut header,borrow mut body,before);}
    else {count=http.request_rest(client,borrow mut header,borrow mut body,before);}
    let status:i32=reply(client,borrow header,borrow body,count);
    if net.close(client)!=0 || net.close(listener)!=0 {return 5;}
    if status!=0 {return 6;}
    return 0;
}
'''
class RestHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        root=pathlib.Path(cls.temp.name)
        src=root/'main.mor';src.write_text(PROGRAM)
        cls.exe=root/'server'
        result=subprocess.run([CLI,'build',src,'-o',cls.exe],capture_output=True,timeout=60)
        if result.returncode!=0:raise RuntimeError(result.stderr.decode())
    def exchange(self,raw,expected,body=b'',incremental=False):
        args=[self.exe]+(['incremental'] if incremental else [])
        with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
            try:
                self.assertTrue(select.select([proc.stdout],[],[],5)[0])
                port=int(proc.stdout.readline().split(b'=')[1])
                with socket.create_connection(('127.0.0.1',port),timeout=5) as client:
                    client.sendall(raw)
                    client.shutdown(socket.SHUT_WR)
                    data=bytearray()
                    while True:
                        try:part=client.recv(16384)
                        except ConnectionResetError:break
                        if not part:break
                        data.extend(part)
                    head,received=bytes(data).split(b'\r\n\r\n',1)
                    self.assertEqual(int(head.split(b' ')[1]),expected,(raw,head))
                    self.assertEqual(int(re.search(rb'Content-Length: (\d+)',head)[1]),len(received))
                    self.assertEqual(received,body)
                    if expected==405:self.assertIn(b'Allow: GET, POST, PUT, PATCH, DELETE',head)
                self.assertEqual(proc.wait(timeout=5),0,proc.stderr.read())
            finally:
                if proc.poll() is None:proc.kill()
                proc.communicate()
    def req(self,method,body=None,extra=b'',path=b'/item?id=42'):
        headers=method+b' '+path+b' HTTP/1.1\r\nHost: localhost\r\n'
        if body is not None:headers+=b'Content-Type: application/json\r\nContent-Length: '+str(len(body)).encode()+b'\r\n'
        return headers+extra+b'\r\n'+(body or b'')
    def test_methods_and_routes(self):
        payload='{"label":"中文😀"}'.encode()
        for incremental in (False,True):
            for method,status,body in [(b'GET',200,b'{"id":1}\n'),(b'POST',201,payload),
                       (b'PUT',200,payload),(b'PATCH',200,payload),(b'DELETE',200,b'{"id":5}\n')]:
                with self.subTest(method=method,incremental=incremental):
                    self.exchange(self.req(method,payload if method in (b'POST',b'PUT',b'PATCH') else None),
                        status,body,incremental)
            self.exchange(self.req(b'PUT',payload,path=b'/item/42'),200,payload,incremental)
            self.exchange(self.req(b'DELETE',path=b'/item/42'),200,b'{"id":5}\n',incremental)
            for bad in (b'/item/42?x=1',b'/item/42/3',b'/item/4294967296',b'/item/-42',b'/item/'):
                self.exchange(self.req(b'DELETE',path=bad),400,incremental=incremental)
            self.exchange(self.req(b'DELETE',extra=b'Content-Length: 0\r\n'),200,b'{"id":5}\n',incremental)
            self.exchange(self.req(b'PUT',b'{}',path=b'/item?id=4294967296'),400,incremental=incremental)
            self.exchange(self.req(b'PATCH',b'{}',path=b'/items?id=42'),404,incremental=incremental)
    def test_rejected_framing(self):
        cases=[(self.req(b'OPTIONS'),405),(self.req(b'put'),405),
               (self.req(b'PUT'),400),(self.req(b'PATCH',b''),400),
               (self.req(b'DELETE',b'{}'),400),
               (self.req(b'DELETE',extra=b'Content-Length: 00\r\n'),400),
               (self.req(b'GET',extra=b'Content-Length: 0\r\n'),400),
               (self.req(b'PUT',b'{}',extra=b'content-length: 2\r\n'),400),
               (self.req(b'PATCH',b'{}',extra=b'Transfer-Encoding: chunked\r\n'),400),
               (self.req(b'PUT',b'{}',extra=b'Origin: http://elsewhere.invalid\r\n'),400),
               (self.req(b'PATCH',b'{}').replace(b'localhost',b'other.invalid'),400),
               (self.req(b'PUT',b'{}').replace(b'application/json',b'text/plain'),415),
               (self.req(b'PATCH',b'{}').replace(b'Length: 2',b'Length: 8193'),413),
               (self.req(b'PATCH',b'{'),400),(self.req(b'PUT',b'"\xc0\x80"'),400)]
        for incremental in (False,True):
            for raw,status in cases:
                with self.subTest(raw=raw,incremental=incremental):
                    self.exchange(raw,status,incremental=incremental)
if __name__=='__main__':unittest.main()
