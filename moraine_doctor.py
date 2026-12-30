"""Read-only host/toolchain diagnosis; no installer, emulator boot or IDE launch."""
import argparse
import glob
import json
import os
import platform
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TIMEOUT = 5
TRUSTED = ("/usr/bin", "/bin", "/usr/sbin", "/sbin", "/usr/lib", "/usr/lib64",
           "/lib", "/lib64", "/Library/Developer/CommandLineTools",
           "/Applications/Xcode.app/Contents/Developer")


def trust_issue(path):
    """Explain strict system provenance checks; never execute an untrusted path."""
    try:
        resolved = Path(path).resolve(strict=True)
        info = resolved.stat()
        if not any(resolved.is_relative_to(Path(root)) for root in TRUSTED):
            return "resolved path is outside trusted system directories"
        if not stat.S_ISREG(info.st_mode):
            return "resolved path is not a regular file"
        if info.st_uid != 0 or info.st_mode & 0o022:
            return "file is not root-owned and protected against group/other writes"
        for parent in resolved.parents:
            info = parent.stat()
            if info.st_uid != 0 or info.st_mode & 0o022:
                return "an ancestor directory is not root-owned and protected against group/other writes"
        return None
    except (OSError, RuntimeError):
        return "resolved system path could not be inspected"


def trusted(path):
    return trust_issue(path) is None


def run(args, *, cwd, input=b""):
    # No user rc, SDK/loader injection, credentials or executable PATH fallback.
    env = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(cwd),
           "LC_ALL": "C", "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        result = subprocess.run(list(map(str,args)), cwd=cwd, env=env, input=input,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=TIMEOUT)
        output = (result.stdout + b"\n" + result.stderr).decode("utf-8", "replace")
        return result.returncode == 0, output, result.stdout
    except (OSError, subprocess.TimeoutExpired):
        return False, "probe could not run or timed out", b""


def first_line(output):
    return next((line.strip()[:240] for line in output.splitlines() if line.strip()), "")


def item(status, detail, **fields):
    return {"status": status, "detail": detail, **fields}


def tool(name, cwd, args=("--version",), developer_ready=True):
    path = shutil.which(name)
    if not path:
        return item("missing", "Not found on PATH", path=None, version=None)
    absolute = str(Path(path).absolute())
    issue = trust_issue(absolute)
    if issue:
        return item("present_unverified", "PATH executable not executed: "+issue,
                    path=absolute, version=None)
    if not developer_ready and Path(absolute).parent == Path("/usr/bin") and name in ("clang","cc","as","ld","lldb","dsymutil"):
        return item("present_unverified","Apple developer tools not configured; stub not invoked to avoid an installation prompt",
                    path=absolute,version=None)
    ok, output, _ = run([absolute, *args], cwd=cwd)
    return item("usable" if ok else "error", "Version probe succeeded" if ok else "Version probe failed; tool not verified",
                path=absolute, version=first_line(output) or None)


