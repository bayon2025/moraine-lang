"""Build and exercise the Chinese web server on an isolated local MySQL instance."""
import argparse
import hashlib
from contextlib import contextmanager
import http.client
import importlib.util
import json
from pathlib import Path
import re
import secrets
import select
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent


def build(root, template, name, *, compile_project=True):
    project = root / name
    steps=[("new",project,"--template",template)]
    if compile_project:steps.append(("project","build","--locked","--project",project))
    for args in steps:
        subprocess.run([sys.executable, "-E","-s","-S","-B","-X","pycache_prefix=/dev/null", ROOT / "moraine.py", *args], check=True, timeout=60)
    return project / ".moraine" / name


@contextmanager
def server(binary, *args):
    with subprocess.Popen([binary, *args], stdout=subprocess.PIPE) as proc:
        try:
            if not select.select([proc.stdout], [], [], 10)[0]:
                raise RuntimeError("server startup timed out")
            line = proc.stdout.readline(32).strip()
            if not line.isdigit() or not 1024 <= int(line) <= 65535:
                raise RuntimeError(f"server startup failed (exit {proc.poll()})")
            yield int(line)
        finally:
            proc.terminate()
            try:
                proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                raise
        if proc.returncode:
            raise RuntimeError(f"server shutdown failed ({proc.returncode})")


@contextmanager
def shop(template="zh-shop", *, compile_project=True):
    spec = importlib.util.spec_from_file_location("web_fixture", ROOT / "examples/mysql-records/fixture.py")
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    if not fixture.installed():
        raise RuntimeError("demo requires Oracle MySQL 8.x server and development tools")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        name = template.removeprefix("zh-")
        binary = build(root, template, name, compile_project=compile_project)
        schema = (root / name / "schema.sql").read_text(encoding="utf-8")
        with fixture.running() as db:
            db.query("USE moraine_fixture;\n" + schema)
            token = secrets.token_urlsafe(32)
            config = root / "config.json"
            config.touch(mode=0o600)
            config.write_text(json.dumps(dict(socket=str(db.sock), user="moraine_fixture",
                                              password="fixture-pass-92", schema="moraine_fixture", token=token)))
            yield binary, config, token, db


