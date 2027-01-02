"""Explicit, version-pinned signed SDK installation candidate (macOS/Linux)."""
import argparse
import contextlib
try:
    import fcntl
except ImportError:
    fcntl=None
import http.client
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time

from moraine_release import (MAX_GZIP, MAX_FILE, REQUIRED, ALLOWED, valid_version, canonical_json,
                             parse_json, require, sha, read_file, verified_payload, manifest_for,
                             normalized_mode)
from moraine_registry import public_der, verify_signature, openssl
from moraine_fetch import OFFICIAL_SITE, OFFICIAL_SECONDS, MAX_SECONDS, origin, tls_context, wall_deadline, Fetcher

INDEX="sdk-index.json"
SIGNATURE="sdk-index.sig"
STATE="state.json"
HASH=re.compile(r"[0-9a-f]{64}\Z")
PLATFORMS=frozenset(("darwin-x86_64","darwin-arm64","linux-x86_64","linux-arm64"))
MAX_INDEX=65536
MAX_VERSIONS=32
MAX_AGE=90*86400
MAX_STATE=65536

def host_platform():
    system=platform.system().lower()
    machine=platform.machine().lower()
    if machine=="aarch64":machine="arm64"
    return system+"-"+machine

def requirements(signed=True):
    host=host_platform()
    require(fcntl is not None and host in PLATFORMS,"unsupported SDK host platform")
    require(sys.version_info[:2] in ((3,11),(3,12)),"Python 3.11 or 3.12 is required")
    if signed:require(shutil.which("openssl") is not None,"OpenSSL with Ed25519 support is required")
    lib=os.environ.get("MORAINE_LLVM_LIBRARY")
    require(shutil.which("clang") is not None or
            (lib and Path(lib).is_absolute() and Path(lib).is_file() and shutil.which("cc")),
            "Clang or explicit LLVM library plus C compiler required; no automatic installation")
    return host

def digest_text(value):
    return isinstance(value,str) and HASH.fullmatch(value)

def index_shape(index):
    require(isinstance(index,dict) and set(index)=={"format","channel","sequence","expires","releases"} and
            type(index["format"]) is int and index["format"] in (1,2) and index["channel"]=="moraine-sdk" and
            type(index["sequence"]) is int and 1<=index["sequence"]<=2**53-1 and
            type(index["expires"]) is int and 1<=index["expires"]<=2**53-1,"invalid SDK index")
    rows=index["releases"]
    require(isinstance(rows,list) and 1<=len(rows)<=MAX_VERSIONS,"invalid SDK version count")
    versions=set()
    for row in rows:
        fields={"version","sha256","size","platforms"}
        if index["format"]==2:fields.add("zh_sha256")
        require(isinstance(row,dict) and set(row)==fields and
                (index["format"]==1 or digest_text(row["zh_sha256"])) and
                valid_version(row["version"]) and digest_text(row["sha256"]) and
                type(row["size"]) is int and 1<=row["size"]<=MAX_GZIP,"invalid SDK index entry")
        targets=row["platforms"]
        require(isinstance(targets,list) and 1<=len(targets)<=len(PLATFORMS) and
                all(isinstance(t,str) and t in PLATFORMS for t in targets) and targets==sorted(set(targets)),
                "invalid SDK platform list")
        require(row["version"] not in versions,"duplicate SDK version")
        versions.add(row["version"])
    require([row["version"] for row in rows]==sorted(versions),"SDK releases must be sorted")
    return index

def fresh_index(index):
    now=int(time.time())
    require(now<index["expires"]<=now+MAX_AGE,"SDK index expired or expiry exceeds 90 days")

def state_shape(value):
    require(isinstance(value,dict) and type(value.get("format")) is int,"invalid SDK installation state")
    if value["format"]==2:
        require(set(value)=={"format","versions","seen"},"invalid offline SDK state")
    else:
        require(value["format"]==1 and set(value)=={"format","fingerprint","sequence","index_sha256","versions","seen"} and
                digest_text(value["fingerprint"]) and type(value["sequence"]) is int and
                1<=value["sequence"]<=2**53-1 and digest_text(value["index_sha256"]),"invalid signed SDK state")
    require(isinstance(value["versions"],dict) and 1<=len(value["versions"])<=MAX_VERSIONS,
            "invalid SDK installation state")
    require(isinstance(value["seen"],dict) and 1<=len(value["seen"])<=MAX_VERSIONS and
            all(valid_version(v) and digest_text(h) for v,h in value["seen"].items()) and
            set(value["versions"])<=set(value["seen"]),"invalid observed SDK version history")
    for version,row in value["versions"].items():
        require(valid_version(version) and isinstance(row,dict) and set(row)=={"archive_sha256","receipt_sha256"} and
                all(digest_text(v) for v in row.values()) and value["seen"][version]==row["archive_sha256"],"invalid SDK receipt state")
    return value