def clang_targets(clang, cwd, host):
    if clang["status"] != "usable":
        return {key: item("present_unverified" if clang["path"] else "missing", "Clang not verified")
                for key in ("host", "i386", "x86_64", "aarch64")}
    result = {}
    for label, target in (("host", host), ("i386", "i386-unknown-none-elf"),
                          ("x86_64", "x86_64-unknown-none-elf"), ("aarch64", "aarch64-unknown-none-elf")):
        if not target:
            result[label] = item("error", "Host triple not identified", triple=target)
            continue
        obj = cwd / (label + ".o")
        ok, _, _ = run([clang["path"], "-target", target, "-x", "ir", "-ffreestanding", "-c", "-", "-o", obj],
                       cwd=cwd, input=b"define i32 @probe() { ret i32 7 }\n")
        if ok and obj.is_file():
            data = obj.read_bytes()[:20]
            if label != "host":
                machine = {"i386": 3, "x86_64": 62, "aarch64": 183}[label]
                ok = data[:6] == b"\x7fELF" + bytes([1 if label=="i386" else 2, 1]) and int.from_bytes(data[18:20], "little") == machine
            else:
                ok = data[:4] in (b"\x7fELF", b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe")
        else:
            ok = False
        result[label] = item("usable" if ok else "error", "Object emitted and header verified" if ok else "Object probe failed",
                             triple=target)
    return result


def linker_probe(tool_info, cwd, header):
    if tool_info["status"] != "usable":
        return item("present_unverified" if tool_info["path"] else "missing", "Host linker not verified")
    out = cwd / "host-link"
    ok, _, _ = run([tool_info["path"], "-x", "c", "-", "-o", out], cwd=cwd,
                   input=b"int main(void) { return 0; }\n")
    ok = ok and out.is_file() and out.stat().st_size > 0
    return item("usable" if ok else "error", "Synthetic executable linked (not run)" if ok else "Synthetic link failed",
                backend=header)


def llvm_probe(cwd, triples):
    supplied = os.environ.get("MORAINE_LLVM_LIBRARY")
    candidates = sorted({str(path) for pattern in ("/usr/lib/libLLVM*.so*", "/usr/lib64/libLLVM*.so*",
        "/usr/lib/*-linux-gnu/libLLVM*.so*", "/usr/lib/llvm-*/lib/libLLVM*.so*")
        for path in map(Path, glob.glob(pattern)) if path.is_file()})
    if not supplied:
        return item("present_unverified" if candidates else "missing",
                    "Shared-library backend is opt-in; set MORAINE_LLVM_LIBRARY to an absolute verified libLLVM path",
                    configured=False, path=None, candidates=candidates[:32], targets={})
    library = Path(supplied)
    if not library.is_absolute() or not library.is_file():
        return item("error", "Configured libLLVM must be an existing absolute regular file",
                    configured=True, path=str(library), candidates=candidates[:32], targets={})
    issue = trust_issue(library)
    if issue or not re.match(r"libLLVM[^/]*\.(?:so(?:\.\d+)*|dylib)$", library.resolve().name):
        return item("present_unverified", "Configured LLVM not loaded by doctor: "+(issue or "unrecognized library basename")+
                    "; not a compiler failure. After independently verifying your installed toolchain, run the trusted SDK starter to test it.",
                    configured=True, path=str(library), candidates=candidates[:32], targets={})
    # Isolate native LLVM library loading and emission in a bounded child.
    probe = """import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from moraine_llvm import emit_object
emit_object(sys.argv[2],Path(sys.argv[3]),Path(sys.argv[4]),sys.argv[5])
"""
    source = cwd / "llvm-probe.ll"
    source.write_text("define i32 @probe() { ret i32 7 }\n", encoding="utf-8")
    results = {}
    for label, triple in triples.items():
        if not triple:
            results[label] = item("error", "No host target triple")
            continue
        out = cwd / ("llvm-" + label + ".o")
        ok, _, _ = run([sys.executable, "-I", "-S", "-B", "-X", "pycache_prefix=/dev/null", "-c", probe, ROOT, library, source, out, triple], cwd=cwd)
        ok = ok and out.is_file() and out.stat().st_size > 0
        results[label] = item("usable" if ok else "error", "C API emitted object" if ok else "C API object probe failed",
                              triple=triple)
    return item("usable" if any(x["status"]=="usable" for x in results.values()) else "error",
                "Explicit LLVM C API object emission probed; no linker assumed", configured=True,
                path=str(library), candidates=candidates[:32], targets=results)


def rpc(payload):
    data=json.dumps(payload,separators=(",",":")).encode()
    return f"Content-Length: {len(data)}\r\n\r\n".encode()+data


def lsp_probe(cwd):
    messages = [
        {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"rootUri":cwd.as_uri(),"capabilities":{}}},
        {"jsonrpc":"2.0","id":2,"method":"shutdown"},
        {"jsonrpc":"2.0","method":"exit"},
    ]
    ok, _, stdout = run([sys.executable, "-E","-s","-S","-B","-X","pycache_prefix=/dev/null", ROOT/"moraine.py", "lsp"], cwd=cwd,
                         input=b"".join(map(rpc,messages)))
    replies = {}
    try:
        while stdout:
            header, stdout = stdout.split(b"\r\n\r\n",1)
            length = int(re.search(rb"(?i)content-length:\s*(\d+)",header)[1])
            data, stdout = stdout[:length], stdout[length:]
            response=json.loads(data)
            replies[response.get("id")]=response
        ok = ok and "capabilities" in replies[1]["result"] and replies[2].get("result") is None
    except (ValueError, KeyError, TypeError, AttributeError):
        ok = False
    extension=ROOT / "editors/vscode/package.json"
    try:
        meta=json.loads(extension.read_text())
        contributes=meta["contributes"]
        grammar=extension.parent/contributes["grammars"][0]["path"]
        config=extension.parent/contributes["languages"][0]["configuration"]
        assets=grammar.is_file() and config.is_file()
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        assets=False
    return item("usable" if ok else "error","Local LSP initialize/shutdown passed" if ok else "LSP handshake failed",
                vscode_grammar_assets=assets, editor_installation="not_checked")


