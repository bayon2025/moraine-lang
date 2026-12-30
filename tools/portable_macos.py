"""Build a local native Mac/Linux SDK from trusted, unpacked toolchain distributions."""
import argparse
import hashlib
import http.client
import json
import platform
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import moraine_release as release
from moraine_version import VERSION

LAUNCH = """#!/bin/sh
set -eu
base=$(CDPATH= cd -P "${0%/*}/.." && pwd)
export PATH="$base/engine/bin${PATH:+:$PATH}"
unset SDKROOT ZIG_LIB_DIR ZIG_LIBC MORAINE_LLVM_LIBRARY
exec "$base/python/bin/python3.12" -E -s -S -B -X pycache_prefix=/dev/null "$base/sdk/moraine.py" "$@"
"""
CLANG = """#!/bin/sh
set -eu
if [ "${1-}" = -print-target-triple ]; then echo x86_64-apple-macosx13.0.0; exit; fi
if [ "${1-}" = -target ]; then
    [ "$2" = x86_64-apple-macosx13.0.0 ] || exit 2
    shift 2
fi
exec "${0%/*}/../zig/zig" cc -target x86_64-macos.13.0 -O1 -Wno-override-module "$@"
"""


def put(path, data, mode=0o755):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(mode)


def links(path):
    lines = subprocess.check_output(['/usr/bin/otool', '-L', path], text=True)
    return [line.strip().split(' (')[0] for line in lines.splitlines()[1:]]


def bundle_ssl(root, engine):
    names = ('libcrypto.3.dylib', 'libssl.3.dylib')
    shutil.copyfile(root/'LICENSE.txt', engine/'OpenSSL-LICENSE.txt')
    for name in (*names, 'openssl'):
        path = engine/'bin'/name
        put(path, (root/('lib' if name in names else 'bin')/name).read_bytes())
        edits = ['-id', '@loader_path/'+name] if name in names else []
        for link in links(path):
            dep = Path(link).name
            if dep in names and dep != name:
                edits.extend(['-change', link, '@loader_path/'+dep])
        subprocess.run(['/usr/bin/install_name_tool', *edits, path], check=True)
        subprocess.run(['/usr/bin/codesign', '--force', '-s', '-', path], check=True)


TARGETS = {
    ('Darwin','x86_64'): ('x86_64-apple-macosx13.0.0','x86_64-macos.13.0'),
    ('Darwin','arm64'): ('arm64-apple-macosx13.0.0','aarch64-macos.13.0'),
    ('Linux','x86_64'): ('x86_64-unknown-linux-gnu','x86_64-linux-gnu.2.31'),
}


def stage(args, base):
    archive = base.parent/'sdk.tar.gz'
    release.build_release(archive)
    _, files = release.verified_payload(archive.read_bytes())
    for name, data in files.items():
        put(base/'sdk'/name, data, release.normalized_mode(name))
    put(base/'bin/moraine', LAUNCH.encode())
    engine = base/'engine'
    triple,target = TARGETS[platform.system(),platform.machine()]
    wrapper = CLANG.replace('x86_64-apple-macosx13.0.0',triple).replace('x86_64-macos.13.0',target)
    put(engine/'bin/clang', wrapper.encode())
    linux = platform.system() == 'Linux'
    if linux:
        # Require a statically linked OpenSSL build, no distro libssl dependency.
        shutil.copy(args.openssl_root/'bin/openssl',engine/'bin/openssl')
        shutil.copy(args.openssl_root/'LICENSE.txt',engine/'OpenSSL-LICENSE.txt')
    else:
        bundle_ssl(args.openssl_root, engine)
    py = Path('bin/python3.12')
    put(base/'python'/py, (args.python_root/py).read_bytes())
    lib = Path('lib/python3.12')
    shutil.copytree(args.python_root/lib, base/'python'/lib, ignore=shutil.ignore_patterns(
        '__pycache__', '*.pyc', 'site-packages', 'config-*', 'ensurepip', 'idlelib', 'lib-dynload'))
    (base/'python'/lib/'lib-dynload').mkdir()
    zig = engine/'zig'
    zig.mkdir()
    for name in ('zig', 'LICENSE'):
        shutil.copy(args.zig_root/name, zig/name)
    if linux:
        shutil.copytree(args.zig_root/'lib',zig/'lib')
        for binary in (zig/'zig',base/'python'/py,engine/'bin/openssl'):
            deps=subprocess.check_output(['readelf','-d',binary],text=True)
            if any(x in deps for x in ('libssl.', 'libcrypto.', 'libpython.')):
                raise ValueError('expected standalone binary: '+str(binary))
        return
    for name in ('lib/include', 'lib/compiler_rt', 'lib/std', 'lib/libc/darwin',
                 'lib/libc/include/any-macos-any'):
        shutil.copytree(args.zig_root/name, zig/name)
    shutil.copy(args.zig_root/'lib/compiler_rt.zig', zig/'lib')
    for path in [zig/'zig', base/'python'/py, engine/'bin/openssl', *engine.glob('bin/*.dylib')]:
        for dep in links(path):
            if not dep.startswith(('/usr/lib/', '/System/Library/', '@loader_path/')):
                raise ValueError(f'External dependency {path}: {dep}')