def directory(path,create=False):
    if create:
        try:path.mkdir(mode=0o700)
        except FileExistsError:pass
    info=path.lstat()
    require(stat.S_ISDIR(info.st_mode) and not path.is_symlink() and
            info.st_uid==os.getuid() and not info.st_mode&0o022,
            "SDK directory must be owned by the current user, non-linked and not group/world writable")
    return path

def root_path(root,create=False):
    root=root.expanduser().absolute()
    if create:root.parent.mkdir(parents=True,exist_ok=True)
    root=root.parent.resolve(strict=True)/root.name
    return directory(root,create)

@contextlib.contextmanager
def locked(root,preview=False):
    if preview and not os.path.lexists(root/".install.lock"):
        # Read-only snapshot. Actual installation always rechecks under a lock.
        yield
        return
    flags=os.O_RDONLY if preview else os.O_RDWR|os.O_CREAT
    fd=os.open(root/".install.lock",flags|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        info=os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink==1 and info.st_uid==os.getuid() and not info.st_mode&0o077,
                "invalid SDK install lock")
        # IDE diagnostics may verify the same SDK concurrently. Mutations stay exclusive.
        mode=fcntl.LOCK_SH if preview else fcntl.LOCK_EX
        try:fcntl.flock(fd,mode|fcntl.LOCK_NB)
        except BlockingIOError:raise ValueError("another SDK operation is running") from None
        yield
    finally:os.close(fd)

def sync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)

