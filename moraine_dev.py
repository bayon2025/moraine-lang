"""Local edit/build/restart loop for trusted locked projects."""
import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from moraine_frontends import FRONTENDS
from moraine_packages import read_json, valid_config

CLI = [sys.executable, "-E","-s","-S","-B","-X","pycache_prefix=/dev/null", str(Path(__file__).resolve().with_name("moraine.py"))]
FLAGS = {"serve": "net.loopback", "connect": "net.loopback.client",
         "private-read": "file.private.read", "mysql-tls": "db.mysql.tls",
         "desktop": "ui.desktop"}


def log(message):
    print("moraine dev: " + message, file=sys.stderr, flush=True)


def snapshot(root):
    files = {}
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "node_modules"]
        for name in names:
            p = Path(base) / name
            if (p.suffix not in (".mor", *FRONTENDS.values()) and
                    name not in ("moraine.json", "moraine.lock", "routes.json")):
                continue
            try:
                s = p.lstat()
            except FileNotFoundError:
                continue
            files[p] = (s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    return files


def stop(child, workers=False):
    if child is not None and child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=7 if workers else 3)
        except subprocess.TimeoutExpired:
            if workers:
                # watch() starts an isolated process group; never leave owned worker descendants.
                try:os.killpg(child.pid,signal.SIGKILL)
                except ProcessLookupError:pass
            else:child.kill()
            child.wait()


def watch(root, config, frontend, program_args):
    entry = root / config["entry"]
    binary = root / ".moraine" / config["name"]
    options = ["--locked", "--project", str(root)]
    child = None
    workers = "task.worker" in config.get("capabilities", [])
    closing = False

    def shutdown(*_):
        nonlocal closing
        closing = True

    previous = {sig: signal.signal(sig, shutdown) for sig in (signal.SIGINT, signal.SIGTERM)}
    seen = None
    try:
        while not closing:
            if child is not None and child.poll() is not None:
                log(f"程序退出，状态码 {child.returncode}，等待保存")
                child = None
            current = snapshot(root)
            if seen == current:
                time.sleep(0.25)
                continue
            time.sleep(0.2)
            if closing or current != snapshot(root):
                continue
            seen = current
            log("正在构建")
            try:
                if read_json(root / "moraine.json") != config:
                    raise ValueError("项目清单已变化，请检查权限后重新启动 dev")
                if frontend:
                    source = entry.with_suffix(FRONTENDS[frontend])
                    if (root / "routes.json").exists():
                        subprocess.run([*CLI, "web", "routes", "--check", "--project", str(root)], check=True)
                    subprocess.run([*CLI, frontend, "prepare", *options, str(source)], check=True)
                    # prepare can atomically replace these two files. Keep all
                    # other pre-build stamps so concurrent saves are retried.
                    prepared = snapshot(root)
                    for path in (entry, root / "moraine.lock"):
                        if path in prepared:
                            seen[path] = prepared[path]
                if closing or seen != snapshot(root):
                    continue
                result = subprocess.run([*CLI, "project", "build", *options],
                                        stdout=subprocess.PIPE, check=True)
                if (closing or seen != snapshot(root) or
                        read_json(root / "moraine.json") != config):
                    continue
                if result.stdout.splitlines()[-1:] != [os.fsencode(binary)] or binary.is_symlink():
                    raise ValueError("构建输出路径不符")
                stop(child, workers)
                if closing:
                    break
                child = subprocess.Popen([str(binary), *program_args], start_new_session=True)
                log(f"已启动 PID {child.pid}，等待保存")
            except (OSError, ValueError, subprocess.CalledProcessError) as exc:
                if not isinstance(exc, subprocess.CalledProcessError):
                    log(str(exc))
                log("更新失败，等待修正后保存")
    finally:
        stop(child, workers)
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    return 0


def main(argv):
    parser = argparse.ArgumentParser(prog="moraine dev", allow_abbrev=False,
        description="监听可信项目，锁定构建成功后重启程序。程序参数放在 -- 后。")
    parser.add_argument("--project", type=Path, default=Path("."))
    for flag, cap in FLAGS.items():
        parser.add_argument("--" + flag, action="store_true", help=cap)
    split = argv.index("--") if "--" in argv else len(argv)
    args = parser.parse_args(argv[:split])
    try:
        if args.project.is_symlink():
            raise ValueError("项目根目录不能是符号链接")
        root = args.project.resolve(strict=True)
        config = read_json(root / "moraine.json")
        valid_config(config)
        caps = config.get("capabilities", [])
        for flag, cap in FLAGS.items():
            if getattr(args, flag.replace("-", "_")) != (cap in caps):
                raise ValueError(f"请核对清单权限 {cap} 和 --{flag}")
        if args.serve and (args.connect or args.desktop):
            raise ValueError("--serve 不能与 --connect 或 --desktop 同用")
        entry = root / config["entry"]
        frontend = next((name for name, suffix in FRONTENDS.items()
                         if os.path.lexists(entry.with_suffix(suffix))), None)
        return watch(root, config, frontend, argv[split + 1:])
    except (ValueError, OSError) as exc:
        log(str(exc))
        return 1