def diagnose():
    system=platform.system()
    arch=platform.machine()
    linux=system=="Linux"
    with tempfile.TemporaryDirectory(prefix="moraine-doctor-") as scratch:
        cwd=Path(scratch).resolve()
        developer_ready=True
        if system=="Darwin":
            ok,_,selected_dev=run(["/usr/bin/xcode-select","-p"],cwd=cwd)
            developer_ready=ok and Path(selected_dev.decode("utf-8","replace").strip()).is_dir()
        tools={name:tool(name,cwd,developer_ready=developer_ready,
                         args=("-v",) if name=="ld" and system=="Darwin" else ("--version",))
               for name in ("clang","cc","llvm-config","as","ld","objcopy",
                            "qemu-system-i386","qemu-system-x86_64","gdb","lldb","dsymutil")}
        host={"arm64":"aarch64","amd64":"x86_64"}.get(arch,arch)+"-unknown-linux-gnu" if linux else None
        if not host and tools["clang"]["status"]=="usable":
            ok, _, output=run([tools["clang"]["path"],"-print-target-triple"],cwd=cwd)
            candidate=output.decode("ascii","ignore").strip()
            if ok and re.fullmatch("[A-Za-z0-9_.-]+",candidate):
                host=candidate
        clang=clang_targets(tools["clang"],cwd,host)
        llvm=llvm_probe(cwd,{"host":host,"i386":"i386-unknown-none-elf","x86_64":"x86_64-unknown-none-elf",
                             "aarch64":"aarch64-unknown-none-elf"})
        use_llvm=llvm["configured"]
        selected=llvm["targets"] if use_llvm else clang
        backend="libLLVM (explicit)" if use_llvm else "Clang"
        link_tool=tools["cc"] if use_llvm else tools["clang"]
        if use_llvm and os.environ.get("CC") and os.environ["CC"]!="cc":
            # The driver permits explicit CC. Never run an arbitrary
            # user-supplied command or claim default cc proves that override.
            link=item("present_unverified","Configured CC override not executed; host linking not verified",backend=backend)
        else:
            link=linker_probe(link_tool,cwd,backend)
        if use_llvm and not linux:
            link=item("incompatible","Current Moraine libLLVM driver permits local linked Linux outputs only",backend=backend)
        as_gnu=tools["as"]["status"]=="usable" and "GNU assembler" in (tools["as"]["version"] or "")
        ld_gnu=tools["ld"]["status"]=="usable" and "GNU ld" in (tools["ld"]["version"] or "")
        copy_gnu=tools["objcopy"]["status"]=="usable" and "GNU objcopy" in (tools["objcopy"]["version"] or "")
        emulations=[]
        if ld_gnu:
            ok, output, _=run([tools["ld"]["path"],"-V"],cwd=cwd)
            if ok:
                emulations=[name for name in ("elf_i386","elf_x86_64") if re.search(r"\b"+name+r"\b",output)]
        elf_probes={}
        for label,mode,machine,elfclass in (("elf_i386","--32",3,1),("elf_x86_64","--64",62,2)):
            if not as_gnu or label not in emulations:
                elf_probes[label]=item("missing","GNU assembler/linker emulation not verified")
                continue
            obj=cwd/(label+".o")
            linked=cwd/(label+".elf")
            ok,_,_=run([tools["as"]["path"],mode,"-o",obj,"-"],cwd=cwd,
                         input=b".text\n.globl _start\n_start:\n nop\n")
            if ok:
                ok,_,_=run([tools["ld"]["path"],"-m",label,"-nostdlib","-static","-e","_start","-o",linked,obj],cwd=cwd)
            if ok and linked.is_file():
                data=linked.read_bytes()[:20]
                ok=data[:6]==b"\x7fELF"+bytes([elfclass,1]) and int.from_bytes(data[18:20],"little")==machine
            else:
                ok=False
            elf_probes[label]=item("usable" if ok else "error","Synthetic GNU assembly/link ELF verified (not executed)" if ok else "GNU assembly/link probe failed")
        gnu=item("usable" if elf_probes["elf_i386"]["status"]=="usable" else "incompatible" if not linux else "present_unverified",
                 "GNU x86 ELF toolchain probed; no boot image built", assembler_gnu=as_gnu,
                 linker_gnu=ld_gnu, objcopy_gnu=copy_gnu, emulations=emulations, targets=elf_probes)
        qemu_name=next((name for name in ("qemu-system-i386","qemu-system-x86_64") if tools[name]["path"]),None)
        qemu=item("present_unverified" if qemu_name else "missing",
                  "Version probe only; emulator boot, KVM and guest runtime not tested", selected=qemu_name)
        check=run([sys.executable,"-E","-s","-S","-B","-X","pycache_prefix=/dev/null",ROOT/"moraine.py","check",ROOT/"examples/freestanding.mor","--profile","core","--target","x86_64-unknown-none-elf"],cwd=cwd)[0]
        front=item("usable" if check else "error","Built-in core fixture passed compiler check" if check else "Built-in core fixture failed check")
        def available(target):
            return selected.get(target,{}).get("status")=="usable"
        host_ready=check and available("host") and link["status"]=="usable"
        core_ready=check and available("host")
        bare_ready=linux and check and available("i386") and gnu["status"]=="usable"
        profiles={
            "hosted":item("usable" if host_ready else "present_unverified","Frontend, object and synthetic host link probes; program not run"),
            "core":item("usable" if core_ready else "present_unverified","Frontend and selected backend host object probes"),
            "kernel":item("present_unverified" if bare_ready else "incompatible" if not linux else "missing",
                          "Prerequisites detected; complete kernel build/boot not tested" if bare_ready else "Current bare kernel build requires Linux, GNU x86 ELF tools and i386 object emission"),
            "user":item("present_unverified" if bare_ready and copy_gnu else "incompatible" if not linux else "missing",
                        "Prerequisites detected; MAPP build and userspace execution not tested" if bare_ready and copy_gnu else "Current app build requires kernel prerequisites and GNU objcopy"),
        }
        return {"schema_version":1,
                "host":{"system":system,"architecture":arch,"pointer_bits":struct.calcsize("P")*8,
                        "python":platform.python_version(),"target_triple":host},
                "tools":tools,"capabilities":{"frontend":front,"clang_objects":clang,"llvm_c_api":llvm,
                    "host_link":link,"gnu_elf":gnu,"qemu":qemu,"lsp":lsp_probe(cwd)},
                "selected_backend":backend,"profiles":profiles,
                "limitations":["No software installed or downloaded","No QEMU guest or debugger launched","No editor opened or extension installed"]}


