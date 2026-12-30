"""Optional private object storage for the local Web proxy. No client paths."""
import contextlib
import http.client
import http.server
import json
import os
import re
import socketserver
import stat
import tempfile
import threading

MAX_FILE = 16 * 1024 * 1024
BLOCK = 65536
KEY = re.compile(r"/objects/([1-9][0-9]{0,9})/([1-9][0-9]{0,9})")


def storage_directory(path):
    path = path.absolute()
    if path.resolve() != path:
        raise ValueError("storage directory requires a canonical path")
    if not path.parent.is_dir():
        raise ValueError("create the parent of the storage directory first")
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError("storage must be a private directory owned by the current user")
    marker = path / ".moraine-objects-v1"
    if not any(path.iterdir()):
        marker.touch(mode=0o600, exist_ok=False)
    if marker.is_symlink() or not marker.is_file():
        raise ValueError("storage must be empty or initialized by Moraine")
    return path


class Objects(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    request_queue_size = 8
    daemon_threads = False

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            with request, contextlib.suppress(OSError):
                request.sendall(b"HTTP/1.0 503 Busy\r\nContent-Length: 0\r\n\r\n")
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


class Transfer(http.server.BaseHTTPRequestHandler):
    timeout = 10
    def log_message(self, *args):
        pass

    def reply(self, status):
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def authorize(self, team):
        token = self.headers.get("Authorization","")
        if not re.fullmatch(r"Bearer [0-9a-f]{64}", token):
            return 401
        for path in ("/auth/me", "/objects-check/"+team):
            conn = http.client.HTTPConnection("127.0.0.1", self.server.backend, timeout=4)
            with contextlib.closing(conn):
                conn.request("GET",path,headers={"Authorization":token,"Host":"localhost","Connection":"close"})
                response = conn.getresponse()
                if response.status != 200:
                    return response.status if response.status in (401,403,404,429) else 503
                if path == "/auth/me":
                    role = json.loads(response.read(1024))["role"]
                    if role != "admin" and not (role=="reader" and self.command=="GET"):
                        return 403
                else:
                    epoch = json.loads(response.read(128))
                    if type(epoch) is not int or not 1 <= epoch <= 2147483647:
                        return 503
                    self.epoch = epoch
        return 200

    def transfer(self):
        match = KEY.fullmatch(self.path)
        if not match or any(int(k)>2147483647 for k in match.groups()):
            return self.reply(404)
        team, number = match.groups()
        try:
            status = self.authorize(team)
            if status != 200:
                return self.reply(status)
            epoch = self.epoch
            target = self.server.directory / f"{team}-{epoch}-{number}.blob"
            if self.command == "PUT":
                size = self.headers.get("Content-Length","")
                if not re.fullmatch("[0-9]{1,10}",size) or not int(size):
                    return self.reply(400)
                if int(size)>MAX_FILE:
                    return self.reply(413)
                if self.headers.get_content_type() != "application/octet-stream":
                    return self.reply(415)
                with tempfile.NamedTemporaryFile(dir=target.parent) as tmp:
                    left = int(size)
                    while left:
                        data = self.rfile.read(min(left,BLOCK))
                        if not data:
                            return self.reply(400)
                        tmp.write(data)
                        left -= len(data)
                    tmp.flush()
                    os.fsync(tmp.fileno())
                    # Recheck the live session before making a complete upload visible.
                    status = self.authorize(team)
                    if status != 200:
                        return self.reply(status)
                    if self.epoch != epoch:
                        return self.reply(409)
                    os.link(tmp.name,target)
                return self.reply(201)
            if self.command == "DELETE":
                target.unlink()
                return self.reply(204)
            fd = os.open(target,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
            with os.fdopen(fd,"rb") as src:
                info = os.fstat(fd)
                if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid()
                        or info.st_mode & 0o077 or not 0<info.st_size<=MAX_FILE):
                    return self.reply(404)
                self.send_response(200)
                self.send_header("Content-Type","application/octet-stream")
                self.send_header("Content-Disposition",f'attachment; filename="team-{team}-{number}.bin"')
                self.send_header("Content-Length",str(info.st_size))
                self.end_headers()
                with contextlib.suppress(OSError):
                    while data := src.read(BLOCK):
                        self.wfile.write(data)
        except FileExistsError:
            self.reply(409)
        except FileNotFoundError:
            self.reply(404)
        except (OSError,http.client.HTTPException,ValueError,KeyError,TypeError):
            self.reply(503)

    do_GET = do_PUT = do_DELETE = transfer


@contextlib.contextmanager
def objects(root, directory, backend):
    with Objects(str(root/"objects.sock"),Transfer) as server:
        server.directory = storage_directory(directory)
        server.backend = backend
        server.slots = threading.BoundedSemaphore(4)
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            thread.join()


def document(spec):
    schema=json.loads(spec)
    binary={"application/octet-stream":{"schema":{"type":"string","format":"binary"}}}
    ops={"parameters":[{"in":"path","name":key,"required":True,
                        "schema":{"type":"integer","minimum":1,"maximum":2147483647}} for key in ("team","id")]}
    for method,title,code in (("put","上传团队文件","201"),("get","下载团队文件","200"),("delete","删除团队文件","204")):
        success={"description":"成功"}
        op={"summary":title,"security":[{"session":[]}],"x-moraine-guards":["登录验证"] if method=="get" else ["登录验证","管理员验证"],
            "responses":{code:success,"default":{"description":"检查 HTTP 状态码"}}}
        if method=="put":
            op["requestBody"]={"required":True,"content":binary,"description":"1–16777216 字节，需提供 Content-Length"}
        if method=="get":
            success["content"]=binary
        ops[method]=op
    schema["paths"]["/objects/{team}/{id}"]=ops
    return json.dumps(schema,ensure_ascii=False,indent=2).encode()