def write_atomic(path,data):
    fd,name=tempfile.mkstemp(prefix=".sdk-state-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:stream.write(data);stream.flush();os.fsync(stream.fileno())
        os.replace(name,path);sync_dir(path.parent)
    finally:
        if os.path.exists(name):os.unlink(name)

def read_state(root):
    path=root/STATE
    if not path.exists() and not path.is_symlink():return None
    info=path.lstat()
    require(info.st_uid==os.getuid() and not info.st_mode&0o077,"SDK state permissions are unsafe")
    data=read_file(root,STATE,MAX_STATE)
    value=state_shape(parse_json(data));require(canonical_json(value)==data,"SDK state is not canonical")
    return value

def active(root,state):
    pointer=root/"current"
    if not pointer.exists() and not pointer.is_symlink():return None
    require(pointer.is_symlink(),"SDK current pointer is not a managed symbolic link")
    link=os.readlink(pointer)
    require(link.startswith("versions/") and valid_version(link.removeprefix("versions/")),
            "invalid SDK current version pointer")
    version=link.removeprefix("versions/")
    require(state and version in state["versions"],"active SDK is not recorded in state")
    directory(directory(root/"versions")/version)
    return version

def switch(root,version):
    # Construct a relative symlink in a private adjacent temporary directory;
    # only the current pointer changes, never any existing SDK directory.
    with tempfile.TemporaryDirectory(prefix=".sdk-current-",dir=root) as work:
        staged=Path(work)/"current"
        staged.symlink_to("versions/"+version)
        pointer=root/"current"
        require(not pointer.exists() or pointer.is_symlink(),"refusing to replace unmanaged current path")
        previous=os.readlink(pointer) if pointer.is_symlink() else None
        os.replace(staged,pointer)
        try:sync_dir(root)
        except OSError as exc:
            try:
                if previous is None:pointer.unlink()
                else:
                    old=Path(work)/"previous";old.symlink_to(previous);os.replace(old,pointer)
                sync_dir(root)
            except OSError as cleanup:
                raise OSError("SDK pointer durability/restore failed; inspect status before retrying") from cleanup
            raise exc

# Paths introduced after the first managed SDK. This only applies to existing
# receipts. Newly downloaded archives still require the entire active inventory.
RECEIPT_ADDITIONS = {
    (0,225,0): {"examples/cabi/main.zh"},
    (0,224,0): {"examples/cabi/main.mor"},
    (0,223,0): {"examples/cabi/measure.c","examples/cabi/measure.mor"},
    (0,222,0): {"moraine_cabi.py"},
    (0,220,0): {"examples/zh-systems/send.zh"},
    (0,219,0): {"examples/zh-systems/receive.zh"},
    (0,217,0): {"examples/zh-systems/session.zh"},
    (0,216,0): {"examples/zh-systems/records.zh"},
    (0,213,0): {"examples/zh-systems/controls.zh"},
    (0,210,0): {"examples/zh-systems/pipeline.zh"},
    (0,208,0): {"examples/zh-systems/transform.zh"},
    (0,206,0): {"examples/zh-systems/batch.zh"},
    (0,204,0): {'examples/zh-systems/borrow-owner.zh'},
    (0,202,0): {'examples/zh-systems/try-owner.zh'},
    (0,201,0): {'examples/zh-systems/generic-owner.zh'},
    (0,200,0): {'examples/zh-systems/schedule.zh'},
    (0,197,0): {'examples/zh-systems/single-cancel.zh'},
    (0,196,0): {'examples/zh-systems/transfer.zh'},
    (0,193,0): {'examples/zh-systems/box.zh'},
    (0,192,0): {'examples/zh-systems/queue.zh'},
    (0,191,0): {'examples/zh-systems/cancel.zh'},
    (0,189,0): {'examples/zh-systems/provider.zh', 'examples/zh-systems/consumer.zh'},
    (0,188,0): {'examples/zh-systems/priority.zh'},
    (0,187,0): {'examples/zh-systems/async.zh'},
    (0,186,0): {'examples/zh-systems/channel.zh'},
    (0,184,0): {'examples/zh-systems/defer.zh'},
    (0,183,0): {'examples/zh-systems/pipe.zh'},
    (0,182,0): {'examples/zh-systems/policy.mor', 'examples/zh-systems/consumer.mor'},
    (0,181,0): {'stdlib/vector.mor', 'examples/zh-systems/vector.zh', 'tests/test_language_stage.py'},
    (0,180,0): {'examples/zh-systems/rules.zh'},
    (0,179,0): {'examples/zh-systems/rules.mor'},
    (0,178,0): {'examples/zh-systems/buttons.zh', 'examples/zh-systems/network.zh'},
    (0,177,0): {'examples/zh-systems/tasks.zh'},
    (0,176,0): {'examples/zh-systems/options.zh'},
    (0,175,0): {'examples/zh-systems/README.md', 'examples/zh-systems/files.zh', 'examples/zh-systems/process.zh', 'tests/test_zh_systems.py'},
    (0,174,0): {'stdlib/ws.mor','stdlib/ws.c','examples/systems/websocket.mor', 'examples/systems/consumer.c', 'examples/systems/bench.go', 'examples/systems/bench.mor', 'examples/systems/bench.rs', 'examples/systems/compare.py'},
    (0,173,0): {'examples/systems/portable.mor', 'examples/systems/targets.json'},
    (0,172,0): {'examples/systems/buttons.mor'},
    (0,171,0): {'examples/systems/native.c', 'examples/systems/native.py'},
    (0,170,0): {'examples/systems/network.mor'},
    (0,169,0): {'examples/systems/tasks.mor'},
    (0,168,0): {'examples/systems/options.mor'},
    (0,167,0): {'examples/systems/traits.mor'},
    (0,166,0): {'examples/systems/collections.mor'},
    (0,165,0): {'examples/systems/process.mor'},
    (0,164,0): {'examples/systems/README.md', 'examples/systems/files.mor', 'tests/test_systems.py'},
    (0,163,0): {"examples/web/responses.zh","tests/test_sdk_responses.py",
                "moraine_skill.py","skills/moraine/SKILL.md","skills/moraine/manifest.json","tests/test_skill.py"},
    (0,159,0): {"examples/backend-labs/http_compare.py"},
    (0,102,0): {"moraine_dev.py","tests/test_dev.py"},
    (0,120,0): {"examples/web/admin/main.zh","examples/web/admin/models.json",
                "examples/web/admin/moraine.json","examples/web/admin/routes.json","tests/test_admin.py"},
    (0,122,0): {"moraine_deploy.py","tests/test_deploy.py"},
    (0,123,0): {"tools/linux_validate.py"},
    (0,125,0): {"BACKEND-TUTORIAL.md"},
    (0,127,0): {"tests/test_backend_labs.py","examples/backend-labs/README.md",
                "examples/backend-labs/budget.json","examples/backend-labs/budget.zh",
                "examples/backend-labs/create.py","examples/backend-labs/measure.py",
                "examples/backend-labs/service.zh","examples/backend-labs/tickets.json",
                "examples/backend-labs/tickets.zh"},
    (0,128,0): {"examples/backend-labs/sustained.py"},
    (0,148,0): {"examples/backend-labs/compare.py"},
    (0,141,0): {"moraine_storage.py"},
    (0,140,0): {"examples/web/office/files.zh","examples/web/office/index.html"},
    (0,130,0): {"moraine_online.py","tests/test_online_site.py","tools/site.html"},
}

def receipt_required(version):
    key=version_key(version)
    return REQUIRED.difference(*(paths for added,paths in RECEIPT_ADDITIONS.items() if key<added))

def verify_installed(root,version,state):
    target=directory(directory(root/"versions")/version)
    receipt_dir=directory(root/"receipts")
    row=state["versions"][version]
    raw=read_file(receipt_dir,version+".json",MAX_FILE)
    require(sha(raw)==row["receipt_sha256"],"installed SDK receipt mismatch")
    receipt=parse_json(raw)
    require(isinstance(receipt,dict) and set(receipt)=={"archive_sha256","manifest"} and
            receipt["archive_sha256"]==row["archive_sha256"] and canonical_json(receipt)==raw,
            "invalid installed SDK receipt")
    manifest=receipt["manifest"]
    require(isinstance(manifest,dict) and set(manifest)=={"format","version","files"} and
            manifest["format"]==1 and manifest["version"]==version and isinstance(manifest["files"],list) and
            len(manifest["files"])<=len(ALLOWED),"invalid installed manifest")
    files={}
    for item in manifest["files"]:
        require(isinstance(item,dict) and set(item)=={"path","mode","size","sha256"} and
                isinstance(item["path"],str) and item["path"] in ALLOWED and item["path"] not in files,
                "unexpected installed SDK path")
        path=item["path"];files[path]=read_file(target,path,MAX_FILE)
        require(stat.S_IMODE((target/path).stat().st_mode)==normalized_mode(path),"installed SDK mode mismatch: "+path)
    missing=receipt_required(version)-files.keys()
    if missing:raise ValueError(f"installed SDK {version} receipt missing required file: {min(missing)}")
    require(manifest_for(version,files)==manifest,"installed SDK file digest mismatch")
    # Prior SDKs wrote Python caches; accept ordinary cache-shaped files for
    # installation compatibility but do not claim their content was verified.
    # Current official launchers and self-test never read these SDK caches.
    # Every other SDK file must belong to the authenticated receipt inventory.
    allowed_dirs={str(parent) for name in files for parent in Path(name).parents if str(parent)!="."}
    def fail_walk(error):raise error
    for folder,dirs,names in os.walk(target,followlinks=False,onerror=fail_walk):
        relative=Path(folder).relative_to(target)
        for name in dirs[:]:
            child=Path(folder)/name
            require(not child.is_symlink(),"linked installed SDK directory")
            if name=="__pycache__":
                for item in child.iterdir():
                    match=re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)[.]cpython-[0-9]+(?:[.]opt-[12])?[.]pyc",item.name)
                    require(match and str(relative/(match[1]+".py")) in files and
                            not item.is_symlink() and item.is_file() and item.stat().st_nlink==1,
                            "unexpected file in bytecode cache: "+str(item))
                dirs.remove(name);continue
            require(str(relative/name) in allowed_dirs,"unlisted installed SDK directory")
        for name in names:
            require(str(relative/name) in files,"unlisted installed SDK file")
    return target

