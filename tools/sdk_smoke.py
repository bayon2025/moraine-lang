#!/usr/bin/env python3
"""Run install-free starter, formatter and stdio LSP smoke against this SDK."""
import json
import os
from pathlib import Path
import re
import selectors
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-E","-s","-S","-B","-X","pycache_prefix=/dev/null", str(ROOT / "moraine.py")]
SMOKE_ENV = None


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def cli(cwd, *args, expected=0):
    result = subprocess.run([*CLI, *map(str, args)], cwd=cwd, text=True,
                            capture_output=True, timeout=30, env=SMOKE_ENV)
    require(result.returncode == expected, f"{args[0]} failed ({result.returncode}): {result.stderr}")
    return result.stdout


def smoke_lsp(work, version):
    with subprocess.Popen([*CLI, "lsp"], cwd=work, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0, env=SMOKE_ENV) as child:
        deadline = time.monotonic() + 12
        queue = bytearray()
        selector = selectors.DefaultSelector()
        selector.register(child.stdout, selectors.EVENT_READ)
        try:
            def send(method, params=None, ident=None):
                message = {"jsonrpc": "2.0", "method": method, "params": params or {}}
                if ident is not None:
                    message["id"] = ident
                body = json.dumps(message, ensure_ascii=False).encode("utf-8")
                child.stdin.write(f"Content-Length: {len(body)}\r\n\r\n".encode() + body)

            def fetch(matches):
                while True:
                    split = queue.find(b"\r\n\r\n")
                    if split >= 0:
                        m = re.fullmatch(rb"Content-Length: ([0-9]{1,7})", bytes(queue[:split]))
                        require(m is not None, "invalid LSP response header")
                        length = int(m[1])
                        require(length <= 1_000_000, "too-large LSP frame")
                        if len(queue) >= split + 4 + length:
                            message = json.loads(queue[split+4:split+4+length])
                            del queue[:split+4+length]
                            if matches(message):
                                return message
                            continue
                    remaining = deadline - time.monotonic()
                    require(remaining > 0 and bool(selector.select(remaining)), "LSP response timed out")
                    data = os.read(child.stdout.fileno(), 4096)
                    require(bool(data), "LSP stopped before responding")
                    queue.extend(data)
                    require(len(queue) <= 1_010_000, "LSP buffer limit exceeded")

            send("initialize", {"rootUri": work.as_uri(), "capabilities": {}}, 1)
            hello = fetch(lambda m: m.get("id") == 1)["result"]
            require(hello["serverInfo"]["version"] == version, "wrong LSP version")
            require(hello["capabilities"]["positionEncoding"] == "utf-16", "wrong LSP positions")
            send("initialized")
            uri = (work / "probe.mor").as_uri()
            source = '// 中文语义检查\nexport fn main() -> i32 { return true; }\n'
            send("textDocument/didOpen", {"textDocument": {"uri": uri, "languageId": "moraine",
                                                            "version": 1, "text": source}})
            params = fetch(lambda m: m.get("method") == "textDocument/publishDiagnostics"
                           and m.get("params", {}).get("uri") == uri)["params"]
            require(any("expected i32" in d["message"] and d["range"]["start"]["line"] == 1
                        for d in params["diagnostics"]), "didOpen did not publish the expected type error")
            zh_uri=(work/"中文草稿.zh").as_uri()
            zh='函数 主() 返回 整数\n    设 数量: 整数 = 真\n    返回 数量\n'
            send("textDocument/didOpen", {"textDocument":{"uri":zh_uri,"languageId":"moraine-zh","version":1,"text":zh}})
            result=fetch(lambda m:m.get("method")=="textDocument/publishDiagnostics" and m.get("params",{}).get("uri")==zh_uri)["params"]
            require(any(d["source"]=="moraine-zh" and "expected i32, found bool" in d["message"]
                        and d["range"]["start"]["line"]==1 for d in result["diagnostics"]), "Chinese LSP did not map the expected error")
            send("textDocument/didChange", {"textDocument":{"uri":zh_uri,"version":2},"contentChanges":[{"text":zh.replace("真","1")}]})
            result=fetch(lambda m:m.get("method")=="textDocument/publishDiagnostics" and m.get("params",{}).get("uri")==zh_uri and m["params"].get("version")==2)["params"]
            require(result["diagnostics"]==[] and not (work/"中文草稿.zh").exists(), "Chinese LSP did not recover or wrote the draft")
            send("shutdown", ident=2)
            require(fetch(lambda m: m.get("id") == 2).get("result") is None, "LSP shutdown failed")
            send("exit")
            require(child.wait(timeout=3) == 0, "nonzero LSP exit")
        finally:
            selector.close()
            if child.poll() is None:
                child.kill()