def request(port, method, path, token=None, data=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
    try:
        headers = {"Authorization": "Bearer " + token} if token else {}
        if data is not None:
            headers["Content-Type"] = "application/json"
            if not isinstance(data, bytes):
                data = json.dumps(data, ensure_ascii=False).encode()
        conn.request(method, path, data, headers)
        response = conn.getresponse()
        body = response.read()
        return response.status, json.loads(body) if body else None
    finally:
        conn.close()


METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
BEGIN = "# moraine web routes begin"
END = "# moraine web routes end"


def generate_routes(rows):
    from moraine_frontends import load
    zh = load("zh")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 64:
        raise ValueError("合计需要 1 至 64 条路由")
    groups = {}
    for index, row in enumerate(rows, 1):
        if not isinstance(row, list) or len(row) != 3 or not all(isinstance(x, str) for x in row):
            raise ValueError(f"第 {index} 条路由需要方法、路径和函数名")
        method, path, handler = row
        if method not in METHODS or len(path) > 128 or not re.fullmatch(r"/|(?:/[a-zA-Z0-9_-]+)+(?:/:id)?", path):
            raise ValueError(f"第 {index} 条路由的方法或路径无效")
        if path in ("/health", "/ready"):
            raise ValueError(path+" 已保留给健康或就绪检查")
        if not zh.ident(handler) or handler in zh.WORDS or handler in ("主", "业务", "路由") or len(handler)>64:
            raise ValueError(f"第 {index} 条路由的处理函数名无效")
        handlers = groups.setdefault(path, {})
        if method in handlers:
            raise ValueError(f"重复路由 {method} {path}")
        handlers[method] = handler
    lines = [BEGIN, "函数 业务(请求: 借用 网页.Request, 连接: 整数) 返回 结果<整数, 字节>",
             "    常量 方法 = 请求.请求方法()"]
    # Exact matches win, then longer dynamic prefixes.
    for path in sorted(groups, key=lambda p: (p.endswith("/:id"), -len(p), p)):
        dynamic = path.endswith("/:id")
        if dynamic:
            lines.extend([f'    匹配 请求.路径编号("{path[:-3]}")', "        成功 编号"])
        else:
            lines.append(f'    若 请求.匹配路径("{path}")')
        pad = " " * (12 if dynamic else 8)
        mask = 0
        for code, method in enumerate(METHODS, 1):
            if method in groups[path]:
                mask |= 1 << (code - 1)
                args = "请求, 连接" + (", 编号" if dynamic else "")
                lines.extend([f"{pad}若 方法 == {code}", f"{pad}    返回 {groups[path][method]}({args})"])
        lines.append(f"{pad}返回 成功(请求.拒绝方法({mask}))")
        if dynamic:
            lines.extend(["        失败 原因", "            若 原因 != 1u8", "                返回 失败(1u8)"])
    return "\n".join(lines + ["    返回 成功(请求.错误(404))", END])


def openapi(source,zh):
    """Export checked Chinese admin declarations, including explicit access guards."""
    from moraine_version import VERSION
    paths={}
    def add(method,path,summary,guards,body=None,page=False):
        route=path.replace("/:id","/{id}")
        ops=paths.setdefault(route,{})
        if method.lower() in ops:raise ValueError("重复系统路由 "+path)
        auth="login" if path=="/auth/login" else "session"
        responses={"default":{"description":"请求失败，检查 HTTP 状态码"}}
        success="201" if method=="POST" and body else "200"
        responses[success]={"description":"成功"}
        if guards:
            responses["401"]={"description":"凭据缺失或失效"}
            if len(guards)>1:responses["403"]={"description":"权限不足"}
        op=dict(summary=summary,security=[{auth:[]}] if guards else [],responses=responses)
        op["x-moraine-guards"]=guards
        if route.endswith("/{id}"):
            op["parameters"]=[{"in":"path","name":"id","required":True,"schema":dict(type="integer",minimum=1)}]
        if page:
            op.setdefault("parameters",[]).extend([{"in":"query","name":k,"schema":dict(type="integer",minimum=1,**opts)}
                for k,opts in [("page",{}),("limit",{"maximum":20})]])
        if method=="POST" or body:
            op["requestBody"]=dict(required=True,content={"application/json":{"schema":body or {"type":"object"}}})
        ops[method.lower()]=op

    for path,title in [("/health","服务存活"),("/ready","数据库就绪")]:
        add("GET",path,title,[])
    for name,title in [("login","登录并获取会话"),("me","当前账号"),("logout","注销当前会话"),("logout-all","注销全部会话")]:
        add("GET" if name=="me" else "POST","/auth/"+name,title,["登录令牌" if name=="login" else "登录验证"])
    rows=zh.scan(source)
    records={}
    for i,(depth,tokens,_) in enumerate(rows):
        if depth!=0 or tokens[0].text!="结构":continue
        fields={}
        for level,parts,_ in rows[i+1:]:
            if level is None:continue
            if level!=1:break
            words=[t.text for t in parts]
            if "映射" not in words:continue
            key=json.loads(words[words.index("映射")+1])
            field={"title":words[0],"type":"string" if words[2]=="文本" else "integer"}
            if "正数" in words:field["minimum"]=1
            if "校验" in words:
                rule="".join(words[words.index("校验")+1:])
                field["description"]=rule
                bounds=re.fullmatch(r"整数范围\((-?\d+),(-?\d+)\)",rule)
                if bounds:field.update(minimum=int(bounds[1]),maximum=int(bounds[2]))
            if key=="payload" and tokens[1].text=="附件资料":
                field.update(format="byte",minLength=4,maxLength=1024,description="Base64，原文件 1–768 字节")
            fields[key]=field
        if fields:records[tokens[1].text]=dict(type="object",properties=fields,required=list(fields),additionalProperties=False)
    for (i,verb,path,name),(_,_,_,guards) in zip(zh.endpoint_headers(rows),zh.endpoint_inventory(source),strict=True):
        body=None
        page=False
        for level,parts,_ in rows[i+1:]:
            if level==0:break
            words=[t.text for t in parts]
            if "严格解析为" in words:
                body=records.get(words[words.index("严格解析为")+2])
                if body is None:raise ValueError("无法生成请求结构 "+name.text)
                if path.endswith("/:id"):
                    props={k:v for k,v in body["properties"].items() if k!="id"}
                    body=dict(body,properties=props,required=list(props))
            page=page or "统一分页" in words
        add(verb,path,name.text,guards,body,page)
    schemes={name:dict(type="http",scheme="bearer",description=desc) for name,desc in
             [("login","账号登录令牌"),("session","登录响应中的 token")]}
    return dict(openapi="3.0.3",info=dict(title="Moraine 中文后台",version=VERSION),
                paths=paths,components=dict(securitySchemes=schemes))


def routes(args):
    from moraine_packages import safe_read, decode_json
    from moraine_frontends import load
    from moraine import host_triple
    root = args.project.resolve(strict=True)
    raw = safe_read(root, "routes.json", 16384)
    rows = decode_json(raw)
    if not isinstance(rows, list):
        raise ValueError("routes.json 需要路由数组")
    try:
        original = safe_read(root, "main.zh", 65536)
    except FileNotFoundError:
        if args.write or args.check:
            raise
        # Older projects can preview a standalone routes.json.
        original = b""
    zh = load("zh")
    try:
        block = generate_routes(rows + zh.endpoint_routes(original.decode()))
    except zh.ZhError as exc:
        raise ValueError(f"main.zh:{exc.token.row}: {zh.decode_message(exc.message)}") from None
    if args.list:
        entries=[[*row,[]] for row in rows]+list(zh.endpoint_inventory(original.decode()))
        print(json.dumps([dict(method=v,path=p,handler=h,guards=g) for v,p,h,g in entries],
                         ensure_ascii=False,indent=2))
        return 0
    if not (args.write or args.check):
        print(block)
        return 0
    lines = original.decode().splitlines(keepends=True)
    markers = [line.rstrip("\r\n") for line in lines]
    if markers.count(BEGIN)!=1 or markers.count(END)!=1 or markers.index(BEGIN)>=markers.index(END):
        raise ValueError("main.zh 需要一对有序的路由生成标记")
    start, stop = markers.index(BEGIN), markers.index(END)
    newline = "\r\n" if lines[start].endswith("\r\n") else "\n"
    updated = "".join(lines[:start]) + block.replace("\n", newline) + newline + "".join(lines[stop+1:])
    # Accept the previous generator's explicit read-only arguments on check.
    if args.check and original != updated.encode():
        legacy = block.replace("(请求, 连接", "(借用 请求, 连接")
        if legacy == "".join(lines[start:stop+1]).replace("\r\n", "\n").rstrip("\n"):
            updated = original.decode()
    if args.check and original != updated.encode():
        raise ValueError("路由已变化，请运行 moraine web routes --write")
    target = root / "main.zh"
    try:
        zh.diagnose_overlay(updated, target, root, host_triple())
    except zh.ZhError as exc:
        raise ValueError(f"main.zh:{exc.token.row}: {zh.decode_message(exc.message)}") from None
    if getattr(args,"openapi",False):
        if rows or "网页.账号会话操作(" not in updated:
            raise ValueError("OpenAPI 需要使用中文接口声明的账号后台")
        return openapi(updated,zh)
    if args.write and original != updated.encode():
        with tempfile.TemporaryDirectory(dir=root) as folder:
            staged = Path(folder) / "main.zh"
            staged.write_bytes(updated.encode())
            staged.chmod(target.stat().st_mode & 0o777)
            if original != safe_read(root, "main.zh", 65536) or raw != safe_read(root, "routes.json", 16384):
                raise ValueError("生成期间源码或路由表发生变化")
            staged.replace(target)
        print("已更新 main.zh，请运行 moraine zh prepare --project . --locked main.zh")
    else:
        print("路由与 main.zh 一致")
    return 0


def admin_demo():
    with shop("zh-admin") as (binary,config,secret,db):
        reader=secrets.token_urlsafe(32)
        config.write_text(json.dumps(dict(json.loads(config.read_text()),reader_token=reader)))
        with server(binary,config) as port:
            def check(method,path,expected,key=None,data=None):
                status,body=request(port,method,path,key,data)
                print(method,path,status)
                if status!=expected or (status>=400 and body!={"ok":False,"error":status}):
                    raise RuntimeError("unexpected admin response for "+path)
                return body
            def login(key):
                result=check("POST","/auth/login",200,key,{})
                if not isinstance(result,dict) or not re.fullmatch("[0-9a-f]{64}",result.get("token","")) or result.get("expires_in")!=900:
                    raise RuntimeError("invalid session")
                return result["token"]
            check("GET","/health",200)
            check("GET","/teams",401,secret)
            check("POST","/auth/login",401,reader[:-1],{})
            old=login(secret)
            admin=login(secret)
            read=login(reader)
            check("GET","/auth/me",401,old)
            if check("GET","/auth/me",200,read)!={"role":"reader"}:raise RuntimeError("wrong role")
            team=dict(id=1,name="研发组",seats=2)
            member=dict(id=7,name="小林",team_id=1)
            check("DELETE","/teams",405,admin)
            check("GET","/missing",404,read)
            check("POST","/teams",403,read,team)
            check("POST","/teams",400,admin,b'{"id":1,')
            check("POST","/teams",400,admin,dict(team,seats=0))
            check("POST","/teams",400,admin,dict(team,seats=501))
            check("POST","/teams",400,admin,dict(team,extra=1))
            check("POST","/teams",201,admin,team)
            check("POST","/members",201,admin,member)
            check("POST","/members",409,admin,member)
            if check("GET","/members/team/7",200,read)!=dict(team,seats=1):
                raise RuntimeError("member conflict did not roll back seat reservation")
            if check("GET","/teams/members/1",200,read)!=[member]:raise RuntimeError("team relation mismatch")
            check("POST","/teams",201,admin,dict(team,id=2,seats=500))
            check("DELETE","/teams/1",409,admin)
            check("DELETE","/teams/2",403,read)
            check("PUT","/members/7",409,admin,dict(name="新名字",team_id=2))
            check("PUT","/members/7",200,admin,dict(name="新名字",team_id=1))
            if check("GET","/teams/members/1",200,read)!=[dict(member,name="新名字")]:
                raise RuntimeError("member update mismatch")
            check("DELETE","/teams/2",200,admin)
            check("POST","/members",201,admin,dict(member,id=8))
            check("POST","/members",409,admin,dict(member,id=9))
            page=check("GET","/members?limit=1",200,read)
            if page.get("total")!=2 or len(page.get("items",[]))!=1:raise RuntimeError("invalid page")
            check("GET","/members/team/99",404,read)
            check("POST","/auth/logout",200,read,{})
            check("GET","/teams",401,read)
            check("GET","/teams",200,admin)
            db.stop()
            check("POST","/teams",503,admin,dict(team,id=3))
            check("GET","/health",200)
            db.start()
            if check("GET","/teams",200,admin).get("total")!=1:raise RuntimeError("offline write was replayed")
        if db.query("SELECT seats FROM moraine_fixture.teams WHERE id=1;").strip() not in ("0",b"0"):
            raise RuntimeError("incorrect remaining seats")
        with server(binary,config) as port:
            if request(port,"GET","/teams",admin)[0]!=401:raise RuntimeError("session survived restart")
        # Named-account configuration exercises independent identities and devices.
        data=json.loads(config.read_text())
        del data["token"]
        del data["reader_token"]
        credentials=[dict(id=id,role=role,token=secrets.token_hex(32))
                     for id,role in [(1,"admin"),(2,"admin"),(3,"reader")]]
        descriptors=[dict(id=row["id"],role=row["role"],token_sha256=hashlib.sha256(row["token"].encode("ascii")).hexdigest())
                     for row in credentials]
        config.write_text(json.dumps(dict(data,accounts=descriptors)))
        with server(binary,config) as port:
            check("POST","/auth/login",401,descriptors[0]["token_sha256"],{})
            a1,a2=(login(credentials[0]["token"]) for _ in range(2))
            b=login(credentials[1]["token"])
            r=login(credentials[2]["token"])
            for token,account_id,role in [(a1,1,"admin"),(a2,1,"admin"),(b,2,"admin"),(r,3,"reader")]:
                if check("GET","/auth/me",200,token)!={"role":role,"account_id":account_id}:
                    raise RuntimeError("incorrect account identity")
            check("POST","/teams",403,r,dict(team,id=3))
            check("POST","/auth/logout",200,a1,{})
            check("GET","/teams",401,a1)
            check("GET","/teams",200,a2)
            check("POST","/auth/logout-all",200,a2,{})
            check("GET","/teams",401,a2)
            check("GET","/teams",200,b)
            check("GET","/teams",200,r)
    print("会话、权限、关联、事务和分页检查通过；多账号、多设备注销检查通过，临时数据库已清理。")
    return 0


def office_demo(port):
    """Run only the SDK template against a disposable private MySQL instance."""
    from moraine_deploy import serve
    if not 1024<=port<=65535:raise ValueError("port must be 1024–65535")
    with shop("zh-office",compile_project=False) as (binary,config,_,db):
        credentials=[secrets.token_hex(32) for _ in range(3)]
        private=json.loads(config.read_text())
        del private["token"]
        private["accounts"]=[dict(id=i,role=role,token_sha256=hashlib.sha256(key.encode()).hexdigest())
            for i,(role,key) in enumerate(zip(("admin","reader","reader"),credentials),1)]
        config.write_text(json.dumps(private))
        db.query("INSERT INTO moraine_fixture.teams VALUES(1,'产品组',3),(2,'研发组',5); INSERT INTO moraine_fixture.team_grants VALUES(2,1,'产品'),(3,2,'研发')")
        args=argparse.Namespace(project=binary.parent.parent,config=config,console=True,
                                hostname="127.0.0.1",port=port)
        def ready():
            print("临时演示，仅限本机。Ctrl+C 退出并清理本次数据。")
            print("管理员",credentials[0])
            print("产品组只读账号 2",credentials[1])
            print("研发组只读账号 3",credentials[2],flush=True)
        return serve(args,ROOT,preview_ready=ready)


def named_accounts(cfg):
    if not isinstance(cfg,dict) or {"token","reader_token","token_sha256","reader_token_sha256"} & cfg.keys():
        raise ValueError("use named account descriptors only")
    rows=cfg.get("accounts")
    retired=cfg.get("retired_ids",[])
    valid=lambda n:type(n) is int and 1<=n<=255
    if (not isinstance(rows,list) or not 1<=len(rows)<=16 or not isinstance(retired,list)
            or not all(map(valid,retired)) or len(set(retired))!=len(retired)):
        raise ValueError("invalid account inventory")
    active={}
    hashes=set()
    for row in rows:
        if (not isinstance(row,dict) or set(row)!={"id","role","token_sha256"}
                or not valid(row["id"]) or row["id"] in active or row["id"] in retired
                or row["role"] not in ("reader","admin") or not isinstance(row["token_sha256"],str)
                or not re.fullmatch("[0-9a-f]{64}",row["token_sha256"]) or row["token_sha256"] in hashes):
            raise ValueError("invalid or duplicate account descriptor")
        active[row["id"]]=row
        hashes.add(row["token_sha256"])
    return rows,retired,valid,active,hashes


def account_revision(args):
    """Prepare a separate, owner-only revision of a named account configuration."""
    import os
    from moraine_deploy import safe_bytes,private_copy
    from moraine_packages import decode_json
    try:
        cfg=decode_json(safe_bytes(args.config,8192,private=True))
    except ValueError:
        raise ValueError("expected a private JSON configuration up to 8192 bytes") from None
    rows,retired,valid,active,hashes=named_accounts(cfg)
    if args.operation=="list":
        print(json.dumps(dict(accounts=[dict(id=r["id"],role=r["role"]) for r in rows],retired_ids=retired)))
        return 0
    if not valid(args.id):
        raise ValueError("account id must be 1–255")
    if args.operation=="add":
        if args.id in active or args.id in retired or len(rows)>=16:
            raise ValueError("ID already used or account limit reached")
        row=dict(id=args.id,role=args.role)
        rows.append(row)
    elif args.id not in active:
        raise ValueError("unknown account")
    else:
        row=active[args.id]
    result=dict(id=args.id,role=row["role"])
    if args.operation=="remove":
        rows.remove(row)
        cfg["retired_ids"]=sorted([*retired,args.id])
    else:
        raw=secrets.token_hex(32)
        row["token_sha256"]=hashlib.sha256(raw.encode("ascii")).hexdigest()
        result["login_token"]=raw
    if not any(r["role"]=="admin" for r in rows):
        raise ValueError("keep at least one administrator")
    data=(json.dumps(cfg,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n").encode()
    if len(data)>8192:
        raise ValueError("configuration would exceed the native 8192-byte limit")
    with tempfile.TemporaryDirectory(dir=args.output.parent) as work:
        staged=private_copy(Path(work),"next.json",data)
        os.link(staged,args.output)
    print(json.dumps(result))
    return 0


def main(argv):
    parser = argparse.ArgumentParser(prog="moraine web", description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    preview=commands.add_parser("office-demo",help="start a disposable local office console with MySQL")
    preview.add_argument("--port",type=int,default=8765)
    commands.add_parser("admin-demo",help="exercise the isolated Chinese admin API")
    accounts=commands.add_parser("accounts",help="inspect or revise a private named-account configuration")
    operations=accounts.add_subparsers(dest="operation",required=True)
    for op in ("list","add","rotate","remove"):
        command=operations.add_parser(op)
        command.add_argument("--config",required=True,type=Path)
        if op!="list":
            command.add_argument("--id",required=True,type=int)
            command.add_argument("--output","-o",required=True,type=Path)
        if op=="add":
            command.add_argument("--role",choices=("admin","reader"),required=True)
    credential = commands.add_parser("account-token",help="generate one random 256-bit login credential and its SHA-256 account descriptor")
    credential.add_argument("--id", type=int, required=True)
    credential.add_argument("--role", choices=("admin","reader"), required=True)
    commands.add_parser("demo", help="run the isolated MySQL shop")
    bundle=commands.add_parser("export",help="build a native local API without credentials, SDK or console")
    bundle.add_argument("--project",type=Path,default=Path("."))
    bundle.add_argument("-o","--output",type=Path,required=True)
    bundle.add_argument("--deploy-guide",action="store_true",help="also export editable Linux systemd, nginx and private DB configuration examples")
    deploy = commands.add_parser("serve", help="run a locked admin project behind a verified loopback HTTPS proxy")
    deploy.add_argument("--project", type=Path, default=Path("."))
    deploy.add_argument("--config", type=Path, required=True)
    deploy.add_argument("--mysql-tls",action="store_true",help="explicitly authorize verified MySQL TCP/TLS capability")
    check_config=commands.add_parser("check-config",help="validate private database connection configuration without connecting")
    check_config.add_argument("--project",type=Path,default=Path("."))
    check_config.add_argument("--config",type=Path,required=True)
    check_config.add_argument("--mysql-tls",action="store_true")
    deploy.add_argument("--cert", type=Path, required=True)
    deploy.add_argument("--key", type=Path, required=True)
    deploy.add_argument("--ca", type=Path, help="optional explicitly trusted CA for the startup HTTPS probe")
    deploy.add_argument("--hostname", default="localhost")
    deploy.add_argument("--port", type=int, default=8443)
    docs=commands.add_parser("openapi",help="export checked Chinese admin routes as OpenAPI JSON")
    docs.add_argument("--project",type=Path,default=Path("."))
    docs.set_defaults(check=True,list=False,write=False,openapi=True)
    deploy.add_argument("--storage",type=Path,help="private directory for optional binary attachments")
    deploy.add_argument("--console",action="store_true",help="serve the office UI and OpenAPI on this origin")
    generate = commands.add_parser("routes", help="preview or validate static Chinese shop routes")
    generate.add_argument("--project", type=Path, default=Path("."))
    mode = generate.add_mutually_exclusive_group()
    mode.add_argument("--list",action="store_true",help="list declared business routes and explicit guards as JSON")
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.action == "accounts":return account_revision(args)
        if args.action == "account-token":
            if not 1<=args.id<=255:raise ValueError("account id must be 1–255")
            raw=secrets.token_hex(32)
            descriptor=dict(id=args.id,role=args.role,token_sha256=hashlib.sha256(raw.encode("ascii")).hexdigest())
            # Exact explicit CLI invocation only: do not persist or log this token elsewhere.
            print(json.dumps(dict(account=descriptor,login_token=raw),ensure_ascii=False))
            return 0
        if args.action == "office-demo":return office_demo(args.port)
        if args.action == "admin-demo":return admin_demo()
        if args.action == "export":
            from moraine_deploy import export_api
            return export_api(args,ROOT)
        if args.action == "check-config":
            from moraine_deploy import check_database_config
            return check_database_config(args)
        if args.action == "serve":
            from moraine_deploy import serve
            return serve(args,ROOT)
        if args.action == "openapi":
            print(json.dumps(routes(args),ensure_ascii=False,indent=2))
            return 0
        if args.action == "routes":
            return routes(args)
        with shop() as (binary, config, token, _), server(binary, config) as port:
            user = {"id": 1, "name": "林夏"}
            order = {"id": 100, "user_id": 1, "title": "茶杯", "amount": 1299}
            product = dict(id=7, name="茶杯", stock=3)
            purchase = dict(id=10, user_id=1, product_id=7, quantity=1)
            for method, path, data, expected in [
                ("GET", "/health", None, (200, {"ok": True})),
                ("POST", "/users", user, (201, {"ok": True})),
                ("POST", "/orders", order, (201, {"ok": True})),
                ("POST", "/products", product, (201, {"ok": True})),
                ("POST", "/purchases", purchase, (201, {"ok": True})),
                ("GET", "/products?offset=0", None, (200, [dict(product, stock=2)])),
                ("GET", "/products/available/count?name=%E8%8C%B6%E6%9D%AF&min=0&max=2", None, (200, {"count":1})),
                ("GET", "/products/alerts?min_id=1&low=2&high=10", None, (200, [dict(product, stock=2)])),
                ("GET", "/products/stats?min=0&max=5", None, (200, dict(count=1,sum=2,avg=2,min=2,max=2))),
                ("GET", "/products/range?min=0&max=2", None, (200, [dict(product, stock=2)])),
                ("GET", "/products/available?name=%E8%8C%B6%E6%9D%AF&min=0&max=2", None,
                 (200, [dict(product, stock=2)])),
                ("GET", "/purchases/summary?user_id=1", None, (200, {"count":1, "sum":1})),
                ("GET", "/users/purchases/1", None, (200, [dict(purchase, title="茶杯")])),
                ("GET", "/products/7", None, (200, dict(product, stock=2))),
                ("GET", "/purchases/search?user_id=1&product_id=7&limit=5&offset=0", None,
                 (200, [dict(purchase, title="茶杯")])),
                ("GET", "/purchases?user_id=1", None, (200, [dict(purchase, title="茶杯")])),
                ("GET", "/users/1", None, (200, user)),
                ("GET", "/users", None, (200, [user])),
                ("GET", "/orders?user_id=1", None, (200, [order])),
                ("GET", "/orders/page?user_id=1", None, (200, dict(total=1,page=1,limit=20,offset=0,items=[order]))),
                ("GET", "/orders/100", None, (200, order)),
                ("GET", "/users/with-orders/page", None, (200, dict(total=1,page=1,limit=20,offset=0,items=[dict(user,orders=[order])]))),
                ("GET", "/products/page", None, (200, dict(total=1,page=1,limit=20,offset=0,items=[dict(product,stock=2)]))),
                ("GET", "/purchases/page?user_id=1", None, (200, dict(total=1,page=1,limit=20,offset=0,items=[dict(purchase,title="茶杯")]))),
                ("POST", "/users", dict(id=2, name="小林"), (201, {"ok": True})),
                ("GET", "/users/count", None, (200, {"count":2})),
                ("GET", "/users/search/count?min_id=2", None, (200, {"count":1})),
                ("GET", "/users/search?min_id=1&limit=1", None, (200, [dict(id=2, name="小林")])),
                ("PUT", "/users/2", dict(name="小雨"), (200, {"ok": True})),
                ("GET", "/users/2", None, (200, dict(id=2, name="小雨"))),
                ("DELETE", "/users/2", None, (200, {"ok": True})),
                ("GET", "/users", None, (200, [user])),
            ]:
                status, body = request(port, method, path, token, data)
                print(method, path, status, json.dumps(body, ensure_ascii=False))
                if (status, body) != expected:
                    raise RuntimeError("unexpected HTTP response")
        print("服务已关闭，临时数据库已清理。")
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, http.client.HTTPException) as exc:
        print("web:", exc, file=sys.stderr)
        return 1
