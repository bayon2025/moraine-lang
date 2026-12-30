#!/usr/bin/env python3
"""Create an isolated starter or export verified ordinary SDK extension archives."""
import argparse
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = {
    "web": "web/provider",
    "orm": "orm",
    "pricing": "zh-module-library",
    "records": "json-service/provider",
    "recordcrud": "record-crud/provider",
    "mysqlrecords": "mysql-records/provider",
    "desktopcanvas": "desktop-canvas/provider",
    "modelclient": "model-client/provider",
    "modelsettings": "configured-desktop/settings",
    "petdemo": "configured-desktop/pet",
}
EXAMPLES = {"api": "json-service", "crud": "record-crud", "mysql": "mysql-records",
            "desktop": "desktop-canvas", "chat": "configured-desktop"}
STARTERS = {**{name: path + "/app" for name, path in EXAMPLES.items()},
            **{"zh-" + name: path + "/zh-app" for name, path in EXAMPLES.items()},
            "zh-web": "web/zh-app", "zh-shop": "web/shop", "zh-admin": "web/admin", "zh-office": "web/admin",
            "zh-orm": "orm/zh-app",
            "zh-crud-dev": "record-crud/zh-dev-app",
            "zh-rest-dev": "record-crud/zh-rest-dev-app"}
DIRECT_STARTERS = {
    "zh-direct-codec": ("codec.zh", "directcodec", ["heap"]),
    "zh-direct-http": ("http.zh", "directhttp", ["heap", "stdout", "stderr", "net.loopback"]),
    "zh-direct-sqlite": ("sqlite.zh", "directdb", ["heap", "db.local"]),
}
TEMPLATES = sorted(set(STARTERS) | set(DIRECT_STARTERS) | {"starter", "zh-hello", "zh-records", "zh-collections", "zh-filter", "zh-objects"})



def cli(*args):
    return subprocess.run([sys.executable, "-E","-s","-S","-B","-X","pycache_prefix=/dev/null", str(ROOT / "moraine.py"), *map(str, args)],
                          cwd=ROOT, check=True, capture_output=True, timeout=60).stdout


def manifest(path):
    return json.loads((path / "moraine.json").read_text(encoding="utf-8"))


def export(name, directory, work, visiting=()):
    if name in visiting:
        raise ValueError("cycle in SDK extension catalog")
    source = ROOT / "examples" / PACKAGES[name]
    if name == "orm":
        archive = directory / "orm.morpkg"
        if not archive.exists():
            cli("orm", "generate", source / "models.json", "-o", work / "models")
            shutil.copyfile(work / "models/orm.morpkg", archive)
        return [archive]
    if name == "pricing":
        author = source
        source = work / "pricing"
        source.mkdir()
        shutil.copyfile(author / "pricing.json", source / "moraine.json")
        (source / "lib.mor").write_bytes(cli("zh", "transpile", author / "lib.zh"))
    cfg = manifest(source)
    if cfg["name"] != name:
        raise ValueError("SDK extension name mismatch")
    archive = directory / (name + ".morpkg")
    deps = cfg.get("dependencies", {})
    children = {}
    for alias, dep in deps.items():
        child = dep["path"].split("/")[-1]
        children[alias] = export(child, directory, work, (*visiting, name))
    closure = list(dict.fromkeys(path for paths in children.values() for path in paths))
    if not archive.exists():
        if deps:
            source_copy = work / name
            shutil.copytree(source, source_copy)
            for alias, paths in children.items():
                cli("package", "install", "--project", source_copy, "--alias", alias, *paths)
            source = source_copy
        cli("package", "pack", "--project", source, "-o", archive)
        cli("package", "verify", archive)
    return [archive, *closure]



def publish(staged, target):
    # Refuse even an existing empty destination. Publish only a fully locked
    # project (or complete archive set) and never overwrite user files.
    staged.chmod(0o700)
    target.mkdir(mode=0o700)
    try:
        os.replace(staged, target)
    except OSError:
        try:
            target.rmdir()
        except OSError:
            pass
        raise


def catalog():
    for name, path in PACKAGES.items():
        source = ROOT / "examples" / path
        if name == "orm":
            yield name, json.loads((source / "models.json").read_text(encoding="utf-8"))["version"]
        else:
            cfg = json.loads((source / "pricing.json").read_text(encoding="utf-8")) if name == "pricing" else manifest(source)
            yield name, cfg["package_version"]


