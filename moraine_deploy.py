"""Explicit foreground TLS deployment for a locked loopback Moraine admin project."""
import contextlib
import http.client
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import time


def safe_bytes(path, maximum, private=False):
    """Snapshot a regular, owner-controlled file; no symlink or special device."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & (0o077 if private else 0o022)):
            raise ValueError("configuration/key/certificate input must be an owned regular file with safe permissions")
        data = stream.read(maximum + 1)
    if not data or len(data) > maximum:
        raise ValueError("configuration/key/certificate input exceeds size limit")
    return data


def private_copy(directory, name, data):
    path = directory / name
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
        stream.write(data)
    return path


def host_name(value):
    name = value.lower()
    if len(name) > 253 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", p)
                                  for p in name.split(".")):
        raise ValueError("hostname must be an ASCII DNS name, without port or wildcard")
    return name


def port_available(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", port))


TEMP_PATHS = ("body", "proxy", "fastcgi", "uwsgi", "scgi")


def nginx_config(port, upstream, hostname, console=False, preview=False, storage=None):
    tls = "" if preview else """
        ssl_certificate cert.pem;
        ssl_certificate_key key.pem;
        ssl_protocols TLSv1.2 TLSv1.3;
        ssl_ciphers ECDHE+AESGCM:ECDHE+CHACHA20;
        ssl_session_tickets off;
        ssl_session_cache off;
"""
    assets = """
        location = / { root public; try_files /index.html =404; default_type text/html; charset utf-8; }
        location = /openapi.json { alias public/openapi.json; default_type application/json; }
        add_header Content-Security-Policy "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'" always;
""" if console else ""
    if storage:
        assets += """
        location ^~ /objects/ {
            client_max_body_size 16m;
            proxy_pass http://unix:SOCKET:;
            proxy_http_version 1.1;
            proxy_request_buffering off;
            proxy_buffering off;
            proxy_pass_request_headers off;
            proxy_set_header Host localhost;
            proxy_set_header Authorization $http_authorization;
            proxy_set_header Content-Type $http_content_type;
            proxy_set_header Content-Length $content_length;
            proxy_set_header Connection close;
            proxy_next_upstream off;
        }
""".replace("SOCKET",str(storage))
    # All interpolated values are validated bounded integers or DNS labels.
    # Private filenames are relative to the isolated prefix, never interpolated.
    return f"""worker_processes 1;
