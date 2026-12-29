"""Bounded Unicode multi-parameter queries on real native loopback HTTP."""
import json
from pathlib import Path
import re
import select
import socket
import subprocess
import tempfile
import unittest
from urllib.parse import urlencode

ROOT=Path(__file__).resolve().parents[1]
CLI=ROOT/'moraine'
PROGRAM=r'''
import net "std:net";
import http "std:http";
import io "std:io";
fn reply(socket:i32,header:borrow [u8],status:i32)->i32 {
    let before:u64=net.deadline(1000);
    if status<0 {return http.respond_rest_error(socket,-status,before);}
    let size:u32=http.received_size(borrow header);
    let method:i32=http.rest_query_method(borrow header,size);
    if method!=1 && method!=2 {return http.respond_rest_error(socket,405,before);}
    let path:[u8;7]=[47u8,115u8,101u8,97u8,114u8,99u8,104u8];
    let term:[u8;4]=[116u8,101u8,114u8,109u8];
    let page:[u8;4]=[112u8,97u8,103u8,101u8];
    let missing:[u8;1]=[122u8];
    if !http.rest_route_is(borrow header,size,slice(path,0u32,7u32)) {
        return http.respond_rest_error(socket,404,before);
    }
    match http.rest_query_number(borrow header,size,slice(page,0u32,4u32)) {
        ok(n) {if n!=2u32 {return http.respond_rest_error(socket,404,before);}}
        err(e) {return http.respond_rest_error(socket,400,before);}
    }
    using value=alloc_u8(256u32);
    if !buffer_ok(value) {return http.respond_rest_error(socket,503,before);}
    value[0u32]=99u8;
    match http.rest_query_value(borrow header,size,slice(missing,0u32,1u32),borrow mut value) {
        ok(n) {return http.respond_rest_error(socket,500,before);}
        err(e) {if e!=1u8 || value[0u32]!=99u8 {return http.respond_rest_error(socket,500,before);}}
    }
    match http.rest_query_value(borrow header,size,slice(term,0u32,4u32),borrow mut value) {
        ok(n) {
           if n>1u32 {
               using tiny=alloc_u8(1u32); if !buffer_ok(tiny) {return http.respond_rest_error(socket,503,before);} tiny[0u32]=91u8;
               match http.rest_query_value(borrow header,size,slice(term,0u32,4u32),borrow mut tiny) {
                   ok(got) {return http.respond_rest_error(socket,500,before);}
                   err(e) {if e!=3u8 || tiny[0u32]!=91u8 {return http.respond_rest_error(socket,500,before);}}
               }
           }
           return http.respond_utf8(socket,slice(term,0u32,4u32),borrow value,n,before);
        }
        err(e) {return http.respond_rest_error(socket,400,before);}
    }
}
fn incremental(socket:i32,header:borrow mut [u8],body:borrow mut [u8],deadline:u64)->i32 {
    var used:u32=0u32;
    while used<2048u32 {
        let c:u64=net.read_byte(socket,deadline);
        if net.read_timed_out(c) {return -408;}
        if c>255u64 {return -400;}
        let status:i32=http.rest_query_header_byte(borrow mut header,used,narrow_u8(narrow_u32(c)));
        if status<0 {return status;}
        used=used+1u32;
        if status==1 {
            let count:i32=http.rest_query_body_size(borrow header,used);
            if count<=0 {return count;}
            let n:u32=to_u32(to_f64(count));
            var i:u32=0u32;
            while i<n {
                let value:u64=net.read_byte(socket,deadline);
                if value>255u64 {return -400;}
                let accepted:i32=http.json_body_byte(borrow mut body,i,n,narrow_u8(narrow_u32(value)));
                if accepted<0 {return accepted;}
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
    let stream:i32=net.accept(listener,net.deadline(5000));
    if stream<0 {return 3;}
    using header=alloc_u8(2048u32);
    using body=alloc_u8(8192u32);
    if !buffer_ok(header) || !buffer_ok(body) {return 4;}
    let deadline:u64=net.deadline(2500);
    var result:i32=0;
    if argc==2 {result=incremental(stream,borrow mut header,borrow mut body,deadline);}
    else {
        if argc==3 {result=http.request_rest(stream,borrow mut header,borrow mut body,deadline);}
        else {result=http.request_rest_query(stream,borrow mut header,borrow mut body,deadline);}
    }
    let sent:i32=reply(stream,borrow header,result);
    if net.close(stream)!=0 || net.close(listener)!=0 || sent!=0 {return 5;}
    return 0;
}
'''
class HttpQueryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        td=tempfile.TemporaryDirectory();cls.addClassCleanup(td.cleanup)
        root=Path(td.name);src=root/'main.mor';src.write_text(PROGRAM);cls.exe=root/'server'
        r=subprocess.run([CLI,'build',src,'-o',cls.exe],capture_output=True,timeout=60)
        if r.returncode:raise RuntimeError(r.stderr.decode())
    def exchange(self,target,status,body=None,mode=0,post=None,extra=b''):
        args=[self.exe]+['mode']*mode
        with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as p:
            try:
                self.assertTrue(select.select([p.stdout],[],[],5)[0])
                port=int(p.stdout.readline().split(b'=')[1])
                method=b'GET' if post is None else b'POST'
                raw=method+b' '+target+b' HTTP/1.1\r\nHost: localhost\r\n'+extra
                if post is not None:
                    raw+=b'Content-Type: application/json\r\nContent-Length: '+str(len(post)).encode()+b'\r\n'
                raw+=b'\r\n'+(post or b'')
                with socket.create_connection(('127.0.0.1',port),timeout=6) as s:
                    s.sendall(raw);s.shutdown(socket.SHUT_WR)
                    data=bytearray()
                    while True:
                        try:more=s.recv(8192)
                        except ConnectionResetError:break
                        if not more:break
                        data.extend(more)
                    head,result=bytes(data).split(b'\r\n\r\n',1)
                self.assertEqual(int(head.split(b' ')[1]),status,(target,head))
                self.assertEqual(int(re.search(rb'Content-Length: (\d+)',head)[1]),len(result))
                if body is None:self.assertEqual(result,b'')
                else:self.assertEqual(json.loads(result),{'term':body})
                self.assertEqual(p.wait(timeout=5),0,p.stderr.read())
            finally:
                if p.poll() is None:p.kill()
                p.communicate()
    def test_direct_accessors_transactional_errors(self):
        # Call the public API with a forged/unvalidated header so the
        # standalone validation contract is tested instead of relying on route.
        source_path=Path(self.exe).parent/'direct.mor'
        source_path.write_text(r'''import http "std:http";
fn rejects(text:borrow [u8],size:u32,expected:u8)->bool {
    let key:[u8;1]=[97u8];
    using out=alloc_u8(1u32); if !buffer_ok(out) {return false;}
    out[0u32]=33u8;
    match http.rest_query_value(borrow text,size,slice(key,0u32,1u32),borrow mut out) {
        ok(n) {return false;}
        err(e) {return e==expected && out[0u32]==33u8;}
    }
}
export fn moraine_main(argc:i32)->i32 {
    using h=string_utf8();if !str_append(h,"GET /?a=2&b=%GG HTTP/1.1\r\nHost: localhost\r\n\r\n") {return 1;}
    if !rejects(borrow h,len(h),2u8) {return 2;}
    str_clear(h);if !str_append(h,"GET /?a=22 HTTP/1.1\r\nHost: localhost\r\n\r\n") {return 3;}
    if !rejects(borrow h,len(h),3u8) {return 4;}
    if !rejects(borrow h,len(h)-1u32,2u8) {return 5;}
    str_clear(h);if !str_append(h,"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n") {return 6;}
    if !rejects(borrow h,len(h),1u8) {return 7;}
    let key:[u8;1]=[97u8];
    using out=alloc_u8(1u32);if !buffer_ok(out) {return 8;}
    out[0u32]=19u8;
    str_clear(h);if !str_append(h,"GET /?a=7&b=x HTTP/1.1\r\nHost: localhost\r\n\r\n") {return 9;}
    match http.rest_query_value(borrow h,len(h),slice(key,0u32,1u32),borrow mut out) {
        ok(n) {if n!=1u32 || out[0u32]!=55u8 {return 10;}}
        err(e) {return 11;}
    }
    return 0;
}''')
        exe=source_path.with_suffix('')
        r=subprocess.run([CLI,'build',source_path,'-o',exe],capture_output=True,timeout=60)
        self.assertEqual(r.returncode,0,r.stderr.decode())
        self.assertEqual(subprocess.run([exe],timeout=10).returncode,0)

    def test_unicode_and_multiple_fields_both_modes(self):
        term='中文😀 + & = # %'
        target=('/search?'+urlencode({'term':term,'page':2,'other':'ok'})).encode()
        for mode in (0,1):
            self.exchange(target,200,term,mode)
            self.exchange(b'/search?page=2&term=',200,'',mode)
            self.exchange(b'/search?term=%252f&page=%32',200,'%2f',mode)
            self.exchange(b'/search?term=a%26b%3Dc&page=2',200,'a&b=c',mode)
            self.exchange(b'/search?term='+b'x'*256+b'&page=2',200,'x'*256,mode)
            self.exchange(target,200,term,mode,post=b'{"x":1}')
    def test_malformed_and_bounds_fail_closed(self):
        bad=[
            (b'/search?term=%E4&page=2',400),(b'/search?term=%GG&page=2',400),
            (b'/search?term=%00&page=2',400),(b'/search?term=%C0%80&page=2',400),
            (b'/search?term=%0a&page=2',400),(b'/search?term=%E2%80%AE&page=2',400),
            (b'/search?term=x&page=2&page=3',400),(b'/search?term=x&page=2&z=1&z=2',400),
            (b'/search?%74erm=x&page=2',400),(b'/search?term=x&page=2&',400),
            (b'/search?term=x&&page=2',400),(b'/search?term=x&page',400),
            (b'/search?',400),(b'/search?term=x&page=4294967296',400),
            (b'/search?term='+b'x'*257+b'&page=2',413),
            (b'/search?term=x&page=2&'+b'&'.join(f'k{i}=v'.encode() for i in range(15)),413),
            (b'/se%61rch?term=x&page=2',400),(b'/search?term=x#y&page=2',400),
            (b'/search?term=x&page=2&weird%20key=y',400),
        ]
        for mode in (0,1):
            for target,status in bad:
                with self.subTest(target=target,mode=mode):
                    self.exchange(target,status,mode=mode)
            self.exchange(b'/search?term=x&page=2',400,mode=mode,extra=b'Origin: http://untrusted.invalid\r\n')
            self.exchange(b'/search?term=x&page=2',400,mode=mode,post=b'{')
        # Old opt-in REST parser still rejects any percent-escaped target.
        self.exchange(b'/search?term=%61&page=2',400,mode=2)

    def test_bearer_value_boundaries_and_no_partial_write(self):
        source_path=self.exe.parent/'bearer.mor'
        source_path.write_text(r'''import http "std:http";
export fn moraine_main(argc:i32)->i32 {
    using header=string_utf8();
    using valid=string_utf8();
    using out=alloc_u8(128u32);
    using tiny=alloc_u8(31u32);
    if !buffer_ok(out) || !buffer_ok(tiny) {return 1;}
    if !str_append(valid,"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa") {return 2;}
    if !str_append(header,"GET / HTTP/1.1\r\nHost: localhost\r\nAuthorization: bEaReR aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\r\n\r\n") {return 3;}
    if !http.bearer_matches(borrow header,len(header),borrow valid) {return 4;}
    match http.bearer_value(borrow header,len(header),borrow mut out) {
        ok(n) {if n!=32u32 || out[31u32]!=97u8 {return 5;}}
        err(reason) {return 6;}
    }
    tiny[0u32]=99u8;
    match http.bearer_value(borrow header,len(header),borrow mut tiny) {
        ok(n) {return 7;}
        err(reason) {if reason!=2u8 || tiny[0u32]!=99u8 {return 8;}}
    }
    out[0u32]=99u8;
    str_clear(header);
    if !str_append(header,"GET / HTTP/1.1\r\nHost: localhost\r\nAuthorization: Bearer aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\r\nAuthorization: Bearer aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\r\n\r\n") {return 9;}
    if http.bearer_matches(borrow header,len(header),borrow valid) {return 10;}
    match http.bearer_value(borrow header,len(header),borrow mut out) {
        ok(n) {return 11;}
        err(reason) {if reason!=1u8 || out[0u32]!=99u8 {return 12;}}
    }
    str_clear(header);
    if !str_append(header,"GET / HTTP/1.1\r\nHost: localhost\r\nAuthorization: Bearer aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\r\n\r\n") {return 13;}
    match http.bearer_value(borrow header,len(header),borrow mut out) {
        ok(n) {return 14;}
        err(reason) {if out[0u32]!=99u8 {return 15;}}
    }
    return 0;
}''')
        exe=source_path.with_suffix('')
        r=subprocess.run([CLI,'build',source_path,'-o',exe],capture_output=True,timeout=60)
        self.assertEqual(r.returncode,0,r.stderr.decode())
        self.assertEqual(subprocess.run([exe],timeout=10).returncode,0)

if __name__=='__main__':unittest.main()
