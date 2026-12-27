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
