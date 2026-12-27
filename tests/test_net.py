import contextlib
import json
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
