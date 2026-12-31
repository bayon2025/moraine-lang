"""Only trusted SDK frontends. Never discover executable code in a project."""
from functools import lru_cache
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
import argparse
import subprocess

ROOT = Path(__file__).resolve().parent / "extensions"
FRONTENDS = {"zh": ".zh"}


def for_suffix(suffix):
    return next((name for name, ext in FRONTENDS.items() if ext == suffix), None)


def entry(name):
    if name not in FRONTENDS:
        raise ValueError("unknown frontend")
    return ROOT / name / "frontend.py"


@lru_cache(maxsize=None)
def load(name):
    path = entry(name)
    if not path.is_file():
        raise ValueError(f"frontend '{name}' is not installed ({path})")
    key = "_moraine_frontend_" + name
    spec = spec_from_file_location(key, path)
    plugin = module_from_spec(spec)
    sys.modules[key] = plugin
    try:
        spec.loader.exec_module(plugin)
        if (getattr(plugin, "FRONTEND_API", None) != 1 or
                not all(callable(getattr(plugin, hook, None)) for hook in ("main", "diagnostics"))):
            raise ValueError(f"incompatible frontend '{name}' (requires API 1)")
    except Exception:
        sys.modules.pop(key, None)
        raise
    return plugin


def dispatch(argv):
    if argv == ["frontend", "list"]:
        for name, suffix in FRONTENDS.items():
            print(name, suffix, "installed" if entry(name).is_file() else "missing")
        return 0
    try:
        plugin = load(argv[0])
    except (ImportError, OSError, SyntaxError, ValueError) as err:
        print("moraine:", err, file=sys.stderr)
        return 1
    return plugin.main(argv[1:])


def new_project(argv):
    parser = argparse.ArgumentParser(prog="moraine new", description="Create a locked project outside the SDK.")
    parser.add_argument("directory")
    templates = parser.add_mutually_exclusive_group()
    templates.add_argument("--zh", dest="template", action="store_const", const="zh-hello",
                           help="start with the Chinese frontend")
    templates.add_argument("--template", help="see moraine quickstart list")
    parser.add_argument("--port", type=int, help="local server port for web, shop or development service templates")
    parser.add_argument("--responses", action="store_true", help="create shared JSON response helpers in 公共/响应.zh")
    parser.add_argument("--mysql-tls", action="store_true", help="enable explicit verified MySQL TCP/TLS configuration in zh-admin or zh-office")
    args = parser.parse_args(argv)
    port = [] if args.port is None else ["--port", str(args.port)]
    database = ["--mysql-tls"] if args.mysql_tls else []
    if args.responses:database.append("--responses")
    return subprocess.call([sys.executable, "-E","-s","-S","-B","-X","pycache_prefix=/dev/null", str(ROOT.parent / "tools/quickstart.py"),
                            "create", args.template or "starter", *port, *database, "--", args.directory])


def run_project(argv, native):
    """Use the matching frontend for the manifest entry, retaining its run policy."""
    from moraine_packages import read_json, valid_config

    parser = argparse.ArgumentParser(prog="moraine run", allow_abbrev=False,
        description="Run a locked project. Use --prepare to refresh a changed frontend entry first.")
    parser.add_argument("--project", type=Path, default=Path("."))
    parser.add_argument("--prepare", action="store_true")
    for flag in ("serve", "connect", "desktop", "private-read", "mysql-tls", "directory", "file-write", "env-read", "spawn"):
        parser.add_argument("--" + flag, action="store_true")
    split = argv.index("--") if "--" in argv else len(argv)
    args = parser.parse_args(argv[:split])
    passthrough = argv[split + 1:]
    permissions = ["--" + key.replace("_", "-") for key, enabled in vars(args).items()
                   if key not in ("project", "prepare") and enabled]
    try:
        if args.project.is_symlink():
            raise ValueError("project root cannot be a symbolic link")
        root = args.project.resolve(strict=True)
        config = read_json(root / "moraine.json")
        valid_config(config)
        entry_path = root / config["entry"]
        options = ["--project", str(root), "--locked"]
        for name, suffix in FRONTENDS.items():
            source = entry_path.with_suffix(suffix)
            if source.exists() or source.is_symlink():
                plugin = load(name)
                if args.prepare:
                    result = plugin.main(["prepare", *options, str(source)])
                    if result:
                        return result
                return plugin.main(["run", *options, *permissions,
                                    *("--arg=" + value for value in passthrough), str(source)])
        if permissions or args.prepare:
            parser.error("frontend options require a matching frontend source")
        return native(["run", *options, "--", *passthrough])
    except (ImportError, OSError, SyntaxError, ValueError) as err:
        print("moraine run:", err, file=sys.stderr)
        return 1
