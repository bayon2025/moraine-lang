"""Real local HTTPS deployment with synthetic certificate authority and MySQL."""
import contextlib
import hashlib
import secrets
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import os
from pathlib import Path
import select
import shutil
import signal
import socket
import ssl
import subprocess
import tempfile
import time
import unittest

from moraine_web import ROOT, shop
from moraine_deploy import safe_metric
from test_mysql import fixture


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def certs(root):
    ca, ca_key = root/"ca.pem", root/"ca-key.pem"
    key, cert, csr = root/"key.pem", root/"cert.pem", root/"cert.csr"
    def run(*args):
        subprocess.run(["openssl",*args],check=True,capture_output=True,timeout=30)
    run("req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=Test-only Moraine CA",
        "-addext","basicConstraints=critical,CA:TRUE","-keyout",str(ca_key),"-out",str(ca))
    run("req","-newkey","rsa:2048","-nodes","-subj","/CN=localhost","-keyout",str(key),"-out",str(csr))
    ext=root/"ext.cnf"
    ext.write_text("subjectAltName=DNS:localhost\nbasicConstraints=critical,CA:FALSE\nextendedKeyUsage=serverAuth\n")
    run("x509","-req","-in",str(csr),"-CA",str(ca),"-CAkey",str(ca_key),"-CAcreateserial",
        "-out",str(cert),"-days","1","-extfile",str(ext))
    key.chmod(0o600)
    return ca,cert,key


def request(port, trust, method, path, token=None, data=None, host="localhost", extra=None):
    with socket.create_connection(("127.0.0.1",port),timeout=5) as raw:
        with trust.wrap_socket(raw,server_hostname=host) as sock:
            body=b"" if data is None else (data if isinstance(data,bytes) else json.dumps(data).encode())
            headers={"Host":host,"Connection":"close"}
            if token:headers["Authorization"]="Bearer "+token
            if data is not None:headers.update({"Content-Type":"application/json","Content-Length":str(len(body))})
            if extra:headers.update(extra)
            wire=f"{method} {path} HTTP/1.1\r\n"+"".join(f"{k}: {v}\r\n" for k,v in headers.items())+"\r\n"
            sock.sendall(wire.encode()+body)
            response=http.client.HTTPResponse(sock);response.begin()
            payload=response.read()
            try:value=json.loads(payload)
            except ValueError:value=None
            return response.status,value


@unittest.skipUnless(shutil.which("nginx") and shutil.which("openssl"), "nginx TLS and OpenSSL required")
class ProxyContractTests(unittest.TestCase):
    """Native loopback service + production TLS proxy, without claiming database coverage."""
    def test_metric_allowlist(self):
        good={"metric":"db_connect","count":1,"errors":0,"elapsed_us":42}
        self.assertTrue(safe_metric(good))
        for bad in ({**good,"metric":"private data"},{**good,"url":"/private"},
                    {**good,"errors":2},{**good,"count":True},{**good,"elapsed_us":-1},
                    {**good,"elapsed_us":1<<64},{**good,"count":0}):
            self.assertFalse(safe_metric(bad))

    def test_native_https_proxy(self):
        from moraine_web import build, server
        from moraine_deploy import TEMP_PATHS, nginx_config, verify_proxy, stop_group
        with tempfile.TemporaryDirectory(prefix="moraine-proxy-test-") as tmp:
            root=Path(tmp).resolve()
            ca,cert,key=certs(root)
            binary=build(root,"zh-web","server")
            trust=ssl.create_default_context(cafile=str(ca))
            port=free_port()
            with server(binary) as upstream:
                (root/"nginx.conf").write_text(nginx_config(port,upstream,"localhost"))
                for name in TEMP_PATHS:(root/name).mkdir(mode=0o700)
                options=[shutil.which("nginx"),"-p",str(root)+"/","-c",str(root/"nginx.conf")]
                checked=subprocess.run([*options,"-t"],capture_output=True,timeout=10)
                self.assertEqual(checked.returncode,0,checked.stderr.decode(errors="replace"))
                proxy=subprocess.Popen([*options,"-g","daemon off;"],cwd=root,
                    stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,start_new_session=True)
                try:
                    verify_proxy(proxy,port,"localhost",trust,lambda:False)
                    self.assertEqual(request(port,trust,"GET","/health"),(200,{"ok":True}))
                    payload={"姓名":"Linux 中文","年龄":25}
                    self.assertEqual(request(port,trust,"POST","/users/preview",data=payload),(200,payload))
                    self.assertEqual(request(port,trust,"GET","/health",extra={"Host":"wrong.invalid"})[0],421)
                    self.assertEqual(request(port,trust,"POST","/users/preview",data=b"x"*8193)[0],413)
                    with self.assertRaises(ssl.SSLCertVerificationError):
                        request(port,ssl.create_default_context(),"GET","/health")
                    with self.assertRaises(ssl.SSLCertVerificationError):
                        request(port,trust,"GET","/health",host="wrong.invalid")
                finally:
                    clean=stop_group(proxy,signal.SIGQUIT,7)
                    diagnostics=proxy.stderr.read().decode(errors="replace")
                    proxy.stderr.close()
                    self.assertTrue(clean,diagnostics)
                with self.assertRaises(OSError):
                    socket.create_connection(("127.0.0.1",port),timeout=.5)


@unittest.skipUnless(shutil.which("nginx") and shutil.which("openssl") and fixture.installed(),
                     "nginx TLS, OpenSSL and Oracle MySQL 8 required")
