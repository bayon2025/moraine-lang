"""Real isolated HTTPS SDK installation, update, rollback and negative trust cases."""
import contextlib
import http.server
import hashlib
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import moraine_release as release
import moraine_sdk as sdk
from moraine_registry import public_der, openssl

ROOT=Path(__file__).resolve().parents[1]
CLI=ROOT/"moraine"

class HistoricalSDKTests(unittest.TestCase):
    def test_receipt_inventories(self):
        # Fingerprints of sorted REQUIRED paths from the corresponding release
        # sources. Adding a new requirement must never change these inventories.
        inventories={
            "0.101.0":"db5a91a9e9bfd57e98824550901e1e153a851f19607c5da5c059362d8ddf3bbd",
            "0.102.0":"f06b18f0241e4ba1dcab6d95116394092693fbe2f01dfe8b9f7fe6dd24ce62c6",
            "0.120.0":"349953aadfccb02a25b0bf051547a7834eda894d8fbc8922dafa33af91196271",
            "0.122.0":"71ea44945a7580f0458e9b3794438c91df6c630cb6c521873d2b3f11ae3b9dee",
            "0.123.0":"8de283da60944a2ee7639f512b23eb9e691f531d94aefed472ae62a77a7feb32",
            "0.125.0":"025c2f42a6268317c579f5892dfa6b659d1b6c78f8793da4b5e618f28ec0d0ae",
            "0.127.0":"caf7b8db466129a3dea9d9a5fa3d955a4b66f307514bf0ea2be65774a2e0124a",
            "0.129.0":"a594bdf8ac9ef925adb88bcb420f84b2f00cde8331bd9e93c931f2313be2cda6",
        }
        for version,expected in inventories.items():
            with self.subTest(version=version):
                paths=sorted(sdk.receipt_required(version))
                self.assertEqual(release.sha(release.canonical_json(paths)),expected)
        self.assertEqual(sdk.receipt_required("0.121.0"),sdk.receipt_required("0.120.0"))
        self.assertEqual(sdk.receipt_required("0.128.0"),sdk.receipt_required("0.129.0"))

    def test_rollback_across_inventory_change(self):
        # Exercise receipts and selection without bundling old executables.
        with tempfile.TemporaryDirectory() as tmp, patch.object(sdk,"selftest"), patch.object(sdk,"requirements"):
            root=Path(tmp).resolve()
            for version in ("0.120.0","0.129.0"):
                files={path:b"fixture" for path in sdk.receipt_required(version)}
                checksum=release.sha(release.canonical_json(release.manifest_for(version,files)))
                state=sdk.read_state(root)
                new=state or {"format":2,"seen":{},"versions":{}}
                new["seen"][version]=checksum
                sdk.activate(root,state,new,version,checksum,files)
            sdk.status(root,verify=True)
            old=root/"versions"/"0.120.0"/"moraine_dev.py"
            old.write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError,"digest mismatch"):
                sdk.rollback(root,None)
            self.assertEqual(sdk.active(root,sdk.read_state(root)),"0.129.0")
            old.write_bytes(b"fixture")
            sdk.rollback(root,None)
            self.assertEqual(sdk.active(root,sdk.read_state(root)),"0.120.0")

