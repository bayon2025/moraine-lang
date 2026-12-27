import json
import pathlib
import select
import socket
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLI = ROOT / "moraine"

# The slow client's remaining bytes are withheld until the fast response arrives.
# This is a real native process and real loopback TCP, not a mocked scheduler.
PROGRAM = r'''
import net "std:net";
import io "std:io";
import http "std:http";
fn pump(socket: i32, buf: borrow mut [u8], used: borrow mut [u32]) -> i32 {
    var budget: u32 = 0u32;
    while budget < 16u32 {
        let byte: u64 = net.try_read_byte(socket);
        if net.would_block(byte) { return 0; }
        if byte > 255u64 { return -400; }
        let status: i32 = http.header_byte(borrow mut buf, used[0u32], narrow_u8(narrow_u32(byte)));
        if status < 0 { return status; }
        used[0u32] = used[0u32] + 1u32;
        if status == 1 { return 1; }
        budget = budget + 1u32;
    }
    return 0;
}
fn send(socket: i32, buf: borrow [u8], size: u32, status: i32) -> i32 {
    let path: [u8; 7] = [47u8,104u8,101u8,97u8,108u8,116u8,104u8];
    let key: [u8; 2] = [111u8,107u8];
    if status < 0 {
        return http.respond_error(socket, -status, net.deadline(500));
    }
    if !http.route_is(borrow buf,size,slice(path,0u32,7u32)) {
        return http.respond_error(socket,404,net.deadline(500));
    }
    return http.respond_u32(socket,slice(key,0u32,2u32),1u32,net.deadline(500));
}
export fn moraine_main(argc: i32) -> i32 {
    let listener: i32 = net.listen(0);
    if listener < 0 { return 1; }
    if net.try_read_byte(listener) != 259u64 { return 2; }
    if io.print("port=") != 0 { return 3; }
    if io.write_i32(1,net.local_port(listener)) != 0 { return 3; }
    if io.println("") != 0 { return 3; }
    if io.flush(1) != 0 { return 3; }
    let before: u64 = net.deadline(3000);
    let first: i32 = net.accept(listener,before);
    let second: i32 = net.accept(listener,before);
    if first < 0 { return 4; }
    if second < 0 { return 4; }
    if !net.would_block(net.try_read_byte(first)) { return 5; }
    if !net.would_block(net.try_read_byte(second)) { return 5; }
    if io.println("accepted") != 0 { return 6; }
    if io.flush(1) != 0 { return 6; }
    using both = vec_i32();
    if !vec_push(both,first) { return 16; }
    if !vec_push(both,second) { return 16; }
    using a = alloc_u8(2048u32);
    using b = alloc_u8(2048u32);
    if !buffer_ok(a) { return 7; }
    if !buffer_ok(b) { return 7; }
    using n = vec_u32();
    using m = vec_u32();
    if !vec_push(n,0u32) { return 17; }
    if !vec_push(m,0u32) { return 17; }
    var status: i32 = 0;
    while status == 0 {
        let ready: i32 = net.wait_readable(borrow both,before);
        if ready < 0 { return 8; }
        if net.is_readable(ready,0u32) {
            if pump(first,borrow mut a,borrow mut n) != 0 { return 9; }
        }
        if net.is_readable(ready,1u32) {
            status = pump(second,borrow mut b,borrow mut m);
        }
    }
    if send(second,borrow b,m[0u32],status) != 0 { return 10; }
    if net.close(second) != 0 { return 11; }
    if net.try_read_byte(second) != 259u64 { return 12; }
    using one = vec_i32();
    if !vec_push(one,first) { return 18; }
    status = 0;
    while status == 0 {
        if net.wait_readable(borrow one,before) < 0 { return 13; }
        status = pump(first,borrow mut a,borrow mut n);
    }
    if send(first,borrow a,n[0u32],status) != 0 { return 14; }
    if net.close(first) != 0 { return 15; }
    return net.close(listener);
}
'''