def check(base, work):
    env = dict(PATH='', HOME=str(work), TMPDIR=str(work))
    def run(*args):
        return subprocess.check_output(args, env=env, cwd=work, text=True, timeout=120).strip()

    cli = base/'bin/moraine'
    ssl = base/'engine/bin/openssl'
    for command, expected in [
        ([base/'engine/zig/zig', 'version'], '0.13.0'),
        ([ssl, 'version'], 'OpenSSL 3.'),
        ([base/'python/bin/python3.12', '-I', '-S', '-B', '-V'], 'Python 3.12.'),
        ([cli, '--version'], 'Moraine '+VERSION),
        ([cli, 'zh', 'run', base/'sdk/examples/chinese/sum.zh'], '55'),
    ]:
        result = run(*command)
        print(result, flush=True)
        if not (result.startswith(expected) if expected.endswith('.') else result == expected):
            raise ValueError(command)
    run(ssl, 'genpkey', '-algorithm', 'ED25519', '-out', 'test.key')
    run(ssl, 'pkey', '-in', 'test.key', '-pubout', '-out', 'test.pub')
    info = json.loads(run(cli, 'registry', 'fingerprint', '--public-key', 'test.pub'))
    run(ssl, 'pkey', '-in', 'test.key', '-pubout', '-outform', 'DER', '-out', 'test.der')
    if info['fingerprint'] != hashlib.sha256((work/'test.der').read_bytes()).hexdigest():
        raise ValueError('incorrect registry fingerprint')
    run(ssl, 'pkeyutl', '-sign', '-rawin', '-inkey', 'test.key', '-in', 'test.der', '-out', 'test.sig')
    run(ssl, 'pkeyutl', '-verify', '-rawin', '-pubin', '-inkey', 'test.pub',
        '-in', 'test.der', '-sigfile', 'test.sig')
    print('Ed25519 verification passed', flush=True)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    skill = json.loads(run(cli, 'skill', 'show', '--json'))
    if skill['sdkVersion'] != VERSION or not any(t['id'] == 'response-example' for t in skill['topics']):
        raise ValueError('missing SDK response skill')
    run(cli, 'new', 'api', '--template', 'zh-web', '--responses', '--port', str(port))
    sources = json.loads(run(cli, 'zh', 'diagnose', '--project', 'api', '--locked',
                             '--checked-sources', 'api/main.zh'))
    if sources['sources'] != ['main.zh', '公共/响应.zh']:
        raise ValueError('response helper not checked')
    run(cli, 'project', 'build', '--locked', '--project', 'api')
    with subprocess.Popen([work/'api/.moraine/server'], cwd=work, env=env) as server:
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError('server exited')
                try:
                    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
                    conn.connect()
                    break
                except ConnectionRefusedError:
                    time.sleep(.05)
            else:
                raise TimeoutError('server startup timed out')
            conn.request('GET', '/health')
            if conn.getresponse().status != 200:
                raise RuntimeError('health check failed')
            conn.close()
            conn.request('GET', '/denied')
            denied = conn.getresponse()
            if (denied.status != 401 or denied.getheader('WWW-Authenticate') != 'Bearer'
                    or json.load(denied) != {'code':10001, 'message':'请先登录', 'data':None}):
                raise RuntimeError('custom response failed')
            conn.close()
            user = {'姓名':'小林', '年龄':25}
            conn.request('POST', '/users/preview', json.dumps(user, ensure_ascii=False).encode(),
                         {'Content-Type':'application/json'})
            response = conn.getresponse()
            if response.status != 200 or json.load(response) != {'code':0, 'message':'成功', 'data':user}:
                raise RuntimeError('JSON round trip failed')
            conn.close()
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('python', 'zig', 'openssl'):
        parser.add_argument('--'+name+'-root', type=Path, required=True)
    parser.add_argument('-o', type=Path, required=True)
    args = parser.parse_args()
    if (platform.system(), platform.machine()) not in TARGETS:
        parser.error('unsupported native host')
    dest = args.o.absolute()
    digest = Path(str(dest)+'.sha256')
    if dest.exists() or digest.exists():
        parser.error('output already exists')
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        work = Path(tmp)
        base = work/('moraine-'+VERSION)
        stage(args, base)
        archive = work/'portable.tar.gz'
        with tarfile.open(archive, 'w:gz', compresslevel=4) as out:
            out.add(base, arcname=base.name)
        shutil.rmtree(base)
        test = work/'clean home'
        test.mkdir()
        with tarfile.open(archive) as src:
            src.extractall(test, filter='data')
        check(test/base.name, test)
        with archive.open('rb') as stream:
            sha = hashlib.file_digest(stream, 'sha256').hexdigest()
        archive.rename(dest)
        digest.write_text(f'{sha}  {dest.name}\n')
        print(dest, sha)


if __name__ == '__main__':
    main()