def main():
    global SMOKE_ENV
    with tempfile.TemporaryDirectory(prefix="moraine-sdk-smoke-") as temporary:
        work = Path(temporary).resolve()
        home=work/'home'
        home.mkdir()
        # Preserve only host tool discovery (including explicitly configured
        # LLVM); no user-level SDK/package cache or provider configuration.
        SMOKE_ENV={k:v for k,v in os.environ.items() if k in (
            'PATH','SYSTEMROOT','LANG','LC_ALL','LC_CTYPE','CC','MORAINE_LLVM_LIBRARY',
            'SDKROOT','DEVELOPER_DIR','MACOSX_DEPLOYMENT_TARGET','TMPDIR')}
        SMOKE_ENV.update(HOME=str(home),XDG_CONFIG_HOME=str(home/'config'),
                         XDG_CACHE_HOME=str(home/'cache'),XDG_DATA_HOME=str(home/'data'),
                         PYTHONDONTWRITEBYTECODE='1')
        version = cli(work, "--version").strip().removeprefix("Moraine ")
        require(bool(re.fullmatch(r"[0-9]{1,4}\.[0-9]{1,4}(?:\.[0-9]{1,4})?", version)), "invalid SDK version")
        project = work / "starter"
        cli(work, "project", "init", "--template", "starter", "--project", project)
        cli(work, "project", "init", "--template", "starter", "--project", project, expected=1)
        source = project / "main.mor"
        before = source.read_bytes()
        cli(work, "fmt", "--check", source)
        cli(work, "fmt", source)
        require(source.read_bytes() == before, "formatter changed the canonical starter")
        cli(work, "project", "lock", "--project", project)
        cli(work, "project", "check", "--locked", "--project", project)
        cli(work, "project", "build", "--locked", "--project", project)
        require(cli(work, "project", "run", "--locked", "--project", project) ==
                "Moraine SDK ready\n", "unexpected starter stdout")
        require("PASS starter-output" in cli(work, "project", "test", "--locked", "--project", project),
                "starter manifest test did not run")
        # Real user edit, stale lock rejection, typed diagnostic, and recovery.
        old_lock=(project/'moraine.lock').read_bytes()
        source.write_bytes(before.replace(b'Moraine SDK ready',b'Moraine SDK edited'))
        require(source.read_bytes()!=before,"starter edit did not apply")
        cli(work,"project","check","--locked","--project",project,expected=1)
        require((project/'moraine.lock').read_bytes()==old_lock,"stale check changed lock")
        edited=source.read_bytes()
        source.write_text('export fn main() -> i32 { return true; }\n',encoding='utf-8')
        cli(work,"project","check","--project",project,expected=1)
        require((project/'moraine.lock').read_bytes()==old_lock,"diagnostic changed lock")
        source.write_bytes(edited)
        cli(work,"project","lock","--project",project)
        require(cli(work,"project","run","--locked","--project",project)=="Moraine SDK edited\n",
                "edited starter did not run")
        chinese=work/'hello.zh'
        chinese.write_text('函数 主() 返回 整数\n    输出 "你好😀é👩‍💻"\n    返回 0\n',encoding='utf-8')
        cli(work,"zh","check",chinese)
        require(cli(work,"zh","run",chinese)=="你好😀é👩‍💻\n","Chinese UTF-8 output mismatch")
        smoke_lsp(work, version)
    print(f"Moraine SDK {version}: starter, lock, fmt, native build/run/test and stdio LSP passed; isolated HOME, edit/error/recovery and Chinese UTF-8/draft diagnostics passed")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.TimeoutExpired, KeyError, ValueError) as exc:
        print(f"sdk smoke: {exc}", file=sys.stderr)
        sys.exit(1)