JSON_PROGRAM = r'''
import net "std:net";
import io "std:io";
import http "std:http";
fn pump(socket:i32,header:borrow mut [u8],body:borrow mut [u8],state:borrow mut [u32])->i32 {
    var budget:u32=0u32;
    while budget<32u32 {
        let v:u64=net.try_read_byte(socket);
        if net.would_block(v) {return 0;}
        if v>255u64 {return -400;}
        let byte:u8=narrow_u8(narrow_u32(v));
        if state[2u32]==0u32 {
            let status:i32=http.json_header_byte(borrow mut header,state[0u32],byte);
            if status<0 {return status;}
            state[0u32]=state[0u32]+1u32;
            if status==1 {
                let count:i32=http.json_body_size(borrow header,state[0u32]);
                if count<0 {return count;}
                if count==0 {return 1;}
                state[2u32]=to_u32(to_f64(count));
            }
        } else {
            let status:i32=http.json_body_byte(borrow mut body,state[1u32],state[2u32],byte);
            if status<0 {return status;}
            state[1u32]=state[1u32]+1u32;
            if status==1 {return 1;}
        }
        budget=budget+1u32;
    }
    return 0;
}
fn send(socket:i32,body:borrow [u8],size:u32,status:i32)->i32 {
    if status<0 {return http.respond_json_error(socket,-status,net.deadline(1000));}
    if size>0u32 {
        var code:i32=200;
        // Exercise both supported codes with synthetic data.
        if size==4u32 {code=201;}
        using response=http.prepare_json_response(code,borrow body,size);
        match move response {
            ok(wire) {
                using watch=vec_i32();
                if !vec_push(watch,socket) {return -1;}
                let before:u64=net.deadline(1000);
                var offset:u32=0u32;
                while offset<len(wire) {
                    if !net.io_writable(net.wait_io(borrow watch,0u32,1u32,before),0u32) {return -1;}
                    var count:u32=len(wire)-offset;
                    if count>64u32 {count=64u32;}
                    let sent:i32=net.try_write_some(socket,borrow wire,offset,count);
                    if sent<0 {return sent;}
                    offset=offset+to_u32(to_f64(sent));
                }
                return 0;
            }
            err(reason) {return -2;}
        }
    }
    let key:[u8;2]=[111u8,107u8];
    return http.respond_u32(socket,slice(key,0u32,2u32),1u32,net.deadline(1000));
}
export fn moraine_main(argc:i32)->i32 {
    let listener:i32=net.listen(0);
    if listener<0 {return 1;}
    if io.print("port=")!=0 {return 2;}
    if io.write_i32(1,net.local_port(listener))!=0 {return 2;}
    if io.println("")!=0 {return 2;}
    if io.flush(1)!=0 {return 2;}
    let before:u64=net.deadline(5000);
    let first:i32=net.accept(listener,before);
    let second:i32=net.accept(listener,before);
    if first<0 {return 3;}
    if second<0 {return 3;}
    if io.println("accepted")!=0 {return 4;}
    if io.flush(1)!=0 {return 4;}
    using both=vec_i32();
    if !vec_push(both,first) {return 5;}
    if !vec_push(both,second) {return 5;}
    using ah=alloc_u8(2048u32);
    using bh=alloc_u8(2048u32);
    using ab=alloc_u8(8192u32);
    using bb=alloc_u8(8192u32);
    if !buffer_ok(ah) {return 6;}
    if !buffer_ok(bh) {return 6;}
    if !buffer_ok(ab) {return 6;}
    if !buffer_ok(bb) {return 6;}
    // Header count, body count, validated expected length.
    using a=vec_u32();
    using b=vec_u32();
    var i:u32=0u32;
    while i<3u32 {
        if !vec_push(a,0u32) {return 7;}
        if !vec_push(b,0u32) {return 7;}
        i=i+1u32;
    }
    // Defensive bounds on public API must fail without modifying buffers.
    ah[0u32]=65u8;
    if http.json_header_byte(borrow mut ah,2048u32,0u8)!=-431 {return 8;}
    if ah[0u32]!=65u8 {return 8;}
    if http.json_body_size(borrow ah,2049u32)!=-431 {return 8;}
    if http.json_body_size(borrow ah,0u32)!=-400 {return 8;}
    ab[0u32]=65u8;
    if http.json_body_byte(borrow mut ab,0u32,8193u32,0u8)!=-413 {return 8;}
    if http.json_body_byte(borrow mut ab,1u32,1u32,0u8)!=-400 {return 8;}
    if http.json_body_byte(borrow mut ab,0u32,0u32,0u8)!=-400 {return 8;}
    if ab[0u32]!=65u8 {return 8;}
    using bad=http.prepare_json_response(200,borrow ab,1u32);
    match move bad {ok(wire) {return 8;} err(reason) {if reason!=1u8 {return 8;}}}
    using bad_status=http.prepare_json_response(202,borrow ab,1u32);
    match move bad_status {ok(wire) {return 8;} err(reason) {if reason!=1u8 {return 8;}}}
    using bad_size=http.prepare_json_response(200,borrow ab,8193u32);
    match move bad_size {ok(wire) {return 8;} err(reason) {if reason!=1u8 {return 8;}}}

    var status:i32=0;
    while status==0 {
        let ready:i32=net.wait_readable(borrow both,before);
        if ready<0 {return 9;}
        if net.is_readable(ready,0u32) {
            if pump(first,borrow mut ah,borrow mut ab,borrow mut a)!=0 {return 10;}
        }
        if net.is_readable(ready,1u32) {
            status=pump(second,borrow mut bh,borrow mut bb,borrow mut b);
        }
    }
    if send(second,borrow bb,b[1u32],status)!=0 {return 11;}
    if net.close(second)!=0 {return 12;}
    using one=vec_i32();
    if !vec_push(one,first) {return 13;}
    status=0;
    while status==0 {
        if net.wait_readable(borrow one,before)<0 {return 14;}
        status=pump(first,borrow mut ah,borrow mut ab,borrow mut a);
    }
    if send(first,borrow ab,a[1u32],status)!=0 {return 15;}
    if net.close(first)!=0 {return 16;}
    return net.close(listener);
}
'''