def selftest(target,version):
    with tempfile.TemporaryDirectory(prefix="moraine-sdk-probe-") as work:
        env=os.environ.copy()
        for key in ("PYTHONPATH","PYTHONHOME","PYTHONSTARTUP","PYTHONPYCACHEPREFIX"):
            env.pop(key,None)
        env["PYTHONDONTWRITEBYTECODE"]="1"
        # Previous releases may launch their own child interpreter without
        # explicit flags; keep ordinary SDK cache paths disabled in self-test.
        env["PYTHONPYCACHEPREFIX"]="/dev/null"
        env["PYTHONNOUSERSITE"]="1"
        cmd=[sys.executable,"-E","-s","-S","-B","-X","pycache_prefix=/dev/null",str(target/"moraine.py")]
        for args,expected in ((["--version"],"Moraine "+version),
                               (["zh","run",str(target/"examples/chinese/sum.zh")],"55")):
            probe=subprocess.run(cmd+args,cwd=work,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=90)
            require(probe.returncode==0 and probe.stdout.decode("utf-8",errors="replace").strip()==expected,
                    "SDK native self-test failed; inspect prerequisites and keep the previous version")

def signed_fetch(url,key,fingerprint,version,host,state,ca,allow_loopback,public_fallback=None):
    der=public_der(key)
    require(digest_text(fingerprint) and sha(der)==fingerprint,"independent SDK signing-key fingerprint mismatch")
    require(state is None or state["fingerprint"]==fingerprint,"SDK signing key differs from pinned installation state")
    hostname,port,path=origin(url,allow_loopback,ca)
    context=tls_context(ca)
    # The official channel downloads the full SDK before the registry phase.
    seconds=OFFICIAL_SECONDS if url==OFFICIAL_SITE+"/sdk" else MAX_SECONDS
    with wall_deadline(seconds), contextlib.closing(Fetcher.for_origin(
            hostname,port,path,allow_loopback,public_fallback,context)) as client:
        client.remaining=MAX_INDEX+64+MAX_GZIP+MAX_FILE
        raw=client._get(INDEX,MAX_INDEX,"Moraine-sdk/1")
        signature=client._get(SIGNATURE,64,"Moraine-sdk/1")
        verify_signature(raw,signature,der)
        index=index_shape(parse_json(raw));require(canonical_json(index)==raw,"SDK index is not canonical")
        fresh_index(index)
        if state:
            require(index["sequence"]>=state["sequence"],"SDK index rollback refused")
            if index["sequence"]==state["sequence"]:
                require(sha(raw)==state["index_sha256"],"conflicting SDK index at the same sequence")
            for item in index["releases"]:
                known=state["seen"].get(item["version"])
                require(not known or known==item["sha256"],"SDK version archive replacement refused")
        if version is None:
            version=max((r["version"] for r in index["releases"] if host in r["platforms"]),
                        key=version_key,default=None)
        row=next((r for r in index["releases"] if r["version"]==version),None)
        require(row is not None,"requested SDK version is absent from signed index")
        require(host in row["platforms"],"SDK release is not authorized for this host platform")
        split=index["format"]==2
        data=client._get(row["sha256"]+(".core" if split else ".tar.gz"),row["size"],"Moraine-sdk/1")
        require(len(data)==row["size"] and sha(data)==row["sha256"],"SDK archive size or SHA-256 mismatch")
        zh=None
        if split:
            zh=client._get(row["zh_sha256"]+".zh",MAX_FILE,"Moraine-sdk/2")
            require(sha(zh)==row["zh_sha256"],"Chinese frontend SHA-256 mismatch")
    summary,files=verified_payload(data,zh=zh)
    require(summary["version"]==version,"SDK archive version does not match signed index")
    return index,sha(raw),row,files