def office(project):
    models=project/"models.json"
    schema=json.loads(models.read_text())
    schema["version"]="0.17.0"
    schema["models"].append(dict(name="GrantRow",zh="授权",table="team_grants",objects=True,
        queries=[dict(name="scopes",zh="账号授权列表",where=["id"],sort="team_id",order="asc"),
                 dict(name="all_grants",zh="全部授权列表",where=[],sort="team_id",order="asc")],fields=[
        dict(name="team_id",zh="团队编号",type="i32",references="Team"),
        dict(name="note",zh="说明",type="text")]))
    schema["models"].append(dict(name="Attachment",zh="附件",table="attachments",objects=True,find_json=True,fields=[
        dict(name="team_id",zh="团队编号",type="i32",references="Team"),
        dict(name="filename",zh="文件名",type="text"),
        dict(name="payload",zh="内容",type="text")]))
    models.write_text(json.dumps(schema,ensure_ascii=False,indent=2)+"\n")
    config=manifest(project)
    config["name"]="office"
    config["dependencies"]["orm"]["version"]=schema["version"]
    (project/"moraine.json").write_text(json.dumps(config,indent=2)+"\n")
    source=project/"main.zh"
    files=(ROOT/"examples/web/office/files.zh").read_text()
    text='导入 数字 "std:jsonwrite"\n导入 编码 "std:bytes"\n'+source.read_text()
    for marker in ["# moraine web routes begin","    设 团队探针:","且 探测表(连接, 成员探针)"]:
        if text.count(marker)!=1:raise ValueError("office template marker mismatch: "+marker)
    # Office writes include an actor and an audit entry in the same transaction.
    start=text.index('接口 修改 "/members/:id"')
    end=text.index('接口 获取 "/members"',start)
    text=text[:start]+text[end:]
    text=text.replace('函数 加入团队(连接: 整数, 成员号:', '函数 加入团队(连接: 整数, 操作人: 整数, 成员号:')
    text=text.replace('    返回 成功(行数)\n\n接口 提交 "/members"', '    返回 记录成员变更(连接, 操作人, 成员号, 0, 团队号)\n\n接口 提交 "/members"')
    text=text.replace('加入团队(成员.编号', '加入团队(请求.账号编号(), 成员.编号')
    text=text.replace('接口 提交 "/members" 创建成员\n    使用 登录验证\n    使用 管理员验证\n',
                      '接口 提交 "/members" 创建成员\n    使用 登录验证\n    使用 管理员验证\n    若 请求.账号编号() <= 0\n        返回 成功(请求.错误(403))\n')
    # Resolve reader grants and scoped records in the same InnoDB snapshot.
    text=text.replace("    常量 处理 = 业务(请求, 连接)", """    若 !请求.管理员() 且 数据库.开始事务(连接) != 0
        常量 退回 = 数据库.归还连接(池, 连接)
        返回 请求.错误(503)
    常量 处理 = 业务(请求, 连接)
    若 !请求.管理员()
        常量 结束 = 数据库.回滚(连接)""")
    # Only administrators may list arbitrary teams, members or parent records.
    text=text.replace('使用 权限验证("团队查看")','使用 管理员验证')
    text=text.replace('查询团队成员\n    使用 登录验证\n    使用 管理员验证',
                      '查询团队成员\n    使用 登录验证\n    若 !可查看(请求, 连接, 编号)\n        返回 成功(请求.错误(403))')
    text=text.replace("# moraine web routes begin",files+"\n# moraine web routes begin")
    text=text.replace("    设 团队探针:",'    设 附件探针: 文本 = 文本()\n    若 !追加文本(附件探针, "SELECT id FROM attachments LIMIT 1")\n        返回 假\n    设 审计探针: 文本 = 文本()\n    若 !追加文本(审计探针, "SELECT id FROM member_audit LIMIT 1")\n        返回 假\n    设 团队探针:')
    text=text.replace("且 探测表(连接, 成员探针)","且 探测表(连接, 成员探针) 且 探测表(连接, 附件探针) 且 探测表(连接, 审计探针)")
    source.write_text(text)