pid nginx.pid;
error_log /dev/null crit;
worker_shutdown_timeout 5s;
events {{ worker_connections 64; }}
http {{
    access_log off;
    server_tokens off;
    client_header_timeout 5s;
    client_body_timeout 5s;
    send_timeout 10s;
    keepalive_timeout 5s;
    client_max_body_size 8192;
    client_body_buffer_size 8192;
    client_header_buffer_size 2k;
    large_client_header_buffers 2 2k;
    client_body_temp_path body;
    proxy_temp_path proxy;
    fastcgi_temp_path fastcgi;
    uwsgi_temp_path uwsgi;
    scgi_temp_path scgi;
    server {{
        listen 127.0.0.1:{port}{"" if preview else " ssl"};
        server_name {hostname};
        {tls}
        add_header X-Content-Type-Options nosniff always;
        add_header Cache-Control no-store always;
        if ($http_host = "") {{ return 400; }}
        if ($host != {hostname}) {{ return 421; }}
        if ($http_transfer_encoding != "") {{ return 400; }}
        {assets}
        location / {{
            proxy_pass http://127.0.0.1:{upstream};
            proxy_http_version 1.1;
            proxy_request_buffering on;
            proxy_buffering on;
            proxy_pass_request_headers off;
            proxy_set_header Host localhost;
            proxy_set_header Authorization $http_authorization;
            proxy_set_header Content-Type $http_content_type;
            proxy_set_header Content-Length $content_length;
            proxy_set_header Connection close;
            proxy_connect_timeout 2s;
            proxy_send_timeout 5s;
            proxy_read_timeout 10s;
            proxy_next_upstream off;
            proxy_intercept_errors off;
            proxy_hide_header Cache-Control;
            proxy_hide_header X-Content-Type-Options;
        }}
    }}
}}
"""


def stop_group(proc, sig, timeout):
    if proc is None:
        return True
    if proc.poll() is None:
        proc.send_signal(sig)
        try:
            proc.wait(timeout=timeout)
            if proc.returncode == 0:
                return True
        except subprocess.TimeoutExpired:
            pass
    # Spawned with start_new_session=True. A failed leader can leave its own
    # worker descendants behind; never target the user's nginx or other services.
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait()
    return False


def read_port(proc):
    end = time.monotonic() + 10
    data = b""
    with selectors.DefaultSelector() as selector:
        selector.register(proc.stdout, selectors.EVENT_READ)
        while time.monotonic() < end:
            if proc.poll() is not None:
                break
            if not selector.select(max(0, end - time.monotonic())):
                continue
            byte = os.read(proc.stdout.fileno(), 1)
            if not byte:
                break
            if byte == b"\n":
                if data.isdigit() and 1024 <= int(data) <= 65535:
                    return int(data)
                break
            data += byte
            if len(data) > 5:
                break
    raise RuntimeError("backend failed to announce a valid local port")


def health_probe(port, hostname, context=None):
    with socket.create_connection(("127.0.0.1", port), timeout=1) as raw:
        if context is None:
            sock = raw
        else:
            sock = context.wrap_socket(raw, server_hostname=hostname)
        try:
            sock.sendall(f"GET /health HTTP/1.1\r\nHost: {hostname}\r\nConnection: close\r\n\r\n".encode("ascii"))
            response = http.client.HTTPResponse(sock)
            response.begin()
            return response.status == 200 and response.read(128) == b'{"ok":true}'
        finally:
            if context is not None:
                sock.close()


def verify_proxy(proc, port, hostname, trust, stopping):
    end = time.monotonic() + 8
    while time.monotonic() < end and not stopping():
        if proc.poll() is not None:
            raise RuntimeError("TLS proxy failed to start (check local port and nginx TLS support)")
        try:
            if health_probe(port, hostname, trust):
                time.sleep(.05)
                if proc.poll() is None:
                    return
        except ssl.SSLCertVerificationError:
            raise ValueError("TLS certificate chain or hostname verification failed") from None
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(.1)
    raise RuntimeError("TLS proxy failed its verified HTTPS health probe")


METRIC_NAMES = frozenset({
    "queue_enter", "queue_ready", "queue_timeout", "queue_full", "queue_shutdown",
    "rate_limit", "pending_capacity", "frame_capacity", "worker_capacity", "worker_fork_failed",
    "worker_invalid", "worker_flush_failed", "worker_abnormal_exit", "worker_reap_missing",
    "worker_forced_stop", "worker_reuse", "worker_total", "db_connect", "db_prepare", "db_step",
    "db_commit", "db_rollback", "db_acquire", "db_release"
})


def safe_metric(row):
    return (isinstance(row, dict) and set(row) == {"metric", "count", "errors", "elapsed_us"}
            and type(row["metric"]) is str and row["metric"] in METRIC_NAMES
            and all(type(row[field]) is int and 0 <= row[field] <= (1 << 64) - 1
                    for field in ("count", "errors", "elapsed_us"))
            and 0 < row["count"] and row["errors"] <= row["count"])


def emit_logs(selector, proc, buffer):
    # Drain logs without recording raw child output. Only the generated access
    # log's two integer fields or fixed metrics are accepted; never echo a URL, secret or error.
    for _, _ in selector.select(.2):
        chunk = os.read(proc.stdout.fileno(), 4096)
        if not chunk:
            selector.unregister(proc.stdout)
            continue
        buffer.extend(chunk)
        while b"\n" in buffer:
            line, _, rest = buffer.partition(b"\n")
            buffer[:] = rest
            if len(line) > 192:
                continue
            try:
                row = json.loads(line)
                if (isinstance(row, dict) and set(row) == {"method_code", "status"}
                        and all(type(value) is int for value in row.values())) or safe_metric(row):
                    print(json.dumps(row, separators=(",", ":")), flush=True)
            except (ValueError, UnicodeError):
                pass
        if len(buffer) > 192:
            buffer.clear()


def checked_build(project,config,sdk):
    from moraine_packages import safe_read
    # Check generated source and locked build without preparing or modifying
    # the caller's Chinese source, credentials or lock file.
    command = [sys.executable, "-E","-s","-S","-B","-X","pycache_prefix=/dev/null", str(sdk / "moraine.py")]
    subprocess.run([*command, "web", "routes", "--project", str(project), "--check"],
                   check=True, stdout=subprocess.DEVNULL, timeout=60)
    generated = subprocess.run([*command, "zh", "lower", "--project", str(project), str(project / "main.zh")],
                               check=True, stdout=subprocess.PIPE, timeout=60).stdout
    if generated != safe_read(project, config["entry"], 2097152):
        raise ValueError("Chinese source has not been prepared; run moraine zh prepare --locked first")
    built = subprocess.run([*command, "project", "build", "--project", str(project), "--locked"],
                           check=True, stdout=subprocess.PIPE, timeout=120)
    binary = project / ".moraine" / config["name"]
    if binary.is_symlink() or not binary.is_file() or built.stdout.splitlines()[-1:] != [os.fsencode(binary)]:
        raise RuntimeError("unexpected locked build output")
    return binary,command


def export_api(args,sdk):
    """Package a host-native API. Never package runtime credentials or project data."""
    import hashlib
    import platform
    from moraine_version import VERSION
    from moraine_packages import read_json, safe_read, valid_config
    project=args.project.resolve(strict=True)
    config=read_json(project/"moraine.json")
    valid_config(config)
    if not {"task.worker","net.loopback"}.issubset(config.get("capabilities",[])):
        raise ValueError("export requires an admin service")
    target=args.output.absolute()
    if target.exists() or target.is_symlink():
        raise ValueError("output already exists")
    binary,command=checked_build(project,config,sdk)
    spec=subprocess.run([*command,"web","openapi","--project",str(project)],
                        check=True,capture_output=True,timeout=60).stdout
    files={"api":safe_read(project,binary.relative_to(project),128*1024*1024),
           "schema.sql":safe_read(project,"schema.sql",1048576),"openapi.json":spec}
    manifest=dict(sdk=VERSION,platform=sys.platform,machine=platform.machine(),
                  sha256={k:hashlib.sha256(v).hexdigest() for k,v in files.items()})
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage=Path(tmp)/"api"
        stage.mkdir(mode=0o700)
        for name,data in files.items():
            private_copy(stage,name,data)
        (stage/"api").chmod(0o700)
        private_copy(stage,"manifest.json",json.dumps(manifest,indent=2).encode())
        target.mkdir(mode=0o700)
        try:
            os.replace(stage,target)
        except OSError:
            with contextlib.suppress(OSError):
                target.rmdir()
            raise
    print(target)
    return 0


def serve(args, sdk, *, preview_ready=None):
    preview=preview_ready is not None
    port = args.port
    if not 1024 <= port <= 65535:
        raise ValueError("TLS port must be 1024–65535")
    hostname = host_name(args.hostname)
    nginx = shutil.which("nginx")
    if not nginx:
        raise ValueError("nginx with TLS support must be installed; no automatic installation")
    project = args.project.resolve(strict=True)
    from moraine_packages import read_json, safe_read, valid_config
    config = read_json(project / "moraine.json")
    valid_config(config)
    if "task.worker" not in config.get("capabilities", []) or "net.loopback" not in config.get("capabilities", []):
        raise ValueError("serve requires a locked zh-admin service project")
    if not (project / "main.zh").is_file():
        raise ValueError("serve requires a Chinese admin project")
    # Snapshot all sensitive inputs before launching any service.
    with tempfile.TemporaryDirectory(prefix="moraine-tls-", dir="/tmp") as temp:
        root = Path(temp).resolve()
        private_copy(root, "config.json", safe_bytes(args.config, 65536, private=True))
        trust=None
        if not preview:
            private_copy(root, "cert.pem", safe_bytes(args.cert, 262144))
            private_copy(root, "key.pem", safe_bytes(args.key, 262144, private=True))
            ca = None
            if args.ca is not None:
                ca = private_copy(root, "ca.pem", safe_bytes(args.ca, 262144))
            try:
                server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                server_context.load_cert_chain(root / "cert.pem", root / "key.pem", password=lambda: b"")
                trust = ssl.create_default_context(cafile=str(ca) if ca else None)
                trust.minimum_version = ssl.TLSVersion.TLSv1_2
            except (ssl.SSLError, OSError):
                raise ValueError("invalid TLS certificate, private key or trust CA") from None
        port_available(port)
        binary,command = checked_build(project,config,sdk)
        directory=root/"objects" if preview else getattr(args,"storage",None)
        if directory and not args.console:
            raise ValueError("--storage requires --console")
        if args.console:
            spec=subprocess.run([*command,"web","openapi","--project",project],capture_output=True,timeout=60,check=True).stdout
            if not {"/files","/scopes","/scope/{id}","/grants/revoke"}.issubset(json.loads(spec)["paths"]):
                raise ValueError("--console requires the multi-team zh-office template (0.150 or newer)")
            public=root/"public"
            public.mkdir(mode=0o700)
            page=safe_read(sdk,"examples/web/office/index.html",65536)
            if {"/grant-audit","/grant-audit/{id}"}.issubset(json.loads(spec)["paths"]):
                page=page.replace(b'data-audit="off"',b'data-audit="on"')
            paths=json.loads(spec)["paths"]
            if {"/members/move/{id}","/members/remove/{id}","/member-audit","/member-audit/{id}"}.issubset(paths):
                page=page.replace(b'data-members="off"',b'data-members="on"')
            if "/teams/files/{id}" in paths:
                page=page.replace(b'data-attachments="off"',b'data-attachments="on"')
            if directory:
                if "/objects-check/{id}" not in json.loads(spec)["paths"]:
                    raise ValueError("--storage requires a zh-office project with the team file guard")
                from moraine_storage import document
                spec=document(spec)
                page=page.replace(b' id="objects" hidden',b' id="objects"')
            private_copy(public,"index.html",page)
            private_copy(public,"openapi.json",spec)
        resources=contextlib.ExitStack()
        backend = proxy = None
        requested = False
        def shutdown(*_):
            nonlocal requested
            requested = True
        handlers = {sig: signal.signal(sig, shutdown) for sig in (signal.SIGTERM, signal.SIGINT)}
        try:
            if requested:
                return 0
            backend = subprocess.Popen([str(binary), str(root / "config.json")], cwd=project,
                                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, start_new_session=True)
            upstream = read_port(backend)
            if upstream == port or not health_probe(upstream, "localhost"):
                raise RuntimeError("backend failed loopback liveness check")
            # Prefix is private and unique; do not read default nginx config,
            # use system pid file or write logs into any existing installation.
            # Paths in ssl_certificate are relative to config directory.
            if directory:
                from moraine_storage import objects
                resources.enter_context(objects(root,directory,upstream))
            (root / "nginx.conf").write_text(nginx_config(port, upstream, hostname,args.console,preview,
                                                       root/"objects.sock" if directory else None))
            for name in TEMP_PATHS:
                (root / name).mkdir(mode=0o700)
            options = [nginx, "-p", str(root) + "/", "-c", str(root / "nginx.conf")]
            checked = subprocess.run([*options, "-t"], stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, timeout=10)
            if checked.returncode:
                raise RuntimeError("isolated nginx configuration validation failed")
            port_available(port)
            if requested:
                return 0
            proxy = subprocess.Popen([*options, "-g", "daemon off;"], cwd=root,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True)
            verify_proxy(proxy, port, hostname, trust, lambda: requested)
            if preview:preview_ready()
            scheme="http" if preview else "https"
            print(f"{scheme.upper()} ready: {scheme}://{hostname}:{port} (127.0.0.1 only)", flush=True)
            with selectors.DefaultSelector() as selector:
                selector.register(backend.stdout, selectors.EVENT_READ)
                buffer = bytearray()
                while not requested:
                    if backend.poll() is not None or proxy.poll() is not None:
                        raise RuntimeError("deployment process exited unexpectedly")
                    emit_logs(selector, backend, buffer)
            return 0
        finally:
            # If backend crashed, terminate any remaining owned workers before
            # waiting for nginx; otherwise let nginx drain while backend lives.
            backend_clean = True
            if backend is not None and backend.poll() is not None:
                backend_clean = stop_group(backend, signal.SIGTERM, 8)
                backend_stopped = True
            else:
                backend_stopped = False
            proxy_clean = stop_group(proxy, signal.SIGQUIT, 7)
            resources.close()
            if not backend_stopped:
                backend_clean = stop_group(backend, signal.SIGTERM, 8)
            if backend is not None:
                backend.stdout.close()
            for sig, handler in handlers.items():
                signal.signal(sig, handler)
            if requested and not (proxy_clean and backend_clean):
                raise RuntimeError("deployment required forced process cleanup")