class IncrementalHttpTests(unittest.TestCase):
    def test_fragmented_client_does_not_block_other_connection(self):
        def read_line(proc):
            self.assertTrue(select.select([proc.stdout], [], [], 4)[0])
            return proc.stdout.readline()
        def response(client, status):
            raw = bytearray()
            while True:
                try:
                    data = client.recv(4096)
                except ConnectionResetError:
                    if not raw: raise
                    break
                if not data:
                    break
                raw.extend(data)
                self.assertLessEqual(len(raw), 4096)
            head, body = raw.split(b"\r\n\r\n", 1)
            self.assertTrue(head.startswith(f"HTTP/1.1 {status} ".encode()), raw)
            if status == 200:
                self.assertEqual(json.loads(body), {"ok": 1})
            else:
                self.assertFalse(body)
        with tempfile.TemporaryDirectory() as td:
            work = pathlib.Path(td)
            source = work / "main.mor"
            source.write_text(PROGRAM)
            exe = work / "server"
            build = subprocess.run([CLI, "build", source, "-o", exe], capture_output=True, timeout=30)
            self.assertEqual(build.returncode, 0, build.stderr)
            # Same shared deadline across split headers; no byte from the slow
            # client is sent until the fast client's terminal response arrives.
            prefix = b"GET /health HTTP/1.1\r\nHost: a\r\nX: "
            exact = prefix + b"x"*(2048-len(prefix)-4) + b"\r\n\r\n"
            self.assertEqual(len(exact),2048)
            cases = [
                (b"GET /health HTTP/1.1\r\nHost: localhost\r\n\r\n", 200),
                (b"GET /health HTTP/1.1\r\nHost: a\r\nhOsT: b\r\n\r\n", 400),
                (b"POST /health HTTP/1.1\r\nHost: a\r\n\r\n", 405),
                (b"GET /health HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n", 400),
                (exact, 200),
                (prefix + b"x"*2048, 431),
                (b"GET /health HTTP/1.1\r\nHost:", 400),
            ]
            for payload, expected in cases:
                with self.subTest(status=expected):
                    server = subprocess.Popen([exe], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    try:
                        port = int(read_line(server).split(b"=")[1])
                        with socket.create_connection(("127.0.0.1",port),timeout=2) as slow, socket.create_connection(("127.0.0.1",port),timeout=2) as fast:
                            self.assertEqual(read_line(server), b"accepted\n")
                            slow.sendall(b"GET /hea")
                            fast.sendall(payload)
                            if payload.endswith(b"Host:"):
                                fast.shutdown(socket.SHUT_WR)
                            response(fast,expected)
                            slow.sendall(b"lth HTTP/1.1\r\nHost: localhost\r\n\r\n")
                            response(slow,200)
                        self.assertEqual(server.wait(timeout=3),0,server.stderr.read())
                    finally:
                        if server.poll() is None: server.kill()
                        server.communicate(timeout=2)
            manifest = work / "moraine.json"
            manifest.write_text(json.dumps({"version":1,"name":"inc-http","entry":"main.mor","capabilities":["heap","stdout","stderr"]}))
            denied = subprocess.run([CLI,"project","lock","--project",work],capture_output=True,timeout=15)
            self.assertNotEqual(denied.returncode,0)
            self.assertIn(b"net.loopback",denied.stderr)

    def test_fragmented_json_body_and_strict_framing(self):
        def read_line(proc):
            self.assertTrue(select.select([proc.stdout], [], [], 4)[0])
            return proc.stdout.readline()
        def response(client, status, expected):
            data=bytearray()
            while True:
                try: chunk=client.recv(16384)
                except ConnectionResetError:
                    if not data: raise
                    break
                if not chunk: break
                data.extend(chunk)
                self.assertLessEqual(len(data), 16384)
            head, body=data.split(b"\r\n\r\n",1)
            self.assertTrue(head.startswith(f"HTTP/1.1 {status} ".encode()), data[:180])
            self.assertEqual(body,expected)
            length=next(line for line in head.split(b"\r\n") if line.startswith(b"Content-Length: "))
            self.assertEqual(int(length.split(b": ")[1]),len(body))
            if status in (200,201) and expected != b'{"ok":1}\n':
                status_line=b"HTTP/1.1 201 Created" if status==201 else b"HTTP/1.1 200 OK"
                self.assertEqual(head,status_line+b"\r\nContent-Type: application/json\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nConnection: close\r\nContent-Length: "+str(len(expected)).encode())

        def post(body,length=None,extra=b"",host=b"localhost",ctype=b"application/json"):
            length=str(len(body)).encode() if length is None else length
            return b"POST /api/echo HTTP/1.1\r\nHost: "+host+b"\r\nContent-Type: "+ctype+b"\r\nContent-Length: "+length+b"\r\n"+extra+b"\r\n"+body
        slow_body='{"label":"你好😀","n":7}'.encode()
        # Split in the middle of the first Chinese UTF-8 scalar.
        split=slow_body.index("你".encode())+1
        slow_wire=post(slow_body)
        head_length=len(slow_wire)-len(slow_body)
        maximum=b'"'+b'x'*8190+b'"'
        cases=[
            (post(b'{"y":2}'),200,b'{"y":2}',False),
            (post(b"null"),201,b"null",False),
            (b"GET /health HTTP/1.1\r\nHost: localhost\r\n\r\n",200,b'{"ok":1}\n',False),
            (post(maximum),200,maximum,False),
            (post(b'{}',extra=b"content-length: 2\r\n"),400,b"",False),
            (post(b'{}',extra=b"Transfer-Encoding: chunked\r\n"),400,b"",False),
            (post(b'{}',host=b"other.invalid"),400,b"",False),
            (post(b'{}',extra=b"Origin: http://other.invalid\r\n"),400,b"",False),
            (post(b'{}',length=b"8193"),413,b"",False),
            (post(b'{}',ctype=b"text/plain"),415,b"",False),
            (post(b'{}',extra=b"Expect: 100-continue\r\n"),417,b"",False),
            (post(b""),400,b"",False),
            (post(b'"\xc0\x80"'),400,b"",False),
            (post(b'{} {}'),400,b"",False),
            (post(b'{}',length=b"4"),400,b"",True),
        ]
        with tempfile.TemporaryDirectory() as td:
            work=pathlib.Path(td)
            source=work/"main.mor"
            source.write_text(JSON_PROGRAM)
            exe=work/"server"
            build=subprocess.run([CLI,"build",source,"-o",exe],capture_output=True,timeout=30)
            self.assertEqual(build.returncode,0,build.stderr)
            for payload,code,want,eof in cases:
                with self.subTest(code=code,payload=payload[:100]):
                    server=subprocess.Popen([exe],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                    try:
                        port=int(read_line(server).split(b"=")[1])
                        with socket.create_connection(("127.0.0.1",port),timeout=4) as slow, socket.create_connection(("127.0.0.1",port),timeout=4) as fast:
                            self.assertEqual(read_line(server),b"accepted\n")
                            slow.sendall(slow_wire[:head_length+split])
                            fast.sendall(payload)
                            if eof: fast.shutdown(socket.SHUT_WR)
                            response(fast,code,want)
                            slow.sendall(slow_wire[head_length+split:])
                            response(slow,200,slow_body)
                        self.assertEqual(server.wait(timeout=5),0,server.stderr.read())
                    finally:
                        if server.poll() is None: server.kill()
                        server.communicate(timeout=2)