class DeploymentTests(unittest.TestCase):
    def args(self, project, config, cert, key, ca, port):
        return [ROOT/"moraine","web","serve","--project",project,"--config",config,
                "--cert",cert,"--key",key,"--ca",ca,"--port",str(port)]

    @contextlib.contextmanager
    def deployment(self, argv, port):
        with subprocess.Popen(argv,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True) as proc:
            try:
                self.assertTrue(select.select([proc.stdout],[],[],90)[0])
                line=proc.stdout.readline()
                if not line:
                    self.fail(proc.stderr.read().decode(errors="replace"))
                self.assertIn(b"HTTPS ready:",line)
                yield proc
            finally:
                if proc.poll() is None:proc.terminate()
                try:out,err=proc.communicate(timeout=20)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid,signal.SIGKILL);proc.communicate()
                    raise
                self.assertEqual(proc.returncode,0,err.decode(errors="replace"))
                self.logs=out
            with self.assertRaises(OSError):
                socket.create_connection(("127.0.0.1",port),timeout=.5)

    def test_office_console_and_files(self):
        import base64
        with tempfile.TemporaryDirectory() as tmp,shop("zh-office") as (binary,config,secret,db):
            self.assertEqual(db.query("SELECT HEX(CONVERT('研发组' USING utf8mb4))").strip(),
                             "研发组".encode().hex().upper().encode())
            ca,cert,key=certs(Path(tmp))
            port=free_port()
            trust=ssl.create_default_context(cafile=str(ca))
            reader=secrets.token_hex(32)
            other=secrets.token_hex(32)
            secret=secrets.token_hex(32)
            cfg=json.loads(config.read_text())
            del cfg["token"]
            cfg["accounts"]=[dict(id=i,role=role,token_sha256=hashlib.sha256(token.encode()).hexdigest())
                             for i,(role,token) in enumerate([("admin",secret),("reader",reader),("reader",other)],1)]
            config.write_text(json.dumps(cfg))
            storage=Path(tmp).resolve()/"storage"
            argv=self.args(binary.parent.parent,config,cert,key,ca,port)+["--console","--storage",storage]
            with self.deployment(argv,port):
                def req(*args):return request(port,trust,*args)
                self.assertEqual(req("GET","/")[0],200)
                self.assertEqual(req("GET","/ready")[0],200)
                status,spec=req("GET","/openapi.json")
                self.assertEqual(status,200)
                for path in ("/grant-audit","/grant-audit/{id}"):
                    self.assertIn("管理员验证",spec["paths"][path]["get"]["x-moraine-guards"])
                upload=spec["paths"]["/files"]["post"]
                self.assertIn("管理员验证",upload["x-moraine-guards"])
                self.assertEqual(upload["requestBody"]["content"]["application/json"]["schema"]["properties"]["payload"]["format"],"byte")
                self.assertEqual(req("GET","/files/4")[0],401)
                admin=req("POST","/auth/login",secret,{})[1]["token"]
                read=req("POST","/auth/login",reader,{})[1]["token"]
                self.assertEqual(req("POST","/teams",admin,dict(id=1,name="设计",seats=2))[0],201)
                outsider=req("POST","/auth/login",other,{})[1]["token"]
                self.assertEqual(req("POST","/teams",admin,dict(id=2,name="开发",seats=2))[0],201)
                grant=dict(id=2,team_id=1)
                self.assertEqual(req("POST","/grants",admin,dict(grant,id=99))[0],400)
                self.assertEqual(req("POST","/grants",admin,dict(grant,id=1))[0],403)
                self.assertEqual(req("POST","/grants",read,grant)[0],403)
                self.assertEqual(req("POST","/grants",admin,grant)[0],201)
                self.assertEqual(req("POST","/grants",admin,grant)[0],409)
                self.assertEqual(req("POST","/grants",admin,dict(id=3,team_id=2))[0],201)
                self.assertEqual(req("GET","/scope",read)[1]["id"],1)
                self.assertEqual(req("GET","/scope",outsider)[1]["id"],2)
                for path in ["/teams","/members","/members/team/1","/teams/members/1"]:
                    self.assertEqual(req("GET",path,outsider)[0],403,path)
                self.assertEqual(req("GET","/teams/members/1",read),(200,[]))
                self.assertEqual(req("GET","/grant-audit")[0],401)
                for path in ("/grant-audit","/grant-audit/2"):
                    self.assertEqual(req("GET",path,read)[0],403)
                self.assertEqual(req("GET","/grant-audit?offset=x",admin)[0],400)
                self.assertEqual(req("GET","/grants",read)[0],403)
                self.assertEqual([r["id"] for r in req("GET","/grants",admin)[1]],[2,3])
                member_audit_start=time.time()-5
                member=dict(id=10,team_id=1,name="林夏")
                self.assertEqual(req("POST","/members",admin,member)[0],201)
                self.assertEqual(req("POST","/members",admin,member)[0],409)
                self.assertEqual(req("GET","/scope",read)[1]["seats"],1)
                self.assertEqual(req("GET","/teams/members/1?offset=0",read),(200,[member]))
                self.assertEqual(req("GET","/teams/members/1?offset=20",read),(200,[]))
                self.assertEqual(req("GET","/teams/members/1?offset=x",read)[0],400)
                self.assertEqual(req("GET","/teams/members/1",outsider)[0],403)
                renamed=dict(member,name="夏林")
                self.assertEqual(req("PUT","/members/10",read,renamed)[0],403)
                self.assertEqual(req("PUT","/members/10",admin,dict(renamed,team_id=2))[0],409)
                self.assertEqual(req("PUT","/members/10",admin,renamed)[0],200)
                member=renamed
                self.assertEqual(req("GET","/teams/members/1",read),(200,[member]))
                self.assertEqual(req("GET","/scope",read)[1]["seats"],1)
                self.assertIn("/objects/{team}/{id}",spec["paths"])
                def binary_request(method,key,body=None,path="/objects/1/42"):
                    conn=http.client.HTTPSConnection("localhost",port,context=trust,timeout=15)
                    with contextlib.closing(conn):
                        conn.request(method,path,body,{"Authorization":"Bearer "+key,"Content-Type":"application/octet-stream"})
                        response=conn.getresponse()
                        return response.status,response.read()
                large=bytes(range(256))*65536
                self.assertEqual(binary_request("PUT",read,b"x")[0],403)
                self.assertEqual(binary_request("PUT",admin,b"x","/objects/9/42")[0],404)
                self.assertEqual(binary_request("PUT",admin,large)[0],201)
                self.assertEqual(binary_request("PUT",admin,b"other")[0],409)
                self.assertEqual(binary_request("GET",outsider)[0],403)
                self.assertEqual(req("GET","/scope/1",outsider)[0],403)
                # Binary transfers also issue internal authorization requests.
                time.sleep(1.05)  # start a fresh 64-request admission window
                extra=dict(id=3,team_id=1)
                self.assertEqual(req("POST","/grants",admin,extra)[0],201)
                self.assertEqual([g["team_id"] for g in req("GET","/scopes?offset=0",outsider)[1]],[1,2])
                self.assertEqual(req("GET","/scope/1",outsider)[1]["name"],"设计")
                self.assertEqual(req("GET","/scope/2",outsider)[1]["name"],"开发")
                self.assertEqual(req("GET","/teams/members/1",outsider),(200,[member]))
                self.assertEqual(binary_request("GET",outsider)[0],200)
                self.assertEqual(req("POST","/grants/revoke",outsider,extra)[0],403)
                self.assertEqual(req("POST","/grants/revoke",admin,extra)[0],200)
                self.assertEqual(req("POST","/grants/revoke",admin,extra)[0],409)
                self.assertEqual(req("GET","/scope/2",outsider)[0],200)
                self.assertEqual(binary_request("GET",outsider)[0],403)
                code,received=binary_request("GET",read)
                self.assertEqual(code,200)
                self.assertEqual(hashlib.sha256(received).digest(),hashlib.sha256(large).digest())
                self.assertEqual(binary_request("DELETE",read)[0],403)
                self.assertEqual(binary_request("PUT",admin,b"")[0],400)
                self.assertEqual(binary_request("GET",read,path="/objects/1/0")[0],404)
                self.assertEqual(binary_request("DELETE",admin)[0],204)
                self.assertEqual(binary_request("GET",read)[0],404)
                self.assertEqual(list(storage.iterdir()), [storage/".moraine-objects-v1"])
                time.sleep(1.05)
                payload=base64.b64encode(bytes(range(256))*3).decode()
                row=dict(id=4,team_id=1,filename="测试.bin",payload=payload)
                self.assertEqual(req("POST","/files",read,row)[0],403)
                for bad in [dict(payload="!bad"),dict(payload=payload+"AAAA"),dict(extra=1),dict(filename="")]:
                    self.assertEqual(req("POST","/files",admin,dict(row,**bad))[0],400)
                self.assertEqual(req("POST","/files",admin,dict(row,team_id=99))[0],409)
                self.assertEqual(req("POST","/files",admin,row)[0],201)
                self.assertEqual(req("POST","/files",admin,row)[0],409)
                self.assertEqual(req("GET","/files/4",outsider)[0],403)
                self.assertEqual(req("GET","/files/4",read),(200,row))
                self.assertEqual(req("DELETE","/files/4",read)[0],403)
                self.assertEqual(req("DELETE","/files/4",admin)[0],200)
                self.assertEqual(req("GET","/files/4",read)[0],404)
                self.assertEqual(binary_request("PUT",admin,b"old","/objects/2/1")[0],201)
                self.assertEqual(req("DELETE","/grants/3",admin)[0],200)
                self.assertEqual(req("GET","/scope",outsider)[0],403)
                self.assertEqual(db.query("SELECT actor,account_id,team_id FROM moraine_fixture.grant_audit ORDER BY id"),
                                 b"1\t2\t1\n1\t3\t2\n1\t3\t1\n1\t3\t-1\n1\t3\t0\n")
                self.assertEqual(binary_request("GET",outsider,None,"/objects/2/1")[0],403)
                status,history=req("GET","/grant-audit",admin)
                self.assertEqual(status,200)
                self.assertEqual([(r["actor"],r["account_id"],r["team_id"]) for r in history],
                                 [(1,3,0),(1,3,-1),(1,3,1),(1,3,2),(1,2,1)])
                ids=[int(r["id"]) for r in history]
                self.assertEqual(ids,sorted(set(ids),reverse=True))
                self.assertEqual(req("GET","/grant-audit/3?offset=1",admin),(200,history[1:4]))
                self.assertEqual(req("GET","/grant-audit?offset=20",admin),(200,[]))
                self.assertEqual(req("DELETE","/teams/2",admin)[0],200)
                self.assertEqual(req("POST","/teams",admin,dict(id=2,name="新团队",seats=1))[0],201)
                self.assertEqual(binary_request("GET",admin,path="/objects/2/1")[0],404)
                db.query("RENAME TABLE moraine_fixture.grant_audit TO moraine_fixture.offline_audit")
                self.assertEqual(req("POST","/grants",admin,dict(id=3,team_id=1))[0],503)
                self.assertEqual(req("GET","/scope",outsider)[0],403)
                self.assertEqual(req("DELETE","/grants/2",admin)[0],503)
                self.assertEqual(req("GET","/scope",read)[1]["id"],1)
                self.assertEqual(req("GET","/grant-audit",admin)[0],503)
                db.query("RENAME TABLE moraine_fixture.offline_audit TO moraine_fixture.grant_audit")
                self.assertEqual(req("GET","/grant-audit",admin),(200,history))
                self.assertEqual(req("POST","/grants",admin,dict(id=3,team_id=1))[0],201)
                self.assertEqual(req("GET","/scope",outsider)[1]["id"],1)
                self.assertEqual(req("POST","/grants",admin,dict(id=3,team_id=2))[0],201)
                self.assertEqual(req("DELETE","/grants/3",admin)[0],200)
                self.assertEqual(req("GET","/scopes",outsider),(200,[]))
                # Cross the page boundary and JS safe integer range in the isolated fixture.
                first=2**53+1
                values=",".join(f"({first+i},1,17,1)" for i in range(21))
                db.query("INSERT INTO moraine_fixture.grant_audit(id,actor,account_id,team_id) VALUES "+values)
                recent=req("GET","/grant-audit/17",admin)[1]
                older=req("GET","/grant-audit/17?offset=20",admin)[1]
                self.assertEqual((len(recent),len(older)),(20,1))
                self.assertEqual([r["id"] for r in recent+older],[str(first+i) for i in reversed(range(21))])
                # The complete member lifecycle: capacity, stale requests, rollback, and audit.
                time.sleep(1.05)
                for path,method in (("/member-audit","get"),("/member-audit/{id}","get"),("/members/move/{id}","post"),("/members/remove/{id}","post")):
                    self.assertIn("管理员验证",spec["paths"][path][method]["x-moraine-guards"])
                self.assertIn("/teams/files/{id}",spec["paths"])
                self.assertEqual(req("GET","/member-audit",read)[0],403)
                self.assertEqual(req("GET","/member-audit")[0],401)
                self.assertEqual(req("GET","/member-audit?offset=x",admin)[0],400)
                self.assertEqual(req("POST","/members/move/10",read,{"from":1,"to":2})[0],403)
                self.assertEqual(req("POST","/members/remove/10",read,{"from":1})[0],403)
                self.assertEqual(req("PUT","/members/10",admin,dict(member,id=99))[0],400)
                self.assertEqual(req("POST","/members/move/10",admin,{"from":1,"to":1})[0],400)
                def seats():
                    return db.query("SELECT id,seats FROM moraine_fixture.teams ORDER BY id")
                self.assertEqual(seats(),b"1\t1\n2\t1\n")
                self.assertEqual(req("POST","/members",admin,dict(id=11,team_id=2,name="满员模拟"))[0],201)
                self.assertEqual(req("POST","/members/move/10",admin,{"from":1,"to":2})[0],409)
                self.assertEqual(seats(),b"1\t1\n2\t0\n")
                self.assertEqual(req("POST","/members/remove/11",admin,{"from":2})[0],200)
                self.assertEqual(req("POST","/members/remove/11",admin,{"from":2})[0],409)
                self.assertEqual(seats(),b"1\t1\n2\t1\n")
                db.query("RENAME TABLE moraine_fixture.member_audit TO moraine_fixture.offline_members")
                self.assertEqual(req("POST","/members/move/10",admin,{"from":1,"to":2})[0],503)
                self.assertEqual(req("POST","/members/remove/10",admin,{"from":1})[0],503)
                self.assertEqual(req("PUT","/members/10",admin,dict(member,name="失败改名"))[0],503)
                self.assertEqual(req("POST","/members",admin,dict(id=12,team_id=2,name="失败添加"))[0],503)
                self.assertEqual(seats(),b"1\t1\n2\t1\n")
                self.assertEqual(req("GET","/teams/members/1",read),(200,[member]))
                self.assertEqual(req("GET","/teams/members/2",admin),(200,[]))
                db.query("RENAME TABLE moraine_fixture.offline_members TO moraine_fixture.member_audit")
                self.assertEqual(req("POST","/members/move/10",admin,{"from":1,"to":2})[0],200)
                self.assertEqual(req("POST","/members/move/10",admin,{"from":1,"to":2})[0],409)
                self.assertEqual(req("POST","/members/remove/10",admin,{"from":1})[0],409)
                self.assertEqual(seats(),b"1\t2\n2\t0\n")
                self.assertEqual(req("GET","/teams/members/1",read),(200,[]))
                self.assertEqual(req("GET","/teams/members/2",read)[0],403)
                self.assertEqual(req("GET","/teams/members/2",admin),(200,[dict(member,team_id=2)]))
                self.assertEqual(req("POST","/members/remove/10",admin,{"from":2})[0],200)
                self.assertEqual(seats(),b"1\t2\n2\t1\n")
                status,history=req("GET","/member-audit/10",admin)
                self.assertEqual(status,200)
                self.assertEqual([(x["actor"],x["member_id"],x["old_team"],x["new_team"]) for x in history],
                                 [(1,10,2,0),(1,10,1,2),(1,10,1,1),(1,10,0,1)])
                self.assertTrue(all(str(int(x["created_at_us"]))==x["created_at_us"] and member_audit_start<=int(x["created_at_us"])/1_000_000<=time.time()+5 for x in history))
                self.assertEqual(req("GET","/member-audit/10?offset=1",admin),(200,history[1:]))
                self.assertEqual(req("GET","/member-audit/10?offset=20",admin),(200,[]))
                # Two independent requests contend for the same last seat.
                time.sleep(1.05)
                from concurrent.futures import ThreadPoolExecutor
                for mid in (13,14):
                    self.assertEqual(req("POST","/members",admin,dict(id=mid,team_id=1,name="并发调动"))[0],201)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    outcomes=list(pool.map(lambda mid: req("POST","/members/move/"+str(mid),admin,{"from":1,"to":2})[0],(13,14)))
                self.assertEqual(outcomes.count(200),1,outcomes)
                self.assertIn(next(x for x in outcomes if x!=200),(409,503))
                self.assertEqual(seats(),b"1\t1\n2\t0\n")
                for mid,code in zip((13,14),outcomes):
                    self.assertEqual(req("POST","/members/remove/"+str(mid),admin,{"from":2 if code==200 else 1})[0],200)
                self.assertEqual(seats(),b"1\t2\n2\t1\n")
                # Native audit IDs beyond the JavaScript safe integer range, and a full second page.
                first=2**53+1
                values=",".join(f"({first+i},1,99,0,1)" for i in range(21))
                db.query("INSERT INTO moraine_fixture.member_audit(id,actor,member_id,old_team,new_team) VALUES "+values)
                recent=req("GET","/member-audit/99",admin)[1]
                older=req("GET","/member-audit/99?offset=20",admin)[1]
                self.assertEqual((len(recent),len(older)),(20,1))
                self.assertEqual([x["id"] for x in recent+older],[str(first+i) for i in reversed(range(21))])
                time.sleep(1.05)
                self.assertEqual(req("POST","/files",admin,row)[0],201)
                self.assertEqual(req("GET","/teams/files/1",read),(200,[{"id":4,"filename":"测试.bin"}]))
                self.assertEqual(req("GET","/teams/files/1",outsider)[0],403)
                self.assertEqual(req("GET","/teams/files/2",read)[0],403)
                self.assertEqual(req("GET","/teams/files/1?offset=x",read)[0],400)
                self.assertEqual(req("GET","/teams/files/1?offset=20",read),(200,[]))
                self.assertEqual(req("DELETE","/files/4",admin)[0],200)
                self.assertEqual(req("GET","/teams/files/1",read),(200,[]))
                self.assertEqual(req("POST","/auth/logout",admin,{})[0],200)
                self.assertEqual(req("POST","/files",admin,row)[0],401)
                self.assertEqual(binary_request("PUT",admin,b"expired")[0],401)
                self.assertEqual(len(list(storage.glob("*.blob"))),1)

    def test_export_without_sdk(self):
        from unittest.mock import patch
        from moraine_web import server, request as api_request
        with tempfile.TemporaryDirectory() as tmp,shop("zh-office",compile_project=False) as (binary,config,secret,db):
            target=Path(tmp)/"bundle"
            command=[ROOT/"moraine","web","export","--project",binary.parent.parent,"-o",target]
            subprocess.run(command,check=True)
            self.assertNotEqual(subprocess.run(command,capture_output=True).returncode,0)
            self.assertEqual({p.name for p in target.iterdir()},{"api","manifest.json","schema.sql","openapi.json"})
            for name,digest in json.loads((target/"manifest.json").read_text())["sha256"].items():
                self.assertEqual(hashlib.sha256((target/name).read_bytes()).hexdigest(),digest)
            shutil.rmtree(binary.parent.parent)
            with patch.dict(os.environ,{"PATH":""}),server(target/"api",config) as port:
                self.assertEqual(api_request(port,"GET","/ready")[0],200)
                token=api_request(port,"POST","/auth/login",secret,{})[1]["token"]
                self.assertEqual(api_request(port,"POST","/teams",token,dict(id=1,name="测试",seats=1))[0],201)

    def test_storage_directory(self):
        from moraine_storage import storage_directory
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp).resolve()
            unrelated = path / "1-1.blob"
            unrelated.write_bytes(b"unrelated")
            with self.assertRaises(ValueError):
                storage_directory(path)
            unrelated.unlink()
            storage_directory(path)
            unrelated.write_bytes(b"file")
            self.assertEqual(storage_directory(path), path)
            path.chmod(0o755)
            with self.assertRaises(ValueError):
                storage_directory(path)

    def test_tcp_tls_backend_and_deploy(self):
        from moraine_web import request as plain_request, server as plain_server
        from moraine_deploy import database_config
        with tempfile.TemporaryDirectory(prefix="mor-tls-backend-") as tmp,fixture.running() as db:
            root=Path(tmp).resolve()
            project=root/"api"
            def cli(*args,code=0,timeout=90):
                result=subprocess.run([ROOT/"moraine",*map(str,args)],capture_output=True,text=True,timeout=timeout)
                self.assertEqual(result.returncode,code,result.stderr)
                return result
            api_port=free_port()
            cli("new",project,"--template","zh-admin","--mysql-tls","--port",str(api_port))
            for filename in ("database.socket.example.json","database.tls.example.json"):
                example=json.loads((project/filename).read_text());self.assertEqual(example["password"],"");self.assertEqual(example["accounts"][0]["token_sha256"],"")
            manifest=json.loads((project/"moraine.json").read_text())
            self.assertIn("db.mysql.tls",manifest["capabilities"])
            cli("project","check","--project",project,"--locked")
            binary=Path(cli("project","build","--project",project,"--locked").stdout.strip())
            db.query("USE moraine_fixture;\n"+(project/"schema.sql").read_text())
            token=secrets.token_hex(32);reader=secrets.token_hex(32)
            accounts=[dict(id=1,role="admin",token_sha256=hashlib.sha256(token.encode()).hexdigest()),
                      dict(id=2,role="reader",token_sha256=hashlib.sha256(reader.encode()).hexdigest())]
            config=root/"db.json";config.touch(mode=0o600)
            creds=dict(user="moraine_fixture",password="fixture-pass-92",schema="moraine_fixture",accounts=accounts)
            config.write_text(json.dumps(dict(creds,socket=str(db.sock))))
            self.assertEqual(json.loads(cli("web","check-config","--project",project,"--config",config,"--mysql-tls").stdout)["transport"],"socket")
            cli("web","check-config","--project",project,"--config",config,code=1)
            # SAME source and locked native binary works with socket locally.
            with plain_server(binary,config) as port:
                self.assertEqual(plain_request(port,"GET","/ready"),(200,{"ok":True}))
                session=plain_request(port,"POST","/auth/login",token,{})[1]["token"]
                self.assertEqual(plain_request(port,"POST","/teams",session,dict(id=1,name="本地团队",seats=3))[0],201)
            # Start a NEW TCP listener only on the dedicated fixture after creating
            # an SSL-required and schema-scoped account. No configured MySQL is touched.
            db.query("CREATE USER 'moraine_fixture'@'127.0.0.1' IDENTIFIED BY 'fixture-pass-92' REQUIRE SSL; GRANT SELECT,INSERT,UPDATE,DELETE ON moraine_fixture.* TO 'moraine_fixture'@'127.0.0.1';")
            db.stop()
            db_tls=root/"mysql-cert";db_tls.mkdir()
            db_ca,db_cert,db_key=certs(db_tls)
            db_port=free_port()
            opts=[x for x in db.options() if x!="--skip-networking"]
            argv=[db.server,*opts,"--bind-address=127.0.0.1",f"--port={db_port}","--skip-name-resolve",
                  "--require-secure-transport=ON",f"--socket={db.sock}",f"--pid-file={db.pidfile}",
                  f"--ssl-ca={db_ca}",f"--ssl-cert={db_cert}",f"--ssl-key={db_key}",
                  "--secure-file-priv=NULL","--local-infile=OFF","--innodb-buffer-pool-size=32M",
                  f"--log-error={db.root}/tls-backend.log"]
            def start_tls():
                db.proc=subprocess.Popen(argv,cwd=db.root,env=db.env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                until=time.monotonic()+40
                while time.monotonic()<until:
                    if db.proc.poll() is not None:self.fail("isolated TLS MySQL exited")
                    try:ready=db.query("SELECT @@port,@@bind_address,@@require_secure_transport")
                    except (OSError,RuntimeError,subprocess.TimeoutExpired):time.sleep(.1);continue
                    self.assertEqual(ready,f"{db_port}\t127.0.0.1\t1\n".encode())
                    return
                self.fail("isolated TLS MySQL did not start")
            start_tls()
            good=dict(creds,host="localhost",port=db_port,ca=str(db_ca))
            config.write_text(json.dumps(good))
            report=cli("web","check-config","--project",project,"--config",config,"--mysql-tls").stdout
            self.assertEqual(json.loads(report)["transport"],"tcp-tls")
            self.assertNotIn(creds["password"],report)
            self.assertNotIn(token,report)
            inside_config=project/"private-db.json";inside_config.touch(mode=0o600);inside_config.write_text(json.dumps(good))
            self.assertIn("outside the project",cli("web","check-config","--project",project,"--config",inside_config,"--mysql-tls",code=1).stderr)
            inside_config.unlink()
            for invalid in (dict(good,socket=str(db.sock)),dict(good,port=True),dict(good,ca="relative.pem"),
                            dict(good,accounts=[dict(accounts[0],token_sha256="")]),
                            dict(good,accounts=[accounts[0],accounts[0]])):
                with self.assertRaises(ValueError):database_config(json.dumps(invalid).encode(),manifest["capabilities"],True)
            invalid=dict(good,socket=str(db.sock))
            config.write_text(json.dumps(invalid))
            rejected=subprocess.run([binary,config],capture_output=True,timeout=10)
            self.assertEqual(rejected.returncode,3)
            self.assertFalse(rejected.stdout)
            config.write_text(json.dumps(good))
            # Deployment proxy uses a separate TLS certificate and snapshots DB CA.
            https_dir=root/"https-cert";https_dir.mkdir()
            ca,cert,key=certs(https_dir)
            port=free_port();trust=ssl.create_default_context(cafile=str(ca))
            cmd=self.args(project,config,cert,key,ca,port)+["--mysql-tls"]
            original=config.read_bytes()
            with self.deployment(cmd,port):
                self.assertEqual(request(port,trust,"GET","/ready"),(200,{"ok":True}))
                session=request(port,trust,"POST","/auth/login",token,{})[1]["token"]
                read_session=request(port,trust,"POST","/auth/login",reader,{})[1]["token"]
                self.assertEqual(request(port,trust,"POST","/teams",read_session,dict(id=2,name="禁止",seats=3))[0],403)
                self.assertEqual(request(port,trust,"POST","/teams",session,dict(id=2,name="线上TLS团队",seats=4))[0],201)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    results=list(pool.map(lambda _:request(port,trust,"GET","/teams",session),range(2)))
                for status,body in results:
                    self.assertEqual(status,200)
                    self.assertEqual([row["id"] for row in body["items"]],[1,2])
                self.assertEqual(db.query("SELECT COUNT(*) FROM moraine_fixture.teams"),b"2\n")
                db.stop()
                self.assertEqual(request(port,trust,"GET","/ready")[0],503)
                self.assertEqual(request(port,trust,"GET","/health")[0],200)
                start_tls()
                self.assertEqual(request(port,trust,"GET","/ready")[0],200)
                self.assertEqual(request(port,trust,"GET","/teams",session)[0],200)
            self.assertEqual(config.read_bytes(),original)
            # Correct CA with wrong identity, or wrong CA with correct identity:
            # never mark a failed database deployment ready or bind the proxy.
            for bad in (dict(good,host="127.0.0.1"),dict(good,ca=str(ca))):
                config.write_text(json.dumps(bad))
                port=free_port()
                failed=subprocess.run(self.args(project,config,cert,key,ca,port)+["--mysql-tls"],capture_output=True,text=True,timeout=90)
                self.assertNotEqual(failed.returncode,0)
                self.assertIn("database TLS readiness failed",failed.stderr)
                self.assertNotIn("HTTPS ready:",failed.stdout)
                self.assertNotIn(creds["password"],failed.stderr+failed.stdout)
                with self.assertRaises(OSError):socket.create_connection(("127.0.0.1",port),timeout=.5)
            # Explicit TLS capability must not allow a DB-initialized parent to fork.
            # A TLS pool deliberately opened and closed before admission still marks
            # that process and causes /ready to reject worker dispatch.
            config.write_text(json.dumps(good))
            unsafe=root/"parent-guard"
            shutil.copytree(project,unsafe)
            source=unsafe/"main.zh";text=source.read_text()
            marker="                成功 凭据\n                    设 只读权限"
            replacement="""                成功 凭据
                    匹配 建池(内容)
                        成功 父池
                            若 父池 <= 0
                                返回 20
                            常量 父关闭 = 数据库.关闭连接池(父池)
                            若 父关闭 != 0
                                返回 21
                        失败 原因
                            返回 22
                    设 只读权限"""
            self.assertEqual(text.count(marker),1);source.write_text(text.replace(marker,replacement))
            cli("zh","prepare","--project",unsafe,"--locked",source)
            guarded=Path(cli("project","build","--project",unsafe,"--locked").stdout.strip())
            with plain_server(guarded,config) as port:
                self.assertEqual(plain_request(port,"GET","/health")[0],200)
                self.assertEqual(plain_request(port,"GET","/ready")[0],503)
            # Exported native code runs against real TLS with no SDK/project checkout or PATH.
            from unittest.mock import patch
            delivery=root/"delivery";cli("web","export","--project",project,"-o",delivery,"--deploy-guide")
            exposed=json.loads((delivery/"manifest.json").read_text())
            self.assertEqual(exposed["database_transports"],["socket","tcp-tls"])
            for file in delivery.iterdir():
                if file.name=="manifest.json":continue
                self.assertEqual(hashlib.sha256(file.read_bytes()).hexdigest(),exposed["sha256"][file.name])
            unit=(delivery/"moraine-api.service.example").read_text();nginx=(delivery/"nginx-moraine-api.conf.example").read_text()
            self.assertIn("User=moraine-api",unit);self.assertIn("NoNewPrivileges=true",unit);self.assertIn("127.0.0.1:"+str(api_port),nginx)
            self.assertIn("api.example.invalid",nginx);self.assertIn("proxy_pass_request_headers off",nginx)
            self.assertNotIn(creds["password"],(delivery/"database.tls.example.json").read_text())
            self.assertNotIn(creds["password"],(delivery/"manifest.json").read_text())
            shutil.rmtree(project)
            nginx_bin=shutil.which("nginx")
            with patch.dict(os.environ,{"PATH":"","MORAINE_WORKER_REUSE":"1"}),plain_server(delivery/"api",config) as port:
                self.assertEqual(port,api_port)
                self.assertEqual(plain_request(port,"GET","/ready")[0],200)
                session=plain_request(port,"POST","/auth/login",token,{})[1]["token"]
                for _ in range(4):
                    self.assertEqual(plain_request(port,"GET","/teams",session)[0],200)
                # Exercise the exported nginx template, on a disposable loopback
                # port with generated test certs instead of its public example.
                from moraine_deploy import TEMP_PATHS, verify_proxy, stop_group
                prefix=root/"export-proxy";prefix.mkdir()
                for item in TEMP_PATHS:(prefix/item).mkdir(mode=0o700)
                ingress=free_port()
                template=nginx.replace("listen 443 ssl;",f"listen 127.0.0.1:{ingress} ssl;").replace("api.example.invalid","localhost").replace("/etc/ssl/moraine-api/fullchain.pem",str(cert)).replace("/etc/ssl/moraine-api/privkey.pem",str(key))
                dirs="\n".join(f"{item if item!='body' else 'client_body'}_temp_path {item};" for item in TEMP_PATHS)
                (prefix/"nginx.conf").write_text("pid nginx.pid;\nerror_log /dev/null crit;\nevents {worker_connections 64;}\nhttp {\n"+dirs+"\n"+template+"\n}\n")
                opts=[nginx_bin,"-p",str(prefix)+"/","-c",str(prefix/"nginx.conf")]
                checked=subprocess.run([*opts,"-t"],capture_output=True,timeout=10)
                self.assertEqual(checked.returncode,0,checked.stderr.decode(errors="replace"))
                proxy=subprocess.Popen([*opts,"-g","daemon off;"],cwd=prefix,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
                try:
                    verify_proxy(proxy,ingress,"localhost",trust,lambda:False)
                    self.assertEqual(request(ingress,trust,"GET","/ready")[0],200)
                    self.assertEqual(request(ingress,trust,"GET","/teams",session)[0],200)
                finally:self.assertTrue(stop_group(proxy,signal.SIGQUIT,10))

    def test_real_https_admin(self):
        with tempfile.TemporaryDirectory() as tmp,shop("zh-admin") as (binary,config,secret,db):
            ca,cert,key=certs(Path(tmp))
            port=free_port()
            trust=ssl.create_default_context(cafile=str(ca))
            data=json.loads(config.read_text())
            data.pop("token")
            secret=secrets.token_hex(32);reader=secrets.token_hex(32)
            digest=hashlib.sha256(secret.encode("ascii")).hexdigest()
            config.write_text(json.dumps(dict(data,accounts=[
                dict(id=1,role="admin",token_sha256=digest),
                dict(id=2,role="reader",token_sha256=hashlib.sha256(reader.encode("ascii")).hexdigest())])))
            argv=self.args(binary.parent.parent,config,cert,key,ca,port)
            original=config.read_bytes()
            self.assertNotIn(secret.encode(),original)
            with self.deployment(argv,port):
                self.assertEqual(request(port,trust,"GET","/health"),(200,{"ok":True}))
                self.assertEqual(request(port,trust,"GET","/ready"),(200,{"ok":True}))
                with self.assertRaises(ssl.SSLCertVerificationError):
                    request(port,ssl.create_default_context(),"GET","/health")
                with self.assertRaises(ssl.SSLCertVerificationError):
                    request(port,trust,"GET","/health",host="different.invalid")
                self.assertEqual(request(port,trust,"POST","/auth/login",digest,{})[0],401)
                self.assertEqual(request(port,trust,"POST","/auth/login",secret,{})[0],200)
                read_session=request(port,trust,"POST","/auth/login",reader,{})[1]["token"]
                self.assertEqual(request(port,trust,"POST","/teams",read_session,dict(id=1,name="禁止",seats=1))[0],403)
                session=request(port,trust,"POST","/auth/login",secret,{})[1]["token"]
                self.assertEqual(request(port,trust,"GET","/teams",secret)[0],401)
                self.assertEqual(request(port,trust,"GET","/teams",hashlib.sha256(session.encode("ascii")).hexdigest())[0],401)
                self.assertEqual(request(port,trust,"GET","/teams",extra={"X-Forwarded-User":"admin",
                    "X-Forwarded-Proto":"https","Forwarded":"for=1.2.3.4;proto=https"})[0],401)
                self.assertEqual(request(port,trust,"GET","/health",extra={"Host":"unknown.invalid"})[0],421)
                self.assertEqual(request(port,trust,"POST","/teams",session,b"x"*8193)[0],413)
                # Duplicate authorization and chunked framing must not become an
                # authenticated request after the proxy normalizes headers.
                for wire in (
                    f"GET /teams HTTP/1.1\r\nHost: localhost\r\nAuthorization: Bearer {session}\r\nAuthorization: Bearer bogus\r\nConnection: close\r\n\r\n",
                    "POST /auth/login HTTP/1.1\r\nHost: localhost\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n2\r\n{}\r\n0\r\n\r\n"):
                    with socket.create_connection(("127.0.0.1",port),timeout=3) as raw:
                        with trust.wrap_socket(raw,server_hostname="localhost") as sock:
                            sock.sendall(wire.encode())
                            response=http.client.HTTPResponse(sock);response.begin()
                            self.assertEqual(response.status,400)
                            response.read()
                team={"id":1,"name":"HTTPS测试","seats":2}
                self.assertEqual(request(port,trust,"POST","/teams",session,team)[0],201)
                self.assertEqual(request(port,trust,"GET","/teams",session)[1]["items"],[team])
                lockargs=[str(db.mysql),"--no-defaults","--protocol=SOCKET",f"--socket={db.sock}",
                    "--user=root","--skip-password","--batch","--raw","--skip-column-names","--unbuffered"]
                with subprocess.Popen(lockargs,cwd=db.root,env=db.env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE,text=True) as lock:
                    try:
                        lock.stdin.write("LOCK TABLES moraine_fixture.teams WRITE; SELECT 'locked';\n");lock.stdin.flush()
                        self.assertTrue(select.select([lock.stdout],[],[],3)[0])
                        self.assertEqual(lock.stdout.readline().strip(),"locked")
                        with ThreadPoolExecutor(max_workers=2) as pool:
                            reads=[pool.submit(request,port,trust,"GET","/teams",session) for _ in range(2)]
                            try:
                                until=time.monotonic()+1.2
                                while time.monotonic()<until:
                                    count=db.query("SELECT COUNT(*) FROM information_schema.processlist WHERE USER='moraine_fixture' AND STATE LIKE '%lock%';")
                                    if count==b"2\n":break
                                    time.sleep(.02)
                                self.assertEqual(count,b"2\n")
                                self.assertEqual(request(port,trust,"GET","/health")[0],200)
                                self.assertEqual(request(port,trust,"GET","/ready")[0],503)
                                self.assertEqual(request(port,trust,"POST","/teams",session,dict(team,id=2))[0],503)
                            finally:
                                lock.stdin.write("UNLOCK TABLES;\n");lock.stdin.flush()
                            self.assertTrue(all(f.result(timeout=6)[0]==200 for f in reads))
                    finally:
                        lock.stdin.close();lock.wait(timeout=5)
                db.stop()
                self.assertEqual(request(port,trust,"GET","/health")[0],200)
                self.assertEqual(request(port,trust,"GET","/ready")[0],503)
                self.assertEqual(request(port,trust,"POST","/teams",session,dict(team,id=3))[0],503)
                db.start()
                self.assertEqual(request(port,trust,"GET","/ready")[0],200)
                self.assertEqual(request(port,trust,"GET","/teams",session)[1]["total"],1)
                self.assertEqual(request(port,trust,"POST","/auth/logout",session,{})[0],200)
                self.assertEqual(request(port,trust,"GET","/teams",session)[0],401)
            self.assertEqual(config.read_bytes(),original)
            self.assertNotIn(secret.encode(),self.logs)
            self.assertNotIn(reader.encode(),self.logs)
            self.assertNotIn(digest.encode(),self.logs)
            self.assertNotIn(session.encode(),self.logs)
            self.assertNotIn(b"/teams",self.logs)
            self.assertEqual(db.query("SELECT COUNT(*) FROM information_schema.processlist WHERE USER='moraine_fixture';"),b"0\n")

    def test_reject_unsafe_key_and_bind_conflict(self):
        with tempfile.TemporaryDirectory() as tmp,shop("zh-admin") as (binary,config,secret,db):
            ca,cert,key=certs(Path(tmp))
            port=free_port()
            argv=self.args(binary.parent.parent,config,cert,key,ca,port)
            key.chmod(0o644)
            proc=subprocess.run(argv,capture_output=True,timeout=30)
            self.assertEqual(proc.returncode,1)
            self.assertIn(b"permissions",proc.stderr)
            key.chmod(0o600)
            with socket.socket() as conflict:
                conflict.bind(("127.0.0.1",port));conflict.listen(1)
                proc=subprocess.run(argv,capture_output=True,timeout=30)
                self.assertEqual(proc.returncode,1)
                self.assertNotIn(b"HTTPS ready",proc.stdout)
            other_key=Path(tmp)/"ca-key.pem"
            other_key.chmod(0o600)
            proc=subprocess.run([*argv,"--key",other_key],capture_output=True,timeout=30)
            self.assertEqual(proc.returncode,1)
            self.assertIn(b"invalid TLS certificate",proc.stderr)
            proc=subprocess.run([*argv,"--ca",cert],capture_output=True,timeout=90)
            self.assertEqual(proc.returncode,1)
            self.assertIn(b"hostname verification failed",proc.stderr)
            proc=subprocess.run([*argv,"--hostname","wrong.invalid"],capture_output=True,timeout=60)
            self.assertEqual(proc.returncode,1)
            self.assertIn(b"hostname verification failed",proc.stderr)
            with self.assertRaises(OSError):
                socket.create_connection(("127.0.0.1",port),timeout=.5)


    def test_backend_crash_reaps_owned_worker(self):
        with tempfile.TemporaryDirectory() as tmp,shop("zh-admin") as (binary,config,secret,db):
            ca,cert,key=certs(Path(tmp));port=free_port()
            trust=ssl.create_default_context(cafile=str(ca))
            argv=self.args(binary.parent.parent,config,cert,key,ca,port)
            with subprocess.Popen(argv,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True) as proc:
                try:
                    self.assertTrue(select.select([proc.stdout],[],[],90)[0])
                    self.assertIn(b"HTTPS ready",proc.stdout.readline())
                    token=request(port,trust,"POST","/auth/login",secret,{})[1]["token"]
                    rows=subprocess.check_output(["ps","-axo","pid=,ppid=,command="],text=True).splitlines()
                    native=[int(row.split(None,2)[0]) for row in rows if len(row.split(None,2))==3
                            and int(row.split(None,2)[1])==proc.pid and str(binary) in row.split(None,2)[2]]
                    self.assertEqual(len(native),1)
                    lockargs=[str(db.mysql),"--no-defaults","--protocol=SOCKET",f"--socket={db.sock}",
                        "--user=root","--skip-password","--batch","--raw","--skip-column-names","--unbuffered"]
                    with subprocess.Popen(lockargs,cwd=db.root,env=db.env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                          stderr=subprocess.PIPE,text=True) as lock:
                        try:
                            lock.stdin.write("LOCK TABLES moraine_fixture.teams WRITE; SELECT 'locked';\n");lock.stdin.flush()
                            self.assertTrue(select.select([lock.stdout],[],[],3)[0])
                            self.assertEqual(lock.stdout.readline().strip(),"locked")
                            with ThreadPoolExecutor(max_workers=1) as pool:
                                work=pool.submit(request,port,trust,"POST","/teams",token,dict(id=1,name="不重试",seats=1))
                                until=time.monotonic()+1.2
                                while time.monotonic()<until:
                                    count=db.query("SELECT COUNT(*) FROM information_schema.processlist WHERE USER='moraine_fixture' AND STATE LIKE '%lock%';")
                                    if count==b"1\n":break
                                    time.sleep(.02)
                                self.assertEqual(count,b"1\n")
                                rows=subprocess.check_output(["ps","-axo","pid=,ppid="],text=True).splitlines()
                                children=[int(row.split()[0]) for row in rows if len(row.split())==2 and int(row.split()[1])==native[0]]
                                self.assertEqual(len(children),1)
                                os.kill(native[0],signal.SIGKILL)
                                out,err=proc.communicate(timeout=20)
                                self.assertEqual(proc.returncode,1)
                                self.assertIn(b"deployment process exited unexpectedly",err)
                                self.assertNotIn(token.encode(),out+err)
                                # The orphaned native worker cannot remain alive,
                                # even though a query already accepted by MySQL
                                # may finish independently of its connection.
                                for child in children:
                                    state=subprocess.run(["ps","-p",str(child),"-o","stat="],capture_output=True,text=True).stdout.strip()
                                    self.assertTrue(not state or state.startswith("Z"),state)
                                try:result=work.result(timeout=10)
                                except (OSError,http.client.HTTPException):pass
                                else:self.assertGreaterEqual(result[0],500)
                        finally:
                            lock.stdin.close();lock.wait(timeout=5)
                    deadline=time.monotonic()+3
                    while time.monotonic()<deadline and db.query("SELECT COUNT(*) FROM information_schema.processlist WHERE USER='moraine_fixture';")!=b"0\n":time.sleep(.05)
                    self.assertEqual(db.query("SELECT COUNT(*) FROM information_schema.processlist WHERE USER='moraine_fixture';"),b"0\n")
                    # A lost connection during an already submitted write has
                    # an ambiguous commit result. Never assert rollback.
                    self.assertIn(db.query("SELECT COUNT(*) FROM moraine_fixture.teams;"),(b"0\n",b"1\n"))
                    with self.assertRaises(OSError):socket.create_connection(("127.0.0.1",port),timeout=.5)
                finally:
                    if proc.poll() is None:
                        proc.terminate()
                        proc.communicate(timeout=20)