@contextlib.contextmanager
def manager_root(root,preview):
    # An initial preview must not create the SDK home, state or pointer.
    if preview and not os.path.lexists(root.expanduser()):
        yield root.expanduser().absolute()
        return
    root=root_path(root,not preview)
    with locked(root,preview):yield root


def preview_upgrade(root,state,next_state,version,checksum):
    current=active(root,state)
    require(len(next_state["seen"])<=MAX_VERSIONS,"observed SDK version history reached limit")
    if version in next_state["versions"]:
        require(next_state["versions"][version]["archive_sha256"]==checksum,"installed SDK differs from archive")
        verify_installed(root,version,state)
        action="keep" if version==current else "select"
    else:
        require(len(next_state["versions"])<MAX_VERSIONS,"managed SDK version count reached limit")
        for name,leaf in (("versions",version),("receipts",version+".json")):
            folder=root/name
            if os.path.lexists(folder):
                directory(folder)
                require(not os.path.lexists(folder/leaf),"unmanaged or interrupted SDK installation exists")
        action="upgrade" if current else "install"
    print(f"preview={action} active={current or 'none'} target={version} sha256={checksum}")
    print("No SDK installed or selected. Self-test runs during installation.")


def install(root,url,key,fingerprint,version,ca=None,allow_loopback=False,upgrade=False,preview=False,
            prepare_channel=None,public_fallback=None):
    require(valid_version(version) or (version is None and upgrade),"an explicit SDK version is required")
    host=requirements()
    with manager_root(root,preview) as root:
        state=read_state(root)
        require(not state or state["format"]==1,"use a separate root for signed SDKs")
        current=active(root,state)
        if upgrade and version is not None:check_upgrade(current,version)
        index,index_sha,row,files=signed_fetch(url,key,fingerprint,version,host,state,ca,allow_loopback,public_fallback)
        version=row["version"]
        if upgrade:check_upgrade(current,version)
        next_state={"format":1,"fingerprint":fingerprint,"sequence":index["sequence"],"index_sha256":index_sha,
                    "versions":dict(state["versions"] if state else {}),
                    "seen":{**(state["seen"] if state else {}),**{r["version"]:r["sha256"] for r in index["releases"]}}}
        if preview:return preview_upgrade(root,state,next_state,version,row["sha256"])
        if prepare_channel is not None:prepare_channel(root)
        activate(root,state,next_state,version,row["sha256"],files,index)
    installed(root,version)