def enable_mysql_tls(project):
    """Explicit template option. The default remains private local socket only."""
    config=manifest(project)
    if "db.mysql.tls" in config["capabilities"]:
        raise ValueError("template already grants MySQL TLS")
    config["capabilities"].append("db.mysql.tls")
    (project/"moraine.json").write_text(json.dumps(config,ensure_ascii=False,indent=2)+"\n")
    source=project/"main.zh"
    text=source.read_text(encoding="utf-8")
    start=text.index("函数 建池(内容: 借用 文本)")
    end=text.index("\n函数 ",start+1)
    # An explicitly TLS-capable project can use its private socket for local
    # development, or verified TCP for deployment; no fallback between modes.
    replacement="""函数 数据库端口(内容: 借用 文本, 偏移: 无符号整数) 返回 结果<整数, 字节>
    匹配 解析.读取整数(内容, 偏移, 字节数(内容))
        成功 值
            若 值 < 1 或 值 > 65535
                返回 失败<整数, 字节>(2u8)
            返回 成功<整数, 字节>(值)
        失败 原因
            返回 失败<整数, 字节>(2u8)

函数 检查数据库配置(内容: 借用 文本) 返回 结果<整数, 字节>
    若 !解析.验证(内容, 字节数(内容))
        返回 失败<整数, 字节>(1u8)
    设 Socket键: 文本 = 文本()
    若 !追加文本(Socket键, "socket")
        返回 失败<整数, 字节>(1u8)
    设 主机键: 文本 = 文本()
    若 !追加文本(主机键, "host")
        返回 失败<整数, 字节>(1u8)
    设 端口键: 文本 = 文本()
    若 !追加文本(端口键, "port")
        返回 失败<整数, 字节>(1u8)
    设 证书键: 文本 = 文本()
    若 !追加文本(证书键, "ca")
        返回 失败<整数, 字节>(1u8)
    常量 Socket位 = 解析.查找字段(内容, 0u32, 字节数(内容), 借用 Socket键)
    常量 主机位 = 解析.查找字段(内容, 0u32, 字节数(内容), 借用 主机键)
    常量 端口位 = 解析.查找字段(内容, 0u32, 字节数(内容), 借用 端口键)
    常量 证书位 = 解析.查找字段(内容, 0u32, 字节数(内容), 借用 证书键)
    常量 缺失 = 解析.字段缺失()
    设 账号 = 尝试 网页.配置文本(内容, "user")
    设 密码 = 尝试 网页.配置文本(内容, "password")
    设 库名 = 尝试 网页.配置文本(内容, "schema")
    若 字节数(账号) == 0u32 或 字节数(密码) == 0u32 或 字节数(库名) == 0u32
        返回 失败<整数, 字节>(1u8)
    若 Socket位 < 字节数(内容) 且 主机位 == 缺失 且 端口位 == 缺失 且 证书位 == 缺失
        设 地址 = 尝试 网页.配置文本(内容, "socket")
        若 字节数(地址) == 0u32
            返回 失败<整数, 字节>(2u8)
        返回 成功<整数, 字节>(1)
    若 Socket位 == 缺失 且 主机位 < 字节数(内容) 且 端口位 < 字节数(内容) 且 证书位 < 字节数(内容)
        设 主机 = 尝试 网页.配置文本(内容, "host")
        设 证书 = 尝试 网页.配置文本(内容, "ca")
        常量 端口: 整数 = 尝试 数据库端口(内容, 端口位)
        若 字节数(主机) == 0u32 或 字节数(证书) == 0u32 或 端口 < 1 或 端口 > 65535
            返回 失败<整数, 字节>(2u8)
        返回 成功<整数, 字节>(2)
    返回 失败<整数, 字节>(2u8)

函数 建池(内容: 借用 文本) 返回 结果<整数, 字节>
    常量 方式: 整数 = 尝试 检查数据库配置(内容)
    设 账号 = 尝试 网页.配置文本(内容, "user")
    设 密码 = 尝试 网页.配置文本(内容, "password")
    设 库名 = 尝试 网页.配置文本(内容, "schema")
    若 方式 == 1
        设 地址 = 尝试 网页.配置文本(内容, "socket")
        返回 成功(数据库.创建连接池(地址, 账号, 密码, 库名, 1))
    设 主机 = 尝试 网页.配置文本(内容, "host")
    设 证书 = 尝试 网页.配置文本(内容, "ca")
    设 端口键: 文本 = 文本()
    若 !追加文本(端口键, "port")
        返回 失败<整数, 字节>(1u8)
    常量 端口位 = 解析.查找字段(内容, 0u32, 字节数(内容), 借用 端口键)
    常量 端口: 整数 = 尝试 数据库端口(内容, 端口位)
    返回 成功(数据库.创建加密连接池(主机, 端口, 证书, 账号, 密码, 库名, 1))
"""
    text='导入 解析 "std:json"\n'+text[:start]+replacement+text[end:]
    marker="        成功 内容\n            匹配 网页.读取账号(内容)"
    if text.count(marker)!=1:
        raise ValueError("database configuration startup marker mismatch")
    text=text.replace(marker,"        成功 内容\n            匹配 检查数据库配置(内容)\n                成功 方式\n                    若 方式 < 1 或 方式 > 2\n                        返回 3\n                失败 错误\n                    返回 3\n            匹配 网页.读取账号(内容)")
    source.write_text(text,encoding="utf-8")