@unittest.skipUnless(shutil.which("openssl"),"OpenSSL Ed25519 required")
class SignedSDKTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work=tempfile.TemporaryDirectory(prefix="moraine-online-sdk-test-")
        cls.addClassCleanup(work.cleanup);cls.work=Path(work.name).resolve()
        cls.bootstrap=cls.work/"bootstrap.pyz"
        release.build_bootstrap(cls.bootstrap)
        second=cls.work/"repeat.pyz";release.build_bootstrap(second)
        if cls.bootstrap.read_bytes()!=second.read_bytes():raise AssertionError("bootstrap bytes differ")
        cls.key=cls.work/"sign.pem";cls.pub=cls.work/"public.pem"
        subprocess.run(["openssl","genpkey","-algorithm","Ed25519","-out",cls.key],check=True,capture_output=True)
        cls.key.chmod(0o600)
        subprocess.run(["openssl","pkey","-in",cls.key,"-pubout","-out",cls.pub],check=True,capture_output=True)
        cls.fp=release.sha(public_der(cls.pub))
        cls.tls_key=cls.work/"tls-key.pem";cls.cert=cls.work/"tls-cert.pem"
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-keyout",cls.tls_key,"-out",cls.cert,
            "-days","2","-subj","/CN=synthetic-loopback","-addext","subjectAltName=IP:127.0.0.1"],
            check=True,capture_output=True)
        cls.host=sdk.host_platform()
        cls.one=cls.work/"one.tar.gz";summary=release.build_release(cls.one,ROOT)
        cls.v1=summary["version"]
        version=cls.v1.split(".")
        cls.v2=".".join([*version[:-1],str(int(version[-1])+1)])
        cls.v3=".".join([*version[:-1],str(int(version[-1])+2)])
        source=cls.work/"source";source.mkdir()
        for name in release.ALLOWED:
            if (ROOT/name).is_file():
                dest=source/name;dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes(release.read_file(ROOT,name,release.MAX_FILE))
        (source/"moraine_version.py").write_text(f'VERSION = "{cls.v2}"\nSDK_FORMAT = 1\nSTABILITY = "preview"\n')
        cls.two=cls.work/"two.tar.gz";release.build_release(cls.two,source)
        (source/"moraine_version.py").write_text(f'VERSION = "{cls.v3}"\nSDK_FORMAT = 1\nSTABILITY = "preview"\n')
        (source/"examples/chinese/sum.zh").write_text("函数 主() 返回 整数\n    输出 1\n    返回 0\n")
        cls.bad=cls.work/"bad.tar.gz";release.build_release(cls.bad,source)
        cls.r1=cls.work/"r1";cls.r2=cls.work/"r2";cls.r3=cls.work/"r3"
        expires=int(time.time())+3600
        for seq,out,archives in [(1,cls.r1,[cls.one]),(2,cls.r2,[cls.one,cls.two]),(3,cls.r3,[cls.one,cls.two,cls.bad])]:
            subprocess.run([CLI,"release","sign-sdk","--sequence",str(seq),"--expires",str(expires),
                            "--platform",cls.host,"--private-key",cls.key,"--output",out,*archives],
                            check=True,capture_output=True,timeout=90)
        cls.conflict=cls.work/"conflict"
        sdk.sign_index([cls.one], [cls.host], 2,expires,cls.key,cls.conflict)
        # An authorized publisher can intentionally withdraw a version from a
        # newer index, but installed/historically observed bytes stay pinned.
        cls.other=cls.work/"other"
        sdk.sign_index([cls.one], [next(p for p in sdk.PLATFORMS if p!=cls.host)], 2,expires,cls.key,cls.other)
        # A validly signed index must still not replace an observed version's bytes.
        (source/"moraine_version.py").write_text(f'VERSION = "{cls.v2}"\nSDK_FORMAT = 1\nSTABILITY = "preview"\n')
        (source/"README.md").write_text("replacement bytes for same version")
        changed=cls.work/"replacement.tar.gz";release.build_release(changed,source)
        cls.replacement=cls.work/"replacement"
        sdk.sign_index([cls.one,changed],[cls.host],3,expires,cls.key,cls.replacement)
        cls.expired=cls.work/"expired";shutil.copytree(cls.r1,cls.expired)
        data=json.loads((cls.expired/sdk.INDEX).read_bytes());data["expires"]=int(time.time())-1
        raw=release.canonical_json(data);(cls.expired/sdk.INDEX).write_bytes(raw)
        (cls.expired/sdk.SIGNATURE).write_bytes(openssl("pkeyutl","-sign","-inkey",cls.key,"-rawin","-in",cls.expired/sdk.INDEX))

    def setUp(self):
        self.work2=tempfile.TemporaryDirectory(prefix="moraine-sdk-install-test-")
        self.addCleanup(self.work2.cleanup);self.local=Path(self.work2.name).resolve()
        self.root=self.local/"SDK with space"

    def cmd(self,*args,code=0):
        got=subprocess.run([sys.executable,self.bootstrap,*args],cwd=self.local,capture_output=True,text=True,timeout=180)
        self.assertEqual(got.returncode,code,got.stderr)
        self.assertNotIn("Traceback",got.stderr)
        return got.stdout if code==0 else got.stderr

    @contextlib.contextmanager
    def server(self,repo,mutate=None):
        requests=[]
        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version="HTTP/1.1"
            def log_message(self,*args):pass
            def do_GET(self):
                requests.append(self.path)
                name=self.path.removeprefix("/sdk/")
                if "/" in name or self.path!="/sdk/"+name or not (repo/name).is_file():
                    self.send_error(404);return
                data=(repo/name).read_bytes()
                status=200;headers=[("Content-Length",str(len(data))),("Connection","close")]
                if mutate:status,headers,data=mutate(name,status,headers,data)
                try:
                    self.send_response(status)
                    for key,value in headers:self.send_header(key,value)
                    self.end_headers();self.wfile.write(data)
                except (OSError,ssl.SSLError):pass
                self.close_connection=True
        server=http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler);server.daemon_threads=True
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.load_cert_chain(str(self.cert),str(self.tls_key))
        server.socket=context.wrap_socket(server.socket,server_side=True)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:yield f"https://127.0.0.1:{server.server_port}/sdk",requests
        finally:server.shutdown();server.server_close();thread.join(timeout=3)

    def install(self,url,version,code=0,fp=None,allow=True):
        return self.cmd("install","--root",self.root,"--url",url,"--version",version,
            "--public-key",self.pub,"--fingerprint",fp or self.fp,"--ca-file",self.cert,
            *(["--allow-loopback"] if allow else []),code=code)

    def active(self):
        return (self.root/"current").readlink().as_posix().removeprefix("versions/")

    def test_offline_manager(self):
        installer=self.local/"offline.pyz"
        release.build_installer(installer)
        subprocess.run([sys.executable,installer,"--managed",self.root],check=True,
                       cwd=self.local,capture_output=True,timeout=90)
        cli=self.root/"current"/"moraine"
        def call(*args,code=0):
            result=subprocess.run([cli,*args],cwd=self.local,capture_output=True,text=True,timeout=90)
            self.assertEqual(result.returncode,code,result.stderr)
            self.assertNotIn("Traceback",result.stderr)
            return result.stdout if not code else result.stderr
        def upgrade(path,code=0):
            return call("upgrade","--archive",path,"--sha256",release.sha(path.read_bytes()),code=code)
        self.assertIn("active="+self.v1,call("versions"))
        self.assertEqual(json.loads(call("versions","--json","--verify"))["verified"],[self.v1])
        call("rollback",code=1)
        before=(self.root/sdk.STATE).read_bytes()
        preview=["upgrade","--archive",self.two,"--sha256",release.sha(self.two.read_bytes()),"--dry-run"]
        empty=self.local/"empty"
        self.assertIn("preview=install",call(*preview,"--root",empty))
        self.assertFalse(empty.exists())
        self.assertIn("preview=upgrade",call(*preview))
        self.assertEqual(before,(self.root/sdk.STATE).read_bytes())
        self.assertFalse((self.root/"versions"/self.v2).exists())
        self.assertEqual(self.active(),self.v1)
        self.assertIn("SHA-256",call("upgrade","--archive",self.two,"--sha256","0"*64,code=1))
        self.assertIn("self-test",upgrade(self.bad,1))
        self.assertEqual(self.active(),self.v1)
        upgrade(self.two)
        self.assertEqual(self.active(),self.v2)
        self.assertIn("downgrade",upgrade(self.one,1))
        self.assertIn("select another",call("uninstall",self.v2,code=1))
        self.assertIn("preview=keep",call(*preview))
        self.assertEqual(json.loads(call("versions","--json","--verify"))["verified"],[self.v1,self.v2])
        call("rollback")
        self.assertEqual(call("--version").strip(),"Moraine "+self.v1)
        state=(self.root/sdk.STATE).read_bytes()
        other=self.root/"versions"/self.v2
        extra=other/"user.txt"
        extra.write_text("keep")
        self.assertIn("unlisted",call("versions","--verify",code=1))
        self.assertIn("unlisted",call("uninstall",self.v2,code=1))
        self.assertEqual(extra.read_text(),"keep")
        extra.unlink()
        self.assertIn("Would uninstall",call("uninstall",self.v2,"--dry-run"))
        with patch("moraine_sdk.write_atomic",side_effect=OSError("write failed")):
            with self.assertRaisesRegex(OSError,"write failed"):
                sdk.uninstall(self.root,self.v2,False)
        self.assertEqual((self.root/sdk.STATE).read_bytes(),state)
        call("use",self.v2)
        call("use",self.v1)
        call("uninstall",self.v2)
        self.assertFalse(other.exists())
        self.assertFalse((self.root/"receipts"/(self.v2+".json")).exists())
        self.assertIn(self.v2,sdk.read_state(self.root)["seen"])
        self.assertNotIn(self.v2,call("versions"))
        call("use",self.v2,code=1)
        upgrade(self.two)
        self.assertEqual(self.active(),self.v2)
        self.assertIn("separate root",self.install("https://localhost/sdk",self.v2,code=1))

    def test_install_update_rollback_and_same_sequence(self):
        with self.server(self.r1) as (url,calls):
            out=self.cmd("upgrade","--dry-run","--root",self.root,"--url",url,"--version",self.v1,
                         "--public-key",self.pub,"--fingerprint",self.fp,"--ca-file",self.cert,"--allow-loopback")
            self.assertIn("preview=install",out)
            self.assertFalse((self.root/sdk.STATE).exists())
            calls.clear()
            out=self.install(url,self.v1);self.assertIn("export PATH=",out)
            self.assertEqual(len(calls),3)
        self.assertEqual(self.active(),self.v1)
        cli=self.root/"current"/"moraine"
        self.assertEqual(subprocess.check_output([cli,"--version"],text=True).strip(),"Moraine "+self.v1)
        issued=json.loads(subprocess.check_output([cli,"web","account-token","--id","1","--role","admin"],text=True,timeout=10))
        self.assertRegex(issued["login_token"],r"^[0-9a-f]{64}$")
        self.assertEqual(issued["account"],dict(id=1,role="admin",token_sha256=hashlib.sha256(issued["login_token"].encode("ascii")).hexdigest()))
        subprocess.run([cli,"new","hello","--zh"],cwd=self.local,check=True,capture_output=True,timeout=60)
        ran=subprocess.check_output([cli,"run"],cwd=self.local/"hello",text=True,timeout=60)
        self.assertIn("你好，世界！",ran)
        # Use the installed SDK rather than the source checkout for real package
        # and application development, including the current 28–30 feature set.
        subprocess.run([cli,"add","pricing"],cwd=self.local/"hello",check=True,capture_output=True,timeout=60)
        (self.local/"hello"/"main.zh").write_text('导入 定价 "pkg:pricing"\n\n函数 主() 返回 整数\n    输出 定价.合计(6, 7)\n    返回 0\n')
        prepared=subprocess.check_output([cli,"run","--prepare"],cwd=self.local/"hello",text=True,timeout=60)
        self.assertIn("42",prepared.splitlines())
        self.assertEqual(subprocess.check_output([cli,"run"],cwd=self.local/"hello",text=True,timeout=60).strip(),"42")
        subprocess.run([cli,"new","shop","--template","zh-shop"],cwd=self.local,check=True,capture_output=True,timeout=60)
        listed=subprocess.check_output([cli,"list"],cwd=self.local/"shop",text=True,timeout=60)
        self.assertIn("web@0.10.0",listed);self.assertIn("orm@0.13.0",listed)
        subprocess.run([cli,"project","check","--locked"],cwd=self.local/"shop",check=True,capture_output=True,timeout=60)
        from test_mysql import fixture
        if fixture.installed():
            web=subprocess.check_output([cli,"web","demo"],cwd=self.local,text=True,timeout=120)
            self.assertIn("GET /orders/page?user_id=1 200",web)
            self.assertIn("GET /users/with-orders/page 200",web)
            self.assertIn("临时数据库已清理",web)
        self.assertIn("separate root",self.cmd("upgrade","--root",self.root,"--archive",self.two,
            "--sha256",release.sha(self.two.read_bytes()),code=1))
        with self.server(self.r2) as (url,calls):
            subprocess.run([cli,"upgrade","--url",url,"--version",self.v2,"--public-key",self.pub,
                            "--fingerprint",self.fp,"--ca-file",self.cert,"--allow-loopback"],
                           check=True,capture_output=True,timeout=120)
            self.assertEqual(len(calls),3)
        self.assertEqual(self.active(),self.v2)
        state=(self.root/sdk.STATE).read_bytes()
        self.cmd("rollback","--root",self.root,"--version",self.v1)
        self.assertEqual(self.active(),self.v1)
        self.assertEqual((self.root/sdk.STATE).read_bytes(),state)
        self.assertIn("active="+self.v1,self.cmd("status","--root",self.root))
        with self.server(self.r1) as (url,calls):
            self.assertIn("rollback",self.install(url,self.v1,code=1));self.assertEqual(len(calls),2)
        with self.server(self.conflict) as (url,calls):
            self.assertIn("same sequence",self.install(url,self.v1,code=1));self.assertEqual(len(calls),2)
        with self.server(self.r2) as (url,calls):self.install(url,self.v2)
        self.assertEqual(self.active(),self.v2)
        with self.server(self.replacement) as (url,calls):
            self.assertIn("replacement",self.install(url,self.v2,code=1));self.assertEqual(len(calls),2)
        # Installed-content tampering stops a local rollback.
        (self.root/"versions"/self.v1/"README.md").write_text("local tampering")
        self.assertIn("digest",self.cmd("rollback","--root",self.root,"--version",self.v1,code=1))
        self.assertEqual(self.active(),self.v2)

    def test_normal_runtime_no_sdk_bytecode_cache(self):
        """Ordinary installed CLI and child commands do not populate Python caches."""
        home=self.local/"clean-home";home.mkdir()
        self.root=home/".local/share/moraine/sdk"
        # Empty, ordinary interpreter configuration directories. No code,
        # bytecode, import hooks or tampered SDK files are constructed here.
        pythonpath=home/"python-libraries";pythonpath.mkdir()
        configured_cache=home/"python-cache"
        env=os.environ.copy()
        env.update(HOME=str(home),PYTHONPATH=str(pythonpath),
                   PYTHONUSERBASE=str(home/"python-user"),PYTHONPYCACHEPREFIX=str(configured_cache))
        launch=[sys.executable,"-E","-s","-S","-B","-X","pycache_prefix=/dev/null"]
        with self.server(self.r1) as (url,calls):
            result=subprocess.run([*launch,self.bootstrap,"install","--root",self.root,"--url",url,
                "--version",self.v1,"--public-key",self.pub,"--fingerprint",self.fp,"--ca-file",self.cert,
                "--allow-loopback"],cwd=home,env=env,capture_output=True,text=True,timeout=180)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(len(calls),3)
        installed=self.root/"current"
        env["PATH"]=str(installed)+os.pathsep+env["PATH"]
        self.assertEqual(shutil.which("moraine",path=env["PATH"]),str(installed/"moraine"))
        def call(cwd,*args,data=None,text=True):
            result=subprocess.run(["moraine",*args],cwd=cwd,env=env,input=data,capture_output=True,text=text,timeout=180)
            self.assertEqual(result.returncode,0,result.stderr)
            return result.stdout
        self.assertEqual(call(home,"--version").strip(),"Moraine "+self.v1)
        self.assertIn("zh .zh installed",call(home,"frontend","list"))
        self.assertIn("zh-web",call(home,"quickstart","list"))
        report=json.loads(call(home,"doctor","--json"))
        self.assertEqual(report["capabilities"]["frontend"]["status"],"usable")
        self.assertEqual(report["capabilities"]["lsp"]["status"],"usable")
        workspace=home/"projects";workspace.mkdir()
        call(workspace,"new","hello","--zh")
        app=workspace/"hello"
        call(app,"add","pricing")
        (app/"main.zh").write_text('导入 定价 "pkg:pricing"\n\n函数 主() 返回 整数\n    输出 定价.合计(6, 7)\n    返回 0\n')
        call(app,"zh","prepare","--project",".","--locked","main.zh")
        call(app,"project","build","--locked")
        self.assertEqual(call(app,"run").strip(),"42")
        def rpc(message):
            payload=json.dumps(message).encode()
            return f"Content-Length: {len(payload)}\r\n\r\n".encode()+payload
        messages=[{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"rootUri":app.as_uri(),"capabilities":{}}},
                  {"jsonrpc":"2.0","id":2,"method":"shutdown"},{"jsonrpc":"2.0","method":"exit"}]
        replies=call(app,"lsp",data=b"".join(map(rpc,messages)),text=False)
        self.assertIn(b'"id":1',replies)
        self.assertIn(b'"id":2',replies)
        self.assertEqual(json.loads(call(home,"versions","--verify","--json"))["verified"],[self.v1])
        # Restart another actual process and compare again.
        self.assertEqual(call(home,"--version").strip(),"Moraine "+self.v1)
        self.assertFalse(list((self.root/"versions").rglob("__pycache__")))
        self.assertFalse(configured_cache.exists())
        self.assertFalse(list((self.root/"versions").rglob("*.pyc")))

    def test_first_backend_from_online_install(self):
        """Fresh consumer HOME, PATH command, actual tutorial edits and signed extension fetch."""
        import re
        from moraine_web import server as run_native, request as http_request
        from test_mysql import fixture
        from test_deploy import certs, free_port, request as https_request, DeploymentTests
        # Publisher creates actual Web and ORM archives with a separate signing key.
        publisher=self.local/"publisher";publisher.mkdir()
        subprocess.run([CLI,"quickstart","export","web",publisher/"web"],check=True,capture_output=True,timeout=90)
        subprocess.run([CLI,"orm","generate",ROOT/"examples/web/admin/models.json","-o",publisher/"orm"],check=True,capture_output=True,timeout=90)
        package_key=publisher/"key.pem";package_pub=publisher/"public.pem"
        subprocess.run(["openssl","genpkey","-algorithm","Ed25519","-out",package_key],check=True,capture_output=True)
        package_key.chmod(0o600)
        subprocess.run(["openssl","pkey","-in",package_key,"-pubout","-out",package_pub],check=True,capture_output=True)
        package_fp=release.sha(public_der(package_pub))
        repo=publisher/"repository"
        subprocess.run([CLI,"registry","sign","--repo","course","--sequence","1","--expires",str(int(time.time())+3600),
                        "--private-key",package_key,"--output",repo,publisher/"web/web.morpkg",publisher/"orm/orm.morpkg"],
                        check=True,capture_output=True,timeout=90)
        home=self.local/"consumer-home";home.mkdir()
        env={k:v for k,v in os.environ.items() if k not in ("PYTHONPATH","PYTHONHOME","MORAINE_SDK")}
        env["HOME"]=str(home)
        self.root=home/".local/share/moraine/sdk"
        self.assertFalse(self.root.exists())
        with self.server(self.r1) as (url,calls):
            install=subprocess.run([sys.executable,self.bootstrap,"install","--root",self.root,"--url",url,
                "--version",self.v1,"--public-key",self.pub,"--fingerprint",self.fp,"--ca-file",self.cert,
                "--allow-loopback"],cwd=home,env=env,capture_output=True,text=True,timeout=180)
            self.assertEqual(install.returncode,0,install.stderr)
            self.assertIn("export PATH=",install.stdout);self.assertEqual(len(calls),3)
        installed=self.root/"current"
        env["PATH"]=str(installed)+os.pathsep+env["PATH"]
        def call(cwd,*args,code=0):
            result=subprocess.run(["moraine",*args],cwd=cwd,env=env,capture_output=True,text=True,timeout=180)
            self.assertEqual(result.returncode,code,result.stderr+result.stdout)
            self.assertNotIn("Traceback",result.stderr)
            return result.stdout
        self.assertEqual(shutil.which("moraine",path=env["PATH"]),str(installed/"moraine"))
        self.assertEqual(call(home,"--version").strip(),"Moraine "+self.v1)
        self.assertIn("zh .zh installed",call(home,"frontend","list"))
        self.assertIn("account-token",call(home,"--help"))
        call(home,"doctor")
        workspace=home/"moraine-work";workspace.mkdir()
        docs=(installed/"BACKEND-TUTORIAL.md").read_text()
        def snippet(name):
            return re.search(r"<!-- "+name+r" -->\n```\w+\n(.*?)```",docs,re.S)[1]
        # Create a first independent client project with no vendor or local cache.
        # The installed public template is the scaffold, NOT the dependency source.
        hello=workspace/"hello-api";shutil.copytree(installed/"examples/web/zh-app",hello)
        trust=home/"trust.json";cache=home/"signed-cache"
        call(home,"registry","trust","--repo","course","--public-key",package_pub,"--fingerprint",package_fp,"--trust",trust)
        with self.server(repo) as (url,calls):
            call(home,"registry","fetch","--url",url,"--trust",trust,"--cache",cache,
                 "--ca-file",self.cert,"--allow-loopback")
            self.assertEqual(len(calls),4) # index, signature and both actual archives
        # npm-style signed add on a brand-new empty project, including dry-run
        # and a second package without changing the first package pin.
        call(workspace,"new","extension-api","--zh")
        extension=workspace/"extension-api"
        before={p.relative_to(extension):p.read_bytes() for p in extension.rglob("*") if p.is_file()}
        opts=("--cache",cache,"--trust",trust)
        self.assertIn("net.loopback",call(extension,"add","web@0.10.0",*opts,"--dry-run"))
        self.assertEqual(before,{p.relative_to(extension):p.read_bytes() for p in extension.rglob("*") if p.is_file()})
        call(extension,"add","web@0.10.0","--cache",cache,code=1)
        # Wrong trust must fail without creating the dependency.
        call(extension,"add","web@0.10.0","--cache",cache,"--trust",home/"absent-trust.json",code=1)
        self.assertEqual(before,{p.relative_to(extension):p.read_bytes() for p in extension.rglob("*") if p.is_file()})
        call(extension,"add","web@0.10.0",*opts)
        old_records=json.loads((extension/"vendor/.moraine-resolution.json").read_text())["packages"]
        call(extension,"add","orm@0.14.0",*opts)
        current_records=json.loads((extension/"vendor/.moraine-resolution.json").read_text())["packages"]
        self.assertTrue(all(row in current_records for row in old_records))
        self.assertTrue(all(row["source"]["kind"]=="signed-registry" for row in current_records))
        lock=json.loads((extension/"moraine.lock").read_text())
        self.assertEqual([row for row in lock["packages"] if row["path"]!="."],current_records)
        call(extension,"project","check","--locked")
        self.assertFalse((hello/"vendor").exists())
        call(hello,"package","resolve","--cache",cache,"--trust",trust)
        (hello/"main.mor").write_text(call(hello,"zh","lower","--project",".","main.zh"))
        call(hello,"project","lock")
        self.assertIn("web@0.10.0",call(hello,"list"))
        f=hello/"main.zh"
        f.write_text(f.read_text().replace("    返回 请求.错误(404)",snippet("first-route")+"    返回 请求.错误(404)",1))
        call(hello,"zh","prepare","--project",".","--locked","main.zh")
        call(hello,"project","build","--locked")
        with run_native(hello/".moraine/server") as port:
            self.assertEqual(http_request(port,"GET","/hello"),(200,{"message":"你好，Moraine"}))
            self.assertEqual(http_request(port,"POST","/hello",data={})[0],405)
        # Another fresh project resolves remote ORM AND Web through the signed cache.
        remote=workspace/"remote-admin"
        shutil.copytree(installed/"examples/web/admin",remote)
        self.assertFalse((remote/"vendor").exists())
        call(remote,"package","resolve","--cache",cache,"--trust",trust)
        (remote/"main.mor").write_text(call(remote,"zh","lower","--project",".","main.zh"))
        call(remote,"project","lock")
        self.assertIn("orm@0.14.0",call(remote,"list"))
        self.assertIn("web@0.10.0",call(remote,"list"))
        call(remote,"project","check","--locked")
        if not fixture.installed() or not shutil.which("nginx"):
            self.fail("full first-backend gate requires real Oracle MySQL 8 and Nginx; core and registry stages passed")
        # Learn the project-local generated model flow as a separately authored app.
        call(workspace,"new","team-api","--template","zh-admin")
        app=workspace/"team-api"
        f=app/"models.json";models=json.loads(f.read_text());models["version"]="0.15.0"
        models["models"].append(json.loads(snippet("task-model")));f.write_text(json.dumps(models,ensure_ascii=False))
        call(app,"orm","generate","models.json","-o","generated")
        call(app,"package","verify","generated/orm.morpkg")
        f=app/"moraine.json";config=json.loads(f.read_text());config["dependencies"]["orm"]["version"]="0.15.0";f.write_text(json.dumps(config))
        (app/"vendor/orm").rename(workspace/"team-api-orm-0.14.0-backup")
        call(app,"package","install","--alias","orm","generated/orm.morpkg")
        shutil.copyfile(app/"generated/schema.sql",app/"schema.sql")
        call(app,"project","lock")
        f=app/"main.zh";f.write_text(f.read_text().replace("# moraine web routes begin",snippet("task-routes")+"\n# moraine web routes begin",1))
        call(app,"web","routes","--write");call(app,"web","routes","--check")
        call(app,"zh","prepare","--project",".","--locked","main.zh")
        call(app,"project","build","--locked")
        call(remote,"project","build","--locked")
        # Actual installed SDK-generated fresh database plus private config.
        issued=[json.loads(call(home,"web","account-token","--id",str(i),"--role",r))
                for i,r in [(1,"admin"),(2,"reader")]]
        secret,reader=[x["login_token"] for x in issued]
        private=home/"private";private.mkdir(mode=0o700);config=private/"admin.json"
        ca,cert,key=certs(private)
        with fixture.running() as db:
            db.query("USE moraine_fixture;"+(app/"schema.sql").read_text())
            config.touch(mode=0o600)
            config.write_text(json.dumps(dict(socket=str(db.sock),user="moraine_fixture",password="fixture-pass-92",
                schema="moraine_fixture",accounts=[x["account"] for x in issued])))
            # Run the remotely acquired dependencies as actual native binary, not merely check.
            with run_native(remote/".moraine/admin",config) as port:
                token=http_request(port,"POST","/auth/login",secret,{})[1]["token"]
                self.assertEqual(http_request(port,"GET","/teams",token)[0],200)
            tls=ssl.create_default_context(cafile=str(ca));port=free_port()
            deployment=DeploymentTests()
            argv=[installed/"moraine","web","serve","--project",app,"--config",config,"--cert",cert,
                  "--key",key,"--ca",ca,"--hostname","localhost","--port",str(port)]
            with deployment.deployment(argv,port):
                def req(method,path,token=None,data=None):
                    return https_request(port,tls,method,path,token,data)
                self.assertEqual(req("GET","/health"),(200,{"ok":True}))
                self.assertEqual(req("GET","/ready"),(200,{"ok":True}))
                self.assertEqual(req("GET","/tasks")[0],401)
                token=req("POST","/auth/login",secret,{})[1]["token"]
                rtoken=req("POST","/auth/login",reader,{})[1]["token"]
                task=dict(id=1,title="实现接口",priority=2)
                self.assertEqual(req("POST","/tasks",rtoken,task)[0],403)
                self.assertEqual(req("POST","/tasks",token,dict(task,priority=6))[0],400)
                self.assertEqual(req("POST","/tasks",token,task)[0],201)
                page=req("GET","/tasks?page=1&limit=10",rtoken)[1]
                self.assertEqual(page["items"],[task]);self.assertEqual(page["total"],1)
                team=dict(id=1,name="研发组",seats=2)
                self.assertEqual(req("POST","/teams",token,team)[0],201)
                member=dict(id=1,team_id=1,name="小林")
                self.assertEqual(req("POST","/members",token,member)[0],201)
                self.assertEqual(req("POST","/members",token,member)[0],409)
                self.assertEqual(req("GET","/teams",token)[1]["items"],[dict(team,seats=1)])
                self.assertEqual(req("POST","/auth/logout",token,{})[0],200)
                self.assertEqual(req("GET","/tasks",token)[0],401)

    def test_denials_before_archive_and_native_selftest(self):
        with self.server(self.r1) as (url,calls):
            self.assertIn("fingerprint",self.install(url,self.v1,code=1,fp="0"*64))
            self.assertEqual(calls,[])
            self.install(url,self.v1)
        state=(self.root/sdk.STATE).read_bytes()
        def badsig(name,status,headers,data):
            return status,headers,(b"x"*64 if name==sdk.SIGNATURE else data)
        with self.server(self.r2,mutate=badsig) as (url,calls):
            self.install(url,self.v2,code=1);self.assertEqual(len(calls),2)
        with self.server(self.expired) as (url,calls):
            self.assertIn("expired",self.install(url,self.v1,code=1));self.assertEqual(len(calls),2)
        with self.server(self.other) as (url,calls):
            self.assertIn("platform",self.install(url,self.v1,code=1));self.assertEqual(len(calls),2)
        with self.server(self.r2) as (url,calls):
            self.assertIn("absent",self.install(url,"999.999.999",code=1));self.assertEqual(len(calls),2)
        def tamper(name,status,headers,data):
            return status,headers,(b"x"+data[1:] if name.endswith(".tar.gz") else data)
        with self.server(self.r2,mutate=tamper) as (url,calls):
            self.assertIn("SHA-256",self.install(url,self.v2,code=1));self.assertEqual(len(calls),3)
        with self.server(self.r1) as (url,calls):
            self.install(url,self.v1,code=1,allow=False);self.assertEqual(calls,[])
        def duplicated_length(name,status,headers,data):
            return status,headers+[("Content-Length",str(len(data)))],data
        with self.server(self.r2,mutate=duplicated_length) as (url,calls):
            self.assertIn("Content-Length",self.install(url,self.v2,code=1));self.assertEqual(len(calls),1)
        def redirect(name,status,headers,data):
            return 302,[("Location","https://example.invalid"),("Content-Length","0")],b""
        with self.server(self.r2,mutate=redirect) as (url,calls):
            self.assertIn("redirect",self.install(url,self.v2,code=1));self.assertEqual(len(calls),1)
        with self.server(self.r3) as (url,calls):
            self.assertIn("self-test",self.install(url,self.v3,code=1));self.assertEqual(len(calls),3)
        self.assertEqual(self.active(),self.v1)
        self.assertEqual((self.root/sdk.STATE).read_bytes(),state)
        self.assertFalse((self.root/"versions"/self.v2).exists())
        self.assertFalse((self.root/"versions"/self.v3).exists())

    def test_pointer_failure_retries_without_reinstall(self):
        with self.server(self.r1) as (url,_):self.install(url,self.v1)
        with self.server(self.r2) as (url,_):
            # Expiry can occur during a long native self-test. Recheck before
            # publishing, rather than accepting an already expired index.
            with patch("moraine_sdk.fresh_index",side_effect=[None,ValueError("expired after self-test")]):
                with self.assertRaisesRegex(ValueError,"expired after self-test"):
                    sdk.install(self.root,url,self.pub,self.fp,self.v2,self.cert,True)
            self.assertEqual(self.active(),self.v1)
            self.assertFalse((self.root/"versions"/self.v2).exists())
            with patch("moraine_sdk.switch",side_effect=OSError("synthetic pointer failure")):
                with self.assertRaisesRegex(OSError,"synthetic pointer"):
                    sdk.install(self.root,url,self.pub,self.fp,self.v2,self.cert,True)
            self.assertEqual(self.active(),self.v1)
            self.assertTrue((self.root/"versions"/self.v2/"moraine").is_file())
            self.install(url,self.v2)
            self.assertEqual(self.active(),self.v2)