def check_web(report):
    """Inventory optional Web prerequisites without running PATH-supplied executables."""
    from moraine_sdk import host_platform, PLATFORMS
    required={"openssl":"OpenSSL 3","curl":"HTTPS 下载","mysql_config":"MySQL 8 开发库",
              "mysqld":"Oracle MySQL 8 服务端","mysql":"MySQL 客户端","nginx":"Nginx TLS 代理"}
    checks={name:{"path":shutil.which(name),"purpose":purpose} for name,purpose in required.items()}
    blockers=[name for name,check in checks.items() if not check["path"]]
    if host_platform() not in PLATFORMS:blockers.append("unsupported-platform")
    if sys.version_info[:2] not in ((3,11),(3,12)):blockers.append("python-3.11-or-3.12")
    if report["profiles"]["hosted"]["status"]!="usable":blockers.append("hosted-toolchain")
    return dict(platform=host_platform(),tools=checks,missing=blockers,
                scope="PATH inventory only. Run moraine web office-demo to verify the server and database.")


def main(argv=None):
    parser=argparse.ArgumentParser(prog="moraine doctor",description=__doc__)
    parser.add_argument("--web",action="store_true",help="check Web preview prerequisites and return nonzero for missing tools")
    parser.add_argument("--json",action="store_true",help="machine-readable schema v1")
    args=parser.parse_args(argv)
    try:report=diagnose()
    except OSError as err:
        message='cannot complete local diagnostic probes: '+str(err)
        if args.json:print(json.dumps({'schema_version':1,'error':message},sort_keys=True))
        else:print('moraine doctor: '+message,file=sys.stderr)
        return 1
    if args.web:report["web"]=check_web(report)
    if args.json:
        print(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2))
    elif args.web:
        web=report["web"]
        print("Moraine Web · "+web["platform"]+" · Python "+platform.python_version())
        for k,v in web["tools"].items():print(k+" · "+v["purpose"]+" · "+(v["path"] or "未找到"))
        if web["missing"]:print("需检查 "+", ".join(web["missing"]))
        print("仅检查外部工具路径。请用 moraine web office-demo 验证实际环境。")
    else:
        host=report["host"]
        print(f"Moraine doctor: {host['system']} {host['architecture']} · Python {host['python']}")
        print("Backend: "+report["selected_backend"])
        for name,info in report["tools"].items():
            print(f"{name}: {info['status']} · "+(info['version'] or info['detail']))
        for name,info in report["capabilities"].items():
            if "status" in info:
                print(f"{name}: {info['status']} · {info['detail']}")
            else:
                for target,probe in info.items():
                    print(f"{name}/{target}: {probe['status']} · {probe['detail']}")
        for name,info in report["profiles"].items():
            print(f"profile/{name}: {info['status']} · {info['detail']}")
        print("No installs, downloads, guest boot or IDE launch.")
    return int(args.web and bool(report["web"]["missing"]))


if __name__=="__main__":
    sys.exit(main())