def run(argv=None):
    parser = argparse.ArgumentParser(prog="moraine quickstart", description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list", help="list exact bundled extensions and project templates")
    p = commands.add_parser("export", help="export a package and its dependency archives (no code executed)")
    p.add_argument("name", choices=sorted(PACKAGES))
    p.add_argument("directory", type=Path)
    p = commands.add_parser("create", help="create a new locked project; no native build or run")
    p.add_argument("template", choices=TEMPLATES)
    p.add_argument("directory", type=Path)
    p.add_argument("--port", type=int, help="listen port (0 or 1024–65535) for web, shop or development service templates")
    p.add_argument("--responses",action="store_true",help="add shared response helpers (zh-web, zh-admin, zh-shop)")
    p.add_argument("--mysql-tls", action="store_true", help="explicitly enable TLS-capable MySQL configuration (zh-admin/zh-office only)")
    args = parser.parse_args(argv)
    if args.action=="create" and args.responses and args.template not in ("zh-web","zh-admin","zh-shop"):
        parser.error("--responses requires zh-web, zh-admin or zh-shop")
    if args.action=="create" and args.mysql_tls and args.template not in ("zh-admin","zh-office"):
        parser.error("--mysql-tls is only for zh-admin and zh-office")
    if args.action == "create" and args.port is not None:
        if args.template not in ("zh-crud-dev", "zh-rest-dev", "zh-web", "zh-shop", "zh-admin", "zh-office"):
            parser.error("--port is only for zh-crud-dev, zh-rest-dev, zh-web, zh-shop, zh-admin and zh-office")
        if args.port != 0 and not 1024 <= args.port <= 65535:
            parser.error("--port must be 0 or 1024–65535")
    if args.action == "list":
        print("Extensions (name@version):")
        for name, version in catalog():
            print(f"  {name}@{version}")
        print("Templates: " + ", ".join(TEMPLATES))
        return
    target = args.directory.parent.resolve(strict=True) / args.directory.name
    if target.exists() or target.is_symlink():
        raise ValueError("destination must not exist")
    if target == ROOT or ROOT in target.parents:
        raise ValueError("keep projects and exports outside the SDK")
    with tempfile.TemporaryDirectory(prefix=".moraine-quickstart-", dir=target.parent) as td:
        work = Path(td)
        archives = work / "archives"
        archives.mkdir()
        if args.action == "export":
            export(args.name, archives, work)
            for archive in sorted(archives.glob("*.morpkg")):
                print(cli("package", "verify", archive).decode().strip())
            publish(archives, target)
        else:
            project = work / "project"
            name = target.name.lower()
            if not re.fullmatch(r"[a-z][a-z0-9_-]{0,62}", name):
                name = "app"
            if args.template == "starter":
                cli("project", "init", "--template", "starter", "--name", name, "--project", project)
            elif args.template in ("zh-hello", "zh-records", "zh-collections", "zh-filter", "zh-objects"):
                project.mkdir(mode=0o700)
                example = args.template.removeprefix("zh-")+".zh"
                shutil.copyfile(ROOT / "examples/chinese" / example, project / "main.zh")
                (project / "moraine.json").write_text(json.dumps({"version": 1, "name": name,
                    "entry": "main.mor", "capabilities": ["heap", "stdout", "stderr"]})+"\n", encoding="utf-8")
            elif args.template in DIRECT_STARTERS:
                source, name, caps = DIRECT_STARTERS[args.template]
                project.mkdir(mode=0o700)
                shutil.copyfile(ROOT / "examples" / "zh-direct-stdlib" / source, project / "main.zh")
                (project / "moraine.json").write_text(json.dumps({"version": 1, "name": name,
                    "entry": "main.mor", "capabilities": caps})+"\n", encoding="utf-8")
            else:
                source = ROOT / "examples" / STARTERS[args.template]
                shutil.copytree(source, project)
                if args.template=="zh-office":office(project)
                if args.mysql_tls:enable_mysql_tls(project)
            if args.responses:
                (project/"公共").mkdir()
                shutil.copyfile(ROOT/"examples/web/responses.zh",project/"公共/响应.zh")
                entry=project/"main.zh"
                text=entry.read_text(encoding="utf-8")
                boundary=text.index("\n\n")
                text=text[:boundary]+'\n引入 "公共/响应.zh"\n注册响应 统一响应'+text[boundary:]
                if args.template=="zh-web":
                    start=text.index('    若 请求.匹配路径("/health")')
                    text=text[:start]+'''    若 请求.匹配路径("/demo")
        若 请求.请求方法() != 1
            返回 请求.拒绝方法(1)
        设 用户资料 = JSON.构建({"id": 1, "name": "张三"})
        返回 成功响应(请求, 用户资料)
    若 请求.匹配路径("/denied")
        返回 失败响应(请求, 401, 10001, "请先登录")
'''+text[start:]
                entry.write_text(text,encoding="utf-8")
            if args.port is not None:
                entry = project / "main.zh"
                source_text = entry.read_text(encoding="utf-8")
                if args.template in ("zh-web", "zh-shop", "zh-admin", "zh-office"):
                    old, new = "网页.监听(0)", f"网页.监听({args.port})"
                else:
                    old, new = "(8765, 100000, 允许修改)", f"({args.port}, 100000, 允许修改)"
                if source_text.count(old) != 1:
                    raise ValueError("development template port marker mismatch")
                entry.write_text(source_text.replace(old, new), encoding="utf-8")
            for alias, dep in manifest(project).get("dependencies", {}).items():
                name = dep["path"].split("/")[-1]
                if args.template in ("zh-shop", "zh-admin", "zh-office") and name == "orm":
                    cli("orm", "generate", project / "models.json", "-o", work / "models")
                    paths = [work / "models/orm.morpkg"]
                else:
                    paths = export(name, archives, work)
                cli("package", "install", "--project", project, "--alias", alias, *paths)
            if args.template=="zh-office":
                (project/"main.mor").write_text("export fn main()->i32{return 0;}\n")
                cli("project","lock","--project",project)
                cli("web","routes","--write","--project",project)
            if (project / "main.zh").exists():
                (project / "main.mor").write_bytes(cli("zh", "lower", "--project", project, project / "main.zh"))
            if args.template in ("zh-shop", "zh-admin", "zh-office"):
                shutil.copyfile(work / "models/schema.sql", project / "schema.sql")
            if args.template in ("zh-admin","zh-office"):
                sys.path.insert(0,str(ROOT))
                from moraine_deploy import database_example
                (project/"database.socket.example.json").write_bytes(database_example(False))
                if args.mysql_tls:(project/"database.tls.example.json").write_bytes(database_example(True))
            if args.template=="zh-office":
                with (project/"schema.sql").open("a") as sql:
                    sql.write("""
ALTER TABLE team_grants DROP PRIMARY KEY, ADD PRIMARY KEY (id,team_id);
CREATE TABLE member_audit (
 id BIGINT AUTO_INCREMENT PRIMARY KEY,
 actor INT NOT NULL, member_id INT NOT NULL, old_team INT NOT NULL, new_team INT NOT NULL,
 created_at TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP(6),
 created_at_us BIGINT NOT NULL DEFAULT (CAST(UNIX_TIMESTAMP(CURRENT_TIMESTAMP(6))*1000000 AS SIGNED)),
 INDEX member_history (member_id,id)
) ENGINE=InnoDB;
CREATE TABLE grant_audit (
 id BIGINT AUTO_INCREMENT PRIMARY KEY,
 actor INT NOT NULL, account_id INT NOT NULL, team_id INT NOT NULL,
 created_at TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;
CREATE TABLE team_epochs (
 id INT AUTO_INCREMENT PRIMARY KEY,
 team_id INT UNIQUE NOT NULL,
 FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE CASCADE
) ENGINE=InnoDB;
CREATE TRIGGER new_team AFTER INSERT ON teams FOR EACH ROW
 INSERT INTO team_epochs(team_id) VALUES (NEW.id);
""")
            cli("project", "lock", "--project", project)
            cli("project", "check", "--locked", "--project", project)
            publish(project, target)
    print(f"Ready: {target}")


def main(argv=None):
    try:
        run(argv)
        return 0
    except subprocess.CalledProcessError as exc:
        print("quickstart: " + exc.stderr.decode(errors="replace").strip(), file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        print(f"quickstart: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
