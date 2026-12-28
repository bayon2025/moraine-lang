#!/usr/bin/env python3
"""Create an isolated starter or export verified ordinary SDK extension archives."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = {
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
            "zh-crud-dev": "record-crud/zh-dev-app",
            "zh-rest-dev": "record-crud/zh-rest-dev-app"}
DIRECT_STARTERS = {
    "zh-direct-codec": ("codec.zh", "directcodec", ["heap"]),
    "zh-direct-http": ("http.zh", "directhttp", ["heap", "stdout", "stderr", "net.loopback"]),
    "zh-direct-sqlite": ("sqlite.zh", "directdb", ["heap", "db.local"]),
}
TEMPLATES = sorted(set(STARTERS) | set(DIRECT_STARTERS))



def cli(*args):
    return subprocess.run([sys.executable, str(ROOT / "moraine.py"), *map(str, args)],
                          cwd=ROOT, check=True, capture_output=True, timeout=60).stdout


def manifest(path):
    return json.loads((path / "moraine.json").read_text(encoding="utf-8"))


def export(name, directory, work, visiting=()):
    if name in visiting:
        raise ValueError("cycle in SDK extension catalog")
    source = ROOT / "examples" / PACKAGES[name]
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
    p.add_argument("--port", type=int, help="listen port (0 or 1024–65535) for zh-crud-dev or zh-rest-dev")
    args = parser.parse_args(argv)
    if args.action == "create" and args.port is not None:
        if args.template not in ("zh-crud-dev", "zh-rest-dev"):
            parser.error("--port is only for zh-crud-dev and zh-rest-dev")
        if args.port != 0 and not 1024 <= args.port <= 65535:
            parser.error("--port must be 0 or 1024–65535")
    if args.action == "list":
        print("Extensions (name@version):")
        for name, path in PACKAGES.items():
            print(f"  {name}@{manifest(ROOT / 'examples' / path)['package_version']}")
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
            if args.template in DIRECT_STARTERS:
                source, name, caps = DIRECT_STARTERS[args.template]
                project.mkdir(mode=0o700)
                shutil.copyfile(ROOT / "examples" / "zh-direct-stdlib" / source, project / "main.zh")
                (project / "moraine.json").write_text(json.dumps({"version": 1, "name": name,
                    "entry": "main.mor", "capabilities": caps})+"\n", encoding="utf-8")
            else:
                source = ROOT / "examples" / STARTERS[args.template]
                shutil.copytree(source, project)
            if args.port is not None:
                entry = project / "main.zh"
                source_text = entry.read_text(encoding="utf-8")
                old = "(8765, 100000, 允许修改)"
                if source_text.count(old) != 1:
                    raise ValueError("development template port marker mismatch")
                entry.write_text(source_text.replace(old, f"({args.port}, 100000, 允许修改)"), encoding="utf-8")
            if (project / "main.zh").exists():
                (project / "main.mor").write_bytes(cli("zh", "lower", "--project", project, project / "main.zh"))
            for alias, dep in manifest(project).get("dependencies", {}).items():
                name = dep["path"].split("/")[-1]
                paths = export(name, archives, work)
                cli("package", "install", "--project", project, "--alias", alias, *paths)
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
