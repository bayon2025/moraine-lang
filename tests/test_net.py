import contextlib
import json
import os
import pathlib
import select
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLI = str(ROOT / "moraine")


class LoopbackNetworkTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name).resolve()

    def command(self, *args, status=0):
        done = subprocess.run(args, cwd=self.root, capture_output=True, timeout=15)
        self.assertEqual(done.returncode, status, done.stderr.decode(errors="replace"))
        return done

    def morserve(self):
        project = self.root / "project"
        shutil.copytree(ROOT / "examples" / "morserve", project)
        self.command(CLI, "project", "lock", "--project", project)
        result = self.command(CLI, "project", "build", "--project", project, "--locked")
        return pathlib.Path(result.stdout.decode().strip())

    @contextlib.contextmanager
    def endpoint(self, executable):
        process = subprocess.Popen([executable, "0"], cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            ready, _, _ = select.select([process.stdout], [], [], 4)
            self.assertTrue(ready, "native server failed to announce its local port")
            line = process.stdout.readline()
            self.assertRegex(line, rb"^port=[1-9][0-9]*\n$")
            port = int(line.split(b"=")[1])
            with socket.create_connection(("127.0.0.1", port), timeout=3) as client:
                yield client
            self.assertEqual(process.wait(timeout=4), 0, process.stderr.read())
        finally:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=2)

    @staticmethod
    def exchange(client, request=b""):
        if request:
            client.sendall(request)
        data = bytearray()
        while True:
            try:
                chunk = client.recv(1024)
            except ConnectionResetError:
                if not data:
                    raise
                break
            if not chunk:
                break
            data.extend(chunk)
            if len(data) > 4096:
                raise AssertionError("unbounded HTTP response")
        return bytes(data)

    def test_multiple_queued_connections_and_json(self):
        program = self.morserve()
        server = subprocess.Popen([program, "0", "4"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            self.assertTrue(select.select([server.stdout], [], [], 4)[0])
            port = int(server.stdout.readline().strip().split(b"=")[1])
            with contextlib.ExitStack() as stack:
                clients = [stack.enter_context(socket.create_connection(("127.0.0.1", port), timeout=4)) for _ in range(4)]
                for client, path in zip(clients, [b"/missing", b"/health", b"/api/status", b"/"]):
                    client.sendall(b"GET " + path + b" HTTP/1.1\r\nHost: localhost\r\n\r\n")
                responses = [self.exchange(client) for client in clients]
                self.assertIn(b"404 Not Found", responses[0])
                self.assertEqual(json.loads(responses[1].split(b"\r\n\r\n")[1]), {"status": "ok"})
                self.assertEqual(json.loads(responses[2].split(b"\r\n\r\n")[1]), {"service": 'Moraine "HTTP"'})
                self.assertIn(b"Hello from Moraine", responses[3])
            self.assertEqual(server.wait(timeout=4), 0)
        finally:
            if server.poll() is None:
                server.kill()
            server.communicate(timeout=2)

    def test_http_routes_actual_native_one_shot(self):
        program = self.morserve()
        for path, expected in (
            (b"/health", b'{"status":"ok"}\n'),
            (b"/", b"<h1>Hello from Moraine</h1>"),
        ):
            with self.endpoint(program) as client:
                data = self.exchange(client, b"GET " + path + b" HTTP/1.1\r\nHost: localhost\r\n\r\n")
                self.assertTrue(data.startswith(b"HTTP/1.1 200 OK\r\n"))
                self.assertIn(b"Connection: close\r\n", data)
                self.assertIn(expected, data)
        with self.endpoint(program) as client:
            data = self.exchange(client, b"GET /health HTTP/1.0\r\n\r\n")
            self.assertTrue(data.startswith(b"HTTP/1.1 200 OK\r\n"))

    def test_reject_malformed_methods_headers_and_oversized_request(self):
        program = self.morserve()
        for request, status in (
            (b"GET /absent HTTP/1.1\r\nHost: localhost\r\n\r\n", b"404"),
            (b"POST / HTTP/1.1\r\nHost: localhost\r\n\r\n", b"405"),
            (b"GET / HTTP/1.1\r\n\r\n", b"400"),
            (b"GET / HTTP/1.1\r\nHost: a\r\nHOST: b\r\n\r\n", b"400"),
            (b"GET / HTTP/1.1\r\nHost: a\r\nContent-Length: 0\r\n\r\n", b"400"),
            (b"GET / HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n", b"400"),
            (b"GET / HTTP/1.1\r\nHost: a\r\n\x00bad\r\n\r\n", b"400"),
            (b"GET / HTTP/1.1\r\nHost: a\r\nX: " + b"x" * 2048, b"431"),
        ):
            with self.subTest(status=status, head=request[:36]), self.endpoint(program) as client:
                self.assertTrue(self.exchange(client, request).startswith(b"HTTP/1.1 " + status + b" "))

    def test_slow_request_shares_one_deadline(self):
        program = self.morserve()
        with self.endpoint(program) as client:
            started = time.monotonic()
            client.sendall(b"GET /")
            time.sleep(0.9)
            client.sendall(b"health HTTP/1.1\r\n")
            data = self.exchange(client)
            self.assertTrue(data.startswith(b"HTTP/1.1 408 "))
            self.assertLess(time.monotonic() - started, 2.7)

    def test_native_tcp_client_binary_eof_timeouts_and_stale_tokens(self):
        source = self.root / "tcp.mor"
        source.write_text('''import net "std:net";
export fn moraine_main(argc: i32) -> i32 {
    if net.deadline(0) != 0u64 { return 10; }
    if net.deadline(30001) != 0u64 { return 11; }
    if net.connect(0, net.deadline(500)) >= 0 { return 12; }
    let listener: i32 = net.listen(0);
    if listener < 0 { return 13; }
    let port: i32 = net.local_port(listener);
    if port < 1 { return 14; }
    if !net.timed_out(net.accept(listener, net.deadline(30))) { return 15; }
    let client: i32 = net.connect(port, net.deadline(500));
    if client < 0 { return 16; }
    let peer: i32 = net.accept(listener, net.deadline(500));
    if peer < 0 { return 17; }
    if !net.read_timed_out(net.read_byte(peer, net.deadline(30))) { return 18; }
    if net.write_byte(client, 256u64, net.deadline(500)) >= 0 { return 19; }
    if net.write_byte(client, 0u64, net.deadline(500)) != 0 { return 20; }
    if net.write_byte(client, 255u64, net.deadline(500)) != 0 { return 21; }
    if net.write_text(client, "OK", net.deadline(500)) != 0 { return 22; }
    if net.close(client) != 0 { return 23; }
    if net.read_byte(peer, net.deadline(500)) != 0u64 { return 24; }
    if net.read_byte(peer, net.deadline(500)) != 255u64 { return 25; }
    if net.read_byte(peer, net.deadline(500)) != 79u64 { return 26; }
    if net.read_byte(peer, net.deadline(500)) != 75u64 { return 27; }
    if !net.eof(net.read_byte(peer, net.deadline(500))) { return 28; }
    let second: i32 = net.connect(port, net.deadline(500));
    if second < 0 { return 29; }
    if second == client { return 30; }
    if net.close(client) >= 0 { return 31; }
    if net.write_byte(client, 65u64, net.deadline(500)) >= 0 { return 32; }
    if net.close(second) != 0 { return 33; }
    if net.close(peer) != 0 { return 34; }
    return net.close(listener);
}
''')
        executable = self.root / "tcp"
        self.command(CLI, "build", source, "-o", executable)
        self.command(executable)
        for profile in ("core", "kernel", "user"):
            result = self.command(CLI, "check", source, "--profile", profile, status=1)
            self.assertIn(b"forbids hosted std:net", result.stderr)

    def test_peer_reset_does_not_kill_native_writer(self):
        source = self.root / "reset.mor"
        source.write_text('''import io "std:io";
import net "std:net";
import text "std:text";
export fn moraine_main(argc: i32) -> i32 {
    using arg = alloc_u8(5u32);
    if !buffer_ok(arg) { return 9; }
    let size: u32 = io.read_arg(argc, 1, borrow mut arg);
    match text.parse_i32(borrow arg, 0u32, size) {
        ok(port) {
            let stream: i32 = net.connect(port, net.deadline(500));
            if stream < 0 { return 11; }
            let read: u64 = net.read_byte(stream, net.deadline(2000));
            if read <= 255u64 { return 12; }
            let sent: i32 = net.write_text(stream, "not delivered", net.deadline(500));
            let closed: i32 = net.close(stream);
            if sent >= 0 { return 13; }
            return closed;
        }
        err(reason) { return 10; }
    }
}
''')
        executable = self.root / "reset"
        self.command(CLI, "build", source, "-o", executable)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            listener.settimeout(4)
            process = subprocess.Popen([executable, str(listener.getsockname()[1])], cwd=self.root)
            try:
                client, _ = listener.accept()
                with client:
                    client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                self.assertEqual(process.wait(timeout=4), 0)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=2)

    def test_wait_readable_multiple_streams_buffered_eof_and_invalid_tokens(self):
        source = self.root / "ready.mor"
        source.write_text('''import net "std:net";
export fn moraine_main(argc: i32) -> i32 {
    using watches = vec_i32();
    if net.wait_readable(borrow watches, net.deadline(20)) != -2 { return 1; }
    let listener: i32 = net.listen(0);
    if listener < 0 { return 2; }
    if !vec_push(watches, listener) { return 3; }
    if net.wait_readable(borrow watches, net.deadline(20)) != -4 { return 4; }
    if net.wait_readable(borrow watches, 0u64) != -2 { return 5; }
    let port: i32 = net.local_port(listener);
    let a: i32 = net.connect(port, net.deadline(500));
    if a < 0 { return 6; }
    if net.wait_readable(borrow watches, net.deadline(500)) != 1 { return 7; }
    let first: i32 = net.accept(listener, net.deadline(500));
    if first < 0 { return 8; }
    let b: i32 = net.connect(port, net.deadline(500));
    if b < 0 { return 9; }
    let second: i32 = net.accept(listener, net.deadline(500));
    if second < 0 { return 10; }
    if !vec_push(watches, first) { return 11; }
    if !vec_push(watches, second) { return 12; }
    if net.write_text(b, "xyz", net.deadline(500)) != 0 { return 13; }
    let only: i32 = net.wait_readable(borrow watches, net.deadline(500));
    if only != 4 { return 14; }
    if !net.is_readable(only, 2u32) { return 15; }
    if net.is_readable(only, 1u32) { return 16; }
    if net.read_byte(second, net.deadline(500)) != 120u64 { return 17; }
    if net.wait_readable(borrow watches, net.deadline(500)) != 4 { return 18; }
    if net.write_byte(a, 65u64, net.deadline(500)) != 0 { return 19; }
    let deadline: u64 = net.deadline(500);
    var mask: i32 = net.wait_readable(borrow watches, deadline);
    // The local TCP packet may arrive just after the buffered observation.
    while mask == 4 { mask = net.wait_readable(borrow watches, deadline); }
    if mask != 6 { return 20; }
    if net.read_byte(first, deadline) != 65u64 { return 21; }
    if net.read_byte(second, deadline) != 121u64 { return 22; }
    if net.read_byte(second, deadline) != 122u64 { return 23; }
    if net.wait_readable(borrow watches, net.deadline(20)) != -4 { return 24; }
    if net.close(a) != 0 { return 25; }
    if net.wait_readable(borrow watches, net.deadline(500)) != 2 { return 26; }
    if !net.eof(net.read_byte(first, net.deadline(500))) { return 27; }
    if net.close(first) != 0 { return 28; }
    if net.wait_readable(borrow watches, net.deadline(500)) != -2 { return 29; }
    watches[1u32] = second;
    if net.wait_readable(borrow watches, net.deadline(500)) != -2 { return 30; }
    watches[1u32] = b;
    if net.wait_readable(borrow watches, net.deadline(20)) != -4 { return 31; }
    if net.is_readable(-4, 0u32) { return 32; }
    if net.is_readable(255, 8u32) { return 33; }
    if !net.is_readable(128, 7u32) { return 34; }
    var i: u32 = 3u32;
    while i < 9u32 {
        if !vec_push(watches, listener) { return 35; }
        i = i + 1u32;
    }
    if net.wait_readable(borrow watches, net.deadline(500)) != -2 { return 36; }
    if net.close(second) != 0 { return 37; }
    if net.close(b) != 0 { return 38; }
    return net.close(listener);
}
''')
        executable = self.root / "ready"
        self.command(CLI, "build", source, "-o", executable)
        self.command(executable)

    def test_wait_readable_all_slots_actual_delayed_connection_and_capability(self):
        source = self.root / "main.mor"
        source.write_text('''import net "std:net";
import io "std:io";
export fn moraine_main(argc: i32) -> i32 {
    using watches = vec_i32();
    var i: u32 = 0u32;
    while i < 8u32 {
        let listener: i32 = net.listen(0);
        if listener < 0 { return 1; }
        if !vec_push(watches, listener) { return 2; }
        i = i + 1u32;
    }
    let eighth: i32 = watches[7u32];
    if io.print("port=") != 0 { return 7; }
    if io.write_i32(1, net.local_port(eighth)) != 0 { return 7; }
    if io.println("") != 0 { return 7; }
    if io.flush(1) != 0 { return 7; }
    let before: u64 = net.deadline(2000);
    if net.wait_readable(borrow watches, before) != 128 { return 3; }
    if net.wait_readable(borrow watches, before) != 128 { return 4; }
    if net.wait_readable(borrow watches, 1u64) != -4 { return 5; }
    i = 0u32;
    while i < 8u32 {
        if net.close(watches[i]) != 0 { return 6; }
        i = i + 1u32;
    }
    return 0;
}
''')
        # A standalone build verifies the actual native polling entry point.
        executable = self.root / "eight"
        self.command(CLI, "build", source, "-o", executable)
        process = subprocess.Popen([executable], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            self.assertTrue(select.select([process.stdout], [], [], 4)[0])
            port = int(process.stdout.readline().strip().split(b"=")[1])
            time.sleep(0.10)
            with socket.create_connection(("127.0.0.1", port), timeout=3):
                self.assertEqual(process.wait(timeout=4), 0, process.stderr.read())
        finally:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=2)
        manifest = self.root / "moraine.json"
        config = {"version": 1, "entry": "main.mor", "name": "ready", "capabilities": ["heap", "net.loopback", "stdout", "stderr"]}
        manifest.write_text(json.dumps(config))
        self.command(CLI, "project", "lock", "--project", self.root)
        report = json.loads(self.command(CLI, "project", "capabilities", "--project", self.root).stdout)
        self.assertEqual(set(report["required"]), {"heap", "net.loopback", "stdout", "stderr"})
        self.assertFalse(report["missing"])
        config["capabilities"].remove("net.loopback")
        manifest.write_text(json.dumps(config))
        self.assertIn(b"net.loopback", self.command(CLI, "project", "lock", "--project", self.root, status=1).stderr)


    def test_nonblocking_write_backpressure_and_dual_readiness(self):
        source = self.root / "writer.mor"
        source.write_text(r'''
import net "std:net";
import io "std:io";
fn announce(label:i32,value:i32)->i32 {
    if label==0 {if io.print("port=")!=0 {return 1;}}
    if label==1 {if io.print("blocked=")!=0 {return 1;}}
    if label==2 {if io.print("total=")!=0 {return 1;}}
    if io.write_i32(1,value)!=0 {return 1;}
    if io.println("")!=0 {return 1;}
    return io.flush(1);
}
export fn moraine_main(argc:i32)->i32 {
    let listener:i32=net.listen(0);
    if listener<0 {return 1;}
    using one=vec_i32();
    if !vec_push(one,listener) {return 2;}
    if net.wait_io(borrow one,0u32,1u32,net.deadline(20))!=-2 {return 3;}
    if net.wait_io(borrow one,0u32,0u32,net.deadline(20))!=-2 {return 3;}
    if net.wait_io(borrow one,2u32,0u32,net.deadline(20))!=-2 {return 3;}
    if net.wait_io(borrow one,1u32,0u32,net.deadline(20))!=-4 {return 3;}
    if announce(0,net.local_port(listener))!=0 {return 4;}
    let before:u64=net.deadline(15000);
    let slow:i32=net.accept(listener,before);
    let fast:i32=net.accept(listener,before);
    if slow<0 {return 5;}
    if fast<0 {return 5;}
    using both=vec_i32();
    if !vec_push(both,slow) {return 6;}
    if !vec_push(both,fast) {return 6;}
    if net.wait_io(borrow both,0u32,1u32,before)!=-2 {return 7;}
    if net.wait_io(borrow both,2u32,5u32,before)!=-2 {return 7;}
    let w:i32=net.wait_io(borrow both,2u32,1u32,before);
    if w!=256 {return 8;}
    if !net.io_writable(w,0u32) {return 8;}
    if net.io_readable(w,1u32) {return 8;}
    if net.io_writable(65536,0u32) {return 8;}
    if net.io_readable(-4,0u32) {return 8;}
    using payload=alloc_u8(64u32);
    if !buffer_ok(payload) {return 9;}
    var i:u32=0u32;
    while i<64u32 {
        payload[i]=narrow_u8((i*17u32)%256u32);
        i=i+1u32;
    }
    if net.try_write_some(listener,borrow payload,0u32,1u32)!=-2 {return 10;}
    if net.try_write_some(slow,borrow payload,0u32,65u32)!=-2 {return 10;}
    if net.try_write_some(slow,borrow payload,64u32,1u32)!=-2 {return 10;}
    if net.try_write_some(slow,borrow payload,4294967295u32,1u32)!=-2 {return 10;}
    if net.try_write_some(slow,borrow payload,0u32,0u32)!=-2 {return 10;}
    var total:i32=0;
    var blocked:bool=false;
    // The peer never reads until the other connection receives its response.
    while !blocked {
        if total>=16777216 {return 12;}
        let offset:u32=to_u32(to_f64(total%64));
        let sent:i32=net.try_write_some(slow,borrow payload,offset,64u32-offset);
        if sent<0 {return 11;}
        if sent==0 {blocked=true;}
        total=total+sent;
    }
    if !blocked {return 12;}
    if total==0 {return 12;}
    if announce(1,total)!=0 {return 13;}
    // A blocked writer must not prevent servicing another stream.
    var ready:i32=net.wait_io(borrow both,2u32,1u32,before);
    var ready_fast:bool=false;
    while !ready_fast {
        if ready<0 {return 14;}
        if net.io_readable(ready,1u32) {ready_fast=true;}
        else {ready=net.wait_io(borrow both,2u32,1u32,before);}
    }
    if net.try_read_byte(fast)!=97u64 {return 15;}
    ready=net.wait_io(borrow both,3u32,2u32,before);
    if !net.io_readable(ready,1u32) {return 16;}
    if !net.io_writable(ready,1u32) {return 16;}
    if net.try_read_byte(fast)!=98u64 {return 17;}
    if net.try_read_byte(fast)!=99u64 {return 17;}
    using response=alloc_u8(4u32);
    if !buffer_ok(response) {return 18;}
    response[0u32]=99u8;
    response[1u32]=255u8;
    response[2u32]=0u8;
    response[3u32]=128u8;
    var offset:u32=1u32;
    one[0u32]=fast;
    while offset<4u32 {
        if !net.io_writable(net.wait_io(borrow one,0u32,1u32,before),0u32) {return 19;}
        let sent:i32=net.try_write_some(fast,borrow response,offset,4u32-offset);
        if sent<0 {return 20;}
        offset=offset+to_u32(to_f64(sent));
    }
    if net.close(fast)!=0 {return 21;}
    if net.try_write_some(fast,borrow response,0u32,1u32)!=-2 {return 21;}
    if net.wait_io(borrow both,3u32,1u32,before)!=-2 {return 21;}
    one[0u32]=slow;
    // Resume exactly from the actual accepted prefix after the client reads.
    let goal:i32=total+257;
    while total<goal {
        if !net.io_writable(net.wait_io(borrow one,0u32,1u32,before),0u32) {return 22;}
        let at:u32=to_u32(to_f64(total%64));
        var count:u32=64u32-at;
        let remain:u32=to_u32(to_f64(goal-total));
        if remain<count {count=remain;}
        let sent:i32=net.try_write_some(slow,borrow payload,at,count);
        if sent<0 {return 23;}
        total=total+sent;
    }
    if net.close(slow)!=0 {return 24;}
    if announce(2,total)!=0 {return 25;}
    return net.close(listener);
}
''')
        executable = self.root / "writer"
        self.command(CLI,"build",source,"-o",executable)
        # Native TCP peer with a deliberately small receive window. No external
        # address, no system socket-limit changes, no mocked send/poll.
        server = subprocess.Popen([executable],stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0)
        def read_line():
            self.assertTrue(select.select([server.stdout],[],[],20)[0],"native writer stalled")
            return server.stdout.readline()
        try:
            port=int(read_line().split(b"=")[1])
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as slow:
                slow.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,32768)
                slow.settimeout(15)
                slow.connect(("127.0.0.1",port))
                with socket.create_connection(("127.0.0.1",port),timeout=15) as fast:
                    blocked=int(read_line().split(b"=")[1])
                    self.assertGreater(blocked,0)
                    self.assertLess(blocked,16777216)
                    fast.sendall(b"abc")
                    self.assertEqual(self.exchange(fast),b"\xff\x00\x80")
                    received=bytearray()
                    while True:
                        chunk=slow.recv(65536)
                        if not chunk: break
                        received.extend(chunk)
                        self.assertLessEqual(len(received),16777216+257)
                    total=int(read_line().split(b"=")[1])
                    self.assertEqual(total,blocked+257)
                    self.assertEqual(len(received),total)
                    pattern=bytes((i*17)%256 for i in range(64))
                    self.assertEqual(received,(pattern*((total+63)//64))[:total])
            self.assertEqual(server.wait(timeout=3),0,server.stderr.read())
        finally:
            if server.poll() is None:server.kill()
            server.communicate(timeout=2)

        manifest=self.root/"moraine.json"
        manifest.write_text(json.dumps({"version":1,"name":"boundedwriter","entry":"writer.mor","capabilities":["heap","stdout","stderr"]}))
        denied=self.command(CLI,"project","lock","--project",self.root,status=1)
        self.assertIn(b"net.loopback",denied.stderr)

    def test_socket_slots_and_literal_requirement(self):
        source = self.root / "limit.mor"
        source.write_text('''import net "std:net";
export fn moraine_main(argc: i32) -> i32 {
    var opened: [i32; 8] = [0, 0, 0, 0, 0, 0, 0, 0];
    var i: u32 = 0u32;
    while i < 8u32 {
        opened[i] = net.listen(0);
        if opened[i] < 0 { return 10; }
        i = i + 1u32;
    }
    if net.listen(0) != -3 { return 11; }
    let first: i32 = opened[0u32];
    if net.close(first) != 0 { return 12; }
    let replacement: i32 = net.listen(0);
    if replacement < 0 { return 13; }
    if replacement == first { return 14; }
    if net.local_port(first) >= 0 { return 15; }
    if net.close(replacement) != 0 { return 16; }
    i = 1u32;
    while i < 8u32 {
        if net.close(opened[i]) != 0 { return 17; }
        i = i + 1u32;
    }
    return 0;
}
''')
        executable = self.root / "limit"
        self.command(CLI, "build", source, "-o", executable)
        self.command(executable)
        source.write_text('import net "std:net"; export fn moraine_main(argc: i32) -> i32 { return net.write_text(0, 1, 0u64); }')
        got = self.command(CLI, "check", source, status=1)
        self.assertIn(b"expected a string literal", got.stderr)

    def test_worker_claim_listener_and_reap(self):
        fixture=self.root/"worker.c"
        fixture.write_text(r'''
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>
uint64_t moraine_net_deadline(int32_t);
int32_t moraine_net_listen(int32_t);
int32_t moraine_net_port(int32_t);
int32_t moraine_net_connect(int32_t,uint64_t);
int32_t moraine_net_next(int32_t,int32_t,int32_t);
int32_t moraine_net_claim(int32_t,int32_t,int32_t);
int32_t moraine_net_close(int32_t);
int32_t moraine_net_write_text(int32_t,const char *,uint64_t);
int32_t moraine_net_worker_start(int32_t,int32_t);
int32_t moraine_net_worker_finish(int32_t,int32_t);
int32_t moraine_net_worker_drain(void);
int32_t moraine_main(int32_t argc){
    (void)argc;
    int a=moraine_net_listen(0), b=moraine_net_listen(0);
    if(a<=0||b<=0)return 1;
    int client=moraine_net_connect(moraine_net_port(a),moraine_net_deadline(500));
    if(client<=0)return 2;
    if(moraine_net_write_text(client,"go",moraine_net_deadline(500)))return 3;
    int stream=moraine_net_next(a,1000,4);
    if(stream<=0||stream==client)return 4;
    if(moraine_net_worker_start(a,stream)!=-2)return 5;
    if(moraine_net_claim(a,stream,64))return 6;
    if(moraine_net_worker_start(b,stream)!=-2)return 7;
    int work=moraine_net_worker_start(a,stream);
    if(work==0){
        if(moraine_net_port(a)!=-2||moraine_net_port(b)!=-2||moraine_net_close(client)!=-2)return 8;
        if(moraine_net_worker_start(a,stream)!=-2)return 9;
        if(moraine_net_write_text(stream,"ok",moraine_net_deadline(500)))return 10;
        if(moraine_net_close(stream))return 11;
        return moraine_net_worker_finish(1,200);
    }
    if(work!=1)return 12;
    if(moraine_net_worker_start(a,stream)!=-2||moraine_net_close(stream)!=-2)return 13;
    if(moraine_net_worker_drain())return 14;
    if(moraine_net_close(client)||moraine_net_close(a)||moraine_net_close(b))return 15;
    return 0;
}
''')
        binary=self.root/"worker"
        self.command("cc",ROOT/"stdlib/host.c",fixture,"-o",binary)
        result=self.command(binary)
        self.assertEqual(json.loads(result.stdout),{"method_code":1,"status":200})

    def test_explicit_worker_bounded_admission_and_recovery(self):
        fixture=self.root/"bounded_worker.c"
        fixture.write_text(r'''
#include <stdint.h>
#include <stdio.h>
uint64_t moraine_net_deadline(int32_t);
int32_t moraine_net_listen(int32_t);
int32_t moraine_net_port(int32_t);
int32_t moraine_net_connect(int32_t,uint64_t);
int32_t moraine_net_next(int32_t,int32_t,int32_t);
int32_t moraine_net_claim(int32_t,int32_t,int32_t);
int32_t moraine_net_close(int32_t);
int32_t moraine_net_write_text(int32_t,const char *,uint64_t);
uint64_t moraine_net_read_byte(int32_t,uint64_t);
int32_t moraine_net_worker_start(int32_t,int32_t);
int32_t moraine_net_worker_start_bounded(int32_t,int32_t,int32_t);
int32_t moraine_net_worker_finish(int32_t,int32_t);
int32_t moraine_net_worker_drain(void);

static int accept_pair(int a,int *client) {
    *client=moraine_net_connect(moraine_net_port(a),moraine_net_deadline(1000));
    if(*client<=0||moraine_net_write_text(*client,"g",moraine_net_deadline(1000)))return -1;
    int stream=moraine_net_next(a,2000,4);
    if(stream<=0||moraine_net_claim(a,stream,64))return -1;
    return stream;
}
static int child(int listener,int stream,int client) {
    if(moraine_net_port(listener)!=-2||moraine_net_close(client)!=-2)return 31;
    if(moraine_net_worker_start_bounded(listener,stream,4)!=-2)return 32;
    if(moraine_net_read_byte(stream,moraine_net_deadline(3000))!='g')return 33;
    if(moraine_net_read_byte(stream,moraine_net_deadline(3000))!='x')return 34;
    if(moraine_net_write_text(stream,"k",moraine_net_deadline(1000)))return 35;
    if(moraine_net_close(stream))return 36;
    return moraine_net_worker_finish(1,200);
}
int32_t moraine_main(int32_t argc){
    (void)argc;
    int a=moraine_net_listen(0),clients[5];
    if(a<=0)return 1;
    for(int i=0;i<4;i++){
        int s=accept_pair(a,&clients[i]);if(s<=0)return 2;
        if(moraine_net_worker_start_bounded(a,s,0)!=-2||
           moraine_net_worker_start_bounded(a,s,9)!=-2)return 3;
        int work=moraine_net_worker_start_bounded(a,s,4);
        if(work==0)return child(a,s,clients[i]);
        if(work!=1||moraine_net_close(s)!=-2)return 4;
    }
    int s=accept_pair(a,&clients[4]);if(s<=0)return 5;
    if(moraine_net_worker_start(a,s)!=-3||
       moraine_net_worker_start_bounded(a,s,4)!=-3)return 6;
    for(int i=0;i<4;i++)if(moraine_net_write_text(clients[i],"x",moraine_net_deadline(1000)))return 7;
    for(int i=0;i<4;i++){
        if(moraine_net_read_byte(clients[i],moraine_net_deadline(3000))!='k'||
           moraine_net_close(clients[i]))return 8;
    }
    if(moraine_net_worker_drain())return 9;
    /* Existing claim remains unconsumed after capacity refusal. */
    int work=moraine_net_worker_start_bounded(a,s,1);
    if(work==0)return child(a,s,clients[4]);
    if(work!=1)return 10;
    if(moraine_net_write_text(clients[4],"x",moraine_net_deadline(1000))||
       moraine_net_read_byte(clients[4],moraine_net_deadline(3000))!='k'||
       moraine_net_close(clients[4])||moraine_net_worker_drain()||moraine_net_close(a))return 11;
    return 0;
}
''')
        binary=self.root/"bounded_worker"
        self.command("cc",ROOT/"stdlib/host.c",fixture,"-o",binary)
        result=self.command(binary)
        self.assertEqual([json.loads(line) for line in result.stdout.splitlines()],
                         [{"method_code":1,"status":200}]*5)
        observed=subprocess.run([binary],cwd=self.root,capture_output=True,timeout=15,check=True,
                                env={**os.environ,"MORAINE_WORKER_METRICS":"1"})
        rows=[json.loads(line) for line in observed.stdout.splitlines()]
        self.assertEqual(sum(row["count"] for row in rows if row.get("metric")=="worker_capacity"),2)
        self.assertEqual(sum(row["count"] for row in rows if row.get("metric")=="worker_total"),5)
        self.assertEqual(sum(row.get("status")==200 for row in rows),5)

    def test_worker_metrics_full_pipe_never_blocks(self):
        fixture=self.root/"metrics_pipe.c"
        fixture.write_text(r"""
#include <stdint.h>
int32_t moraine_net_worker_log(int32_t,int32_t);
int32_t moraine_net_worker_start(int32_t,int32_t);
int32_t moraine_main(int32_t argc){
    (void)argc;
    for(int i=0;i<100000;i++){
        if(moraine_net_worker_start(0,0)!=-2)return 2;
        if(moraine_net_worker_log(1,200))return 1;
    }
    return 0;
}
""")
        binary=self.root/"metrics_pipe"
        self.command("cc",ROOT/"stdlib/host.c",fixture,"-o",binary)
        # No reader until the service has exited: an ordinary blocking logger
        # cannot write this many lines into an anonymous pipe.
        with subprocess.Popen([binary],stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                              env={**os.environ,"MORAINE_WORKER_METRICS":"1"}) as proc:
            try:self.assertEqual(proc.wait(timeout=5),0)
            finally:
                if proc.poll() is None:proc.kill()
                out,_=proc.communicate(timeout=5)
        rows=out.splitlines()
        self.assertGreater(len(rows),0)
        self.assertLess(len(rows),100000)
        parsed=[json.loads(row) for row in rows]
        access={"method_code":1,"status":200}
        metric={"metric":"worker_invalid","count":1,"errors":1,"elapsed_us":0}
        self.assertTrue(all(row in (access,metric) for row in parsed))
        self.assertIn(access,parsed)
        self.assertIn(metric,parsed)