def version_key(version):
    return tuple(int(n) for n in version.split("."))

def check_upgrade(current,version):
    require(not current or version_key(version)>=version_key(current),
            "upgrade cannot downgrade the selected SDK; use an installed version instead")

def offline(root,data,preview=False):
    requirements(signed=False)
    summary,files=verified_payload(data)
    version=summary["version"]
    checksum=sha(data)
    with manager_root(root,preview) as root:
        state=read_state(root)
        require(not state or state["format"]==2,"use a separate root for offline SDKs")
        check_upgrade(active(root,state),version)
        seen=dict(state["seen"] if state else {})
        require(seen.setdefault(version,checksum)==checksum,"SDK version archive replacement refused")
        next_state={"format":2,"seen":seen,"versions":dict(state["versions"] if state else {})}
        if preview:return preview_upgrade(root,state,next_state,version,checksum)
        activate(root,state,next_state,version,checksum,files)
    installed(root,version)

def activate(root,state,next_state,version,checksum,files,index=None):
    versions=directory(root/"versions",True);receipts=directory(root/"receipts",True)
    require(len(next_state["seen"])<=MAX_VERSIONS,"observed SDK version history reached limit")
    receipt=canonical_json({"archive_sha256":checksum,"manifest":manifest_for(version,files)})
    entry={"archive_sha256":checksum,"receipt_sha256":sha(receipt)}
    target=versions/version
    receipt_path=receipts/(version+".json")
    known=next_state["versions"].get(version)
    require(known or len(next_state["versions"])<MAX_VERSIONS,"managed SDK version count reached limit")
    if known:
        require(known==entry,"installed SDK receipt differs from archive")
        verify_installed(root,version,state);selftest(target,version)
        if index is not None:fresh_index(index)
        next_state["versions"][version]=entry
        write_atomic(root/STATE,canonical_json(next_state))
        switch(root,version)
    else:
        require(not target.exists() and not target.is_symlink() and not receipt_path.exists() and not receipt_path.is_symlink(),
                "unmanaged or interrupted SDK installation exists; inspect before retrying")
        created_target=False;created_receipt=False;recorded=False
        try:
            with tempfile.TemporaryDirectory(prefix=".sdk-install-",dir=versions) as work:
                staged=Path(work)/"sdk";staged.mkdir(mode=0o700)
                for name,content in files.items():
                    path=staged/name;path.parent.mkdir(parents=True,exist_ok=True)
                    path.write_bytes(content);path.chmod(normalized_mode(name))
                selftest(staged,version)
                if index is not None:fresh_index(index)
                # No pre-existing directory is overwritten.
                target.mkdir(mode=0o700)
                try:os.replace(staged,target);created_target=True
                except OSError:target.rmdir();raise
            sync_dir(versions)
            # A new receipt must not replace an existing record.
            fd=os.open(receipt_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            created_receipt=True
            with os.fdopen(fd,"wb") as stream:stream.write(receipt);stream.flush();os.fsync(stream.fileno())
            sync_dir(receipts)
            if index is not None:fresh_index(index)
            next_state["versions"][version]=entry
            write_atomic(root/STATE,canonical_json(next_state));recorded=True
            switch(root,version)
        except BaseException:
            # A durable state may already have been published before a
            # directory fsync/pointer error. Preserve its recorded files.
            try:
                observed=read_state(root)
                recorded=recorded or (observed is not None and observed["versions"].get(version)==entry)
            except (ValueError,OSError):recorded=True
            if not recorded:
                if created_receipt:receipt_path.unlink()
                if created_target:shutil.rmtree(target)
            raise

def installed(root,version):
    print("Moraine "+version+" installed and selected")
    print("export PATH="+shlex.quote(str(root/"current"))+':"$PATH"')

def rollback(root,version):
    if version is not None:require(valid_version(version),"an explicit installed SDK version is required")
    requirements(signed=False);root=root_path(root)
    with locked(root):
        state=read_state(root);current=active(root,state)
        if version is None:
            require(current,"no active SDK")
            older=[v for v in state["versions"] if version_key(v)<version_key(current)]
            require(older,"no older installed SDK")
            version=max(older,key=version_key)
        require(state and version in state["versions"],"SDK version was not previously accepted")
        target=verify_installed(root,version,state);selftest(target,version)
        switch(root,version) # Keep the signed index sequence/hash floor unchanged.
    print("Moraine "+version+" selected (local verified rollback)")

def status(root,verify=False,as_json=False):
    with manager_root(root,True) as root:
        state=read_state(root);version=active(root,state)
        versions=sorted(state["versions"],key=version_key) if state else []
        if verify:
            for item in versions:verify_installed(root,item,state)
        if as_json:
            print(json.dumps({"root":str(root),"active":version,"installed":versions,
                              "verified":versions if verify else []},ensure_ascii=False))
        else:
            print("active="+(version or "none"))
            print("installed="+",".join(versions))
            if verify:print("verified="+",".join(versions))


def uninstall(root,version,preview):
    if version is not None:require(valid_version(version),"an explicit installed SDK version is required")
    root=root_path(root)
    with locked(root):
        state=read_state(root)
        current=active(root,state)
        require(current and current!=version,"select another SDK before uninstalling this version")
        require(version in state["versions"],"unknown SDK version")
        target=verify_installed(root,version,state)
        if preview:
            print("Would uninstall "+str(target))
            return
        receipt=root/"receipts"/(version+".json")
        next_state={**state,"versions":dict(state["versions"])}
        del next_state["versions"][version]
        # Keep seen hashes and signed index floors even after removal.
        backup=Path(tempfile.mkdtemp(prefix=".sdk-removed-",dir=root))
        try:
            os.replace(target,backup/"sdk")
            os.replace(receipt,backup/"receipt")
            write_atomic(root/STATE,canonical_json(next_state))
        except BaseException:
            if read_state(root)==state:
                if (backup/"receipt").exists():os.replace(backup/"receipt",receipt)
                if (backup/"sdk").exists():os.replace(backup/"sdk",target)
                backup.rmdir()
            raise
        shutil.rmtree(backup)
    print("Uninstalled Moraine "+version)

def default_root():
    here=Path(__file__).resolve().parent
    if here.parent.name=="versions" and valid_version(here.name):
        return here.parent.parent
    return Path.home()/".local/share/moraine/sdk"

def sign_index(archives,platforms,sequence,expires,key,output,*,split_zh=False):
    # This is a local publisher step. Nothing is uploaded or published.
    der=public_der(key,private=True)
    require(platforms and all(p in PLATFORMS for p in platforms),"explicit supported platform list required")
    require(1<=len(archives)<=MAX_VERSIONS,"SDK archive count exceeds limit")
    entries=[];payload={};total=0
    for archive in archives:
        archive=archive.absolute()
        data=read_file(archive.parent.resolve(strict=True),archive.name,MAX_GZIP)
        total+=len(data);require(total<=64*1024*1024,"SDK publisher total archive size exceeds limit")
        summary,files=verified_payload(data)
        row={"version":summary["version"],"platforms":sorted(set(platforms))}
        if split_zh:
            from moraine_release import ZH_PATH, gzip_bytes, tar_bytes
            manifest=canonical_json(manifest_for(row["version"],files))
            zh=files.pop(ZH_PATH)
            data=gzip_bytes(tar_bytes(row["version"],files,manifest))
            verified_payload(data,zh=zh)
            row["zh_sha256"]=sha(zh)
            payload[row["zh_sha256"]+".zh"]=zh
        row.update(sha256=sha(data),size=len(data))
        entries.append(row)
        payload[row["sha256"]+(".core" if split_zh else ".tar.gz")]=data
    index=index_shape({"format":2 if split_zh else 1,"channel":"moraine-sdk","sequence":sequence,"expires":expires,
                       "releases":sorted(entries,key=lambda r:r["version"])})
    fresh_index(index)
    raw=canonical_json(index)
    require(len(raw)<=MAX_INDEX,"SDK index exceeds byte limit")
    output=output.absolute();require(not output.exists() and not output.is_symlink(),"signed SDK output already exists")
    with tempfile.TemporaryDirectory(prefix=".sdk-sign-",dir=output.parent) as work:
        work=Path(work);stage=work/"index";stage.mkdir()
        (stage/INDEX).write_bytes(raw)
        signature=openssl("pkeyutl","-sign","-inkey",key,"-rawin","-in",stage/INDEX)
        verify_signature(raw,signature,der)
        (stage/SIGNATURE).write_bytes(signature)
        for name,data in payload.items():(stage/name).write_bytes(data)
        output.mkdir(mode=0o700)
        try:os.replace(stage,output)
        except OSError:output.rmdir();raise
    print("SDK index signed locally; publisher fingerprint="+sha(der))

def main(argv=None):
    parser=argparse.ArgumentParser(prog="moraine" if argv is not None else None,description=__doc__)
    actions=parser.add_subparsers(dest="action",required=True)
    default=default_root()
    get=actions.add_parser("install",help="verify and activate an explicit signed SDK version")
    get.add_argument("--root",type=Path,default=default)
    get.add_argument("--url",required=True,help="authorized HTTPS SDK index base URL")
    get.add_argument("--version",required=True)
    get.add_argument("--public-key",type=Path,required=True)
    get.add_argument("--fingerprint",required=True,help="independently obtained SHA-256 of Ed25519 SPKI DER")
    get.add_argument("--ca-file",type=Path)
    get.add_argument("--allow-loopback",action="store_true",help="synthetic TLS testing only with explicit CA")
    up=actions.add_parser("upgrade",help="install a verified local archive or pinned signed release")
    up.add_argument("--root",type=Path,default=default)
    up.add_argument("--dry-run",action="store_true",help="verify and preview without installing or switching")
    source=up.add_mutually_exclusive_group(required=True)
    source.add_argument("--archive",type=Path,help="local SDK .tar.gz")
    source.add_argument("--url",help="signed SDK index base URL")
    source.add_argument("--online",action="store_true",help="use the pinned installation channel, latest compatible version by default")
    up.add_argument("--sha256",help="independently verified archive checksum")
    up.add_argument("--version")
    up.add_argument("--public-key",type=Path)
    up.add_argument("--fingerprint")
    up.add_argument("--ca-file",type=Path)
    up.add_argument("--allow-loopback",action="store_true")
    for name in ("use","uninstall"):
        command=actions.add_parser(name)
        command.add_argument("version")
        command.add_argument("--root",type=Path,default=default)
        if name=="uninstall":command.add_argument("--dry-run",action="store_true")
    back=actions.add_parser("rollback",help="select a previously verified local version")
    back.add_argument("--root",type=Path,default=default);back.add_argument("--version",help="defaults to the highest installed version below the active SDK")
    show=actions.add_parser("status",aliases=["versions"]);show.add_argument("--root",type=Path,default=default)
    show.add_argument("--verify",action="store_true")
    show.add_argument("--json",action="store_true")
    sign=actions.add_parser("sign",help="local publisher-only signed SDK index")
    sign.add_argument("--sequence",type=int,required=True);sign.add_argument("--expires",type=int,required=True)
    sign.add_argument("--private-key",type=Path,required=True);sign.add_argument("--output",type=Path,required=True)
    sign.add_argument("--platform",action="append",required=True);sign.add_argument("archives",type=Path,nargs="+")
    args=parser.parse_args(argv)
    try:
        require(fcntl is not None and host_platform() in PLATFORMS,"unsupported SDK host platform")
        if args.action=="install":install(args.root,args.url,args.public_key,args.fingerprint,args.version,args.ca_file,args.allow_loopback)
        elif args.action=="upgrade":
            if args.online:
                require(not any((args.sha256,args.public_key,args.fingerprint,args.ca_file,args.allow_loopback)),
                        "--online uses the pinned channel only")
                from moraine_online import upgrade
                upgrade(args.root,args.version,args.dry_run)
            elif args.archive:
                require(not any((args.url,args.public_key,args.fingerprint,args.ca_file,args.allow_loopback)),
                        "signed download options cannot be used with --archive")
                require(digest_text(args.sha256),"--archive requires an independently verified --sha256")
                data=read_file(args.archive.parent.resolve(strict=True),args.archive.name,MAX_GZIP)
                require(sha(data)==args.sha256,"SDK archive SHA-256 mismatch")
                if args.version:
                    require(verified_payload(data)[0]["version"]==args.version,"SDK archive version mismatch")
                offline(args.root,data,args.dry_run)
            else:
                require(args.version and args.public_key and args.fingerprint and args.sha256 is None,
                        "--url requires --version, --public-key and --fingerprint, without --sha256")
                install(args.root,args.url,args.public_key,args.fingerprint,args.version,args.ca_file,args.allow_loopback,upgrade=True,preview=args.dry_run)
        elif args.action in ("rollback","use"):rollback(args.root,args.version)
        elif args.action in ("status","versions"):status(args.root,args.verify,args.json)
        elif args.action=="uninstall":uninstall(args.root,args.version,args.dry_run)
        else:sign_index(args.archives,args.platform,args.sequence,args.expires,args.private_key,args.output)
        return 0
    except (ValueError,OSError,subprocess.TimeoutExpired,UnicodeError,http.client.HTTPException) as exc:
        print("moraine SDK: "+str(exc),file=sys.stderr);return 1

if __name__=="__main__":raise SystemExit(main())
