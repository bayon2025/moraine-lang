"""Reproducible, offline source release archives and strict integrity checks."""
import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import tarfile
import tempfile
import zlib

ROOT=Path(__file__).resolve().parent
MANIFEST='RELEASE-MANIFEST.json'
FORMAT=1
MAX_FILES=512
MAX_FILE=2*1024*1024
MAX_DATA=16*1024*1024
MAX_TAR=32*1024*1024
MAX_GZIP=16*1024*1024
VERSION_RE=re.compile(r'[0-9]{1,4}\.[0-9]{1,4}(?:\.[0-9]{1,4})?\Z')
# Deliberate source-only release contents; no directory walk, caches, vendor installs,
# generated images, lockfiles, local user documents, or historical dist artifacts.
REQUIRED=frozenset("""
moraine
moraine.py
moraine_bare.py
moraine_doctor.py
moraine_fmt.py
moraine_llvm.py
moraine_lsp.py
moraine_packages.py
moraine_release.py
moraine_version.py
LICENSE
THIRD_PARTY_NOTICES.md
CONTRIBUTING.md
SECURITY.md
README.md
START.md
IDE.md
SPEC.md
TOUR.md
BOOT.md
KERNEL.md
SDK.md
PACKAGES.md
tools/sdk_smoke.py
bare/kernel-x86.S
bare/linux-x86_64.S
bare/multiboot-x86.S
bare/multiboot-x86.ld
bare/serial-i386.inc
bare/user-app.S
bare/user-app.ld
stdlib/core.mor
stdlib/fs.mor
stdlib/host.c
stdlib/io.mor
stdlib/net.mor
stdlib/stats.mor
stdlib/text.mor
editors/README.md
editors/vscode/language-configuration.json
editors/vscode/package.json
editors/vscode/syntaxes/moraine.tmLanguage.json
examples/boot-files/binary.bin
examples/boot-files/empty.bin
examples/boot-files/sample.txt
examples/borrow-packet/host.c
examples/borrow-packet/main.mor
examples/borrow-packet/packets.mor
examples/callback.mor
examples/core-stats/main.mor
examples/core-target.mor
examples/count-newlines.mor
examples/editor-demo/main.mor
examples/editor-demo/moraine.json
examples/editor-demo/score.mor
examples/freestanding-boot/checksum.mor
examples/freestanding-boot/main.mor
examples/freestanding.mor
examples/host.c
examples/kernel-console/boot-archive.mor
examples/kernel-console/main.mor
examples/kernel-console/memory-map.mor
examples/kernel-console/user.mor
examples/morconfig/fixtures/sample.txt
examples/morconfig/main.mor
examples/morconfig/moraine.json
examples/morcopy/main.mor
examples/morcopy/moraine.json
examples/morfind/fixtures/sample/README.md
examples/morfind/fixtures/sample/src/中文 日志.txt
examples/morfind/fixtures/sample/日志目录/other.txt
examples/morfind/format.mor
examples/morfind/main.mor
examples/morfind/moraine.json
examples/morlog/fixtures/sample.txt
examples/morlog/main.mor
examples/morlog/moraine.json
examples/morserve/http.mor
examples/morserve/main.mor
examples/morserve/moraine.json
examples/morstat/fixtures/empty.txt
examples/morstat/fixtures/letters.txt
examples/morstat/main.mor
examples/morstat/moraine.json
examples/owned-buffer-host.c
examples/owned-buffer.mor
examples/package-demo/main.mor
examples/package-demo/moraine.json
examples/package-demo/user.mor
examples/package-demo/vendor/math/math.mor
examples/package-demo/vendor/math/moraine.json
examples/package-demo/vendor/math/vendor/offset/moraine.json
examples/package-demo/vendor/math/vendor/offset/offset.mor
examples/pcm-peak-host.c
examples/pcm-peak.mor
examples/pcm-peak.py
examples/resource-report/host.c
examples/resource-report/main.mor
examples/resource-report/score.mor
examples/save-packet-host.c
examples/save-packet.mor
examples/sdk.json
examples/stream-stat/main.mor
examples/user-apps/abi.mor
examples/user-apps/archive-abi.mor
examples/user-apps/archive-deny.mor
examples/user-apps/cat.mor
examples/user-apps/count.mor
examples/user-apps/hello.mor
examples/user-apps/probe.mor
examples/user-apps/stat.mor
tests/test_bare.py
tests/test_bare_app.py
tests/test_bare_archive.py
tests/test_compiler.py
tests/test_compiler_stress.py
tests/test_doctor.py
tests/test_formatter.py
tests/test_hosted_io.py
tests/test_fs_tools.py
tests/test_kernel.py
tests/test_kernel_boot_archive.py
tests/test_kernel_memory_map.py
tests/test_lsp.py
tests/test_net.py
tests/test_packages.py
tests/test_project_init.py
tests/test_sdk_profiles.py
tests/test_sdk_smoke.py
tests/test_text_tools.py
tests/test_release.py
""".strip().splitlines())
OPTIONAL=frozenset({'VALIDATION.md','RELEASE.md'})
ALLOWED=REQUIRED|OPTIONAL


def require(condition,message):
    if not condition:raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def normalized_mode(path):
    return 0o755 if path=='moraine' else 0o644


def valid_version(version):
    return isinstance(version,str) and VERSION_RE.fullmatch(version)


def source_version(blob):
    text=blob.decode('utf-8')
    match=re.search(r"^VERSION\s*=\s*['\"]([0-9.]+)['\"]\s*$",text,re.M)
    require(match is not None and valid_version(match[1]),'invalid release source version')
    return match[1]


def canonical_json(value):
    return (json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('utf-8')


def parse_json(blob):
    def unique(pairs):
        result={}
        for key,value in pairs:
            require(key not in result,'duplicate release manifest key')
            result[key]=value
        return result
    def nonfinite(value):raise ValueError('invalid release manifest number')
    try:return json.loads(blob.decode('utf-8'),object_pairs_hook=unique,parse_constant=nonfinite)
    except RecursionError:raise ValueError('release manifest nesting exceeds limit') from None


def read_file(root,path,limit):
    parts=Path(path).parts
    require(parts and not Path(path).is_absolute() and all(p not in ('','.','..') for p in parts),'invalid release input path')
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        for part in parts[:-1]:
            child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            os.close(fd);fd=child
        source=os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
        with os.fdopen(source,'rb') as stream:
            info=os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_nlink==1,'release input is not a regular non-linked file: '+str(path))
            data=stream.read(limit+1)
        require(len(data)<=limit,'release input exceeds byte limit: '+str(path))
        return data
    finally:os.close(fd)


def manifest_for(version,files):
    return {'format':FORMAT,'version':version,'files':[
        {'path':name,'mode':normalized_mode(name),'size':len(data),'sha256':sha(data)}
        for name,data in sorted(files.items())]}


def tar_bytes(version,files,manifest):
    prefix='moraine-'+version+'/'
    all_files={**files,MANIFEST:manifest}
    sink=io.BytesIO()
    with tarfile.open(fileobj=sink,mode='w',format=tarfile.USTAR_FORMAT) as archive:
        for name,data in sorted(all_files.items()):
            entry=tarfile.TarInfo(prefix+name)
            entry.type=tarfile.REGTYPE
            entry.size=len(data)
            entry.mode=normalized_mode(name)
            entry.uid=entry.gid=entry.mtime=0
            entry.uname=entry.gname=''
            archive.addfile(entry,io.BytesIO(data))
    result=sink.getvalue()
    require(len(result)<=MAX_TAR,'release tar exceeds size limit')
    return result


def gzip_bytes(data):
    sink=io.BytesIO()
    with gzip.GzipFile(filename='',fileobj=sink,mode='wb',compresslevel=9,mtime=0) as output:
        output.write(data)
    result=sink.getvalue()
    require(len(result)<=MAX_GZIP,'release gzip exceeds size limit')
    return result


def decode_gzip(data):
    require(10<=len(data)<=MAX_GZIP and data[:4]==b'\x1f\x8b\x08\x00' and data[4:8]==b'\x00'*4,
            'release must use a single gzip stream with zero timestamp and no extra fields')
    try:
        decoder=zlib.decompressobj(31)
        raw=decoder.decompress(data,MAX_TAR+1)
    except zlib.error:raise ValueError('invalid gzip release') from None
    require(len(raw)<=MAX_TAR and decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail,
            'truncated, oversized or multiple gzip streams')
    return raw


def verify_bytes(data):
    raw=decode_gzip(data)
    files={};version=None;total=0;manifest=None
    try:
        with tarfile.open(fileobj=io.BytesIO(raw),mode='r:') as archive:
            for member in archive:
                require(len(files)+(manifest is not None)<MAX_FILES,'release exceeds file count limit')
                name=member.name
                prefix,separator,path=name.partition('/')
                require(separator and prefix.startswith('moraine-') and valid_version(prefix.removeprefix('moraine-')),
                        'invalid release archive prefix')
                found=prefix.removeprefix('moraine-')
                if version is None:version=found
                require(found==version and path in (ALLOWED|{MANIFEST}),
                        'unexpected, absolute or traversal release path: '+name)
                require(path not in files and not (path==MANIFEST and manifest is not None),'duplicate release member: '+path)
                require(member.type==tarfile.REGTYPE and member.mode==normalized_mode(path) and
                        member.uid==member.gid==member.mtime==0 and not member.uname and not member.gname and
                        not member.linkname and not member.pax_headers and not member.sparse,
                        'release member is not normalized regular data: '+path)
                require(0<=member.size<=MAX_FILE,'release member exceeds size limit')
                total+=member.size
                require(total<=MAX_DATA,'release payload exceeds size limit')
                stream=archive.extractfile(member)
                require(stream is not None,'release data missing')
                content=stream.read(member.size+1)
                require(len(content)==member.size,'truncated release member')
                if path==MANIFEST:manifest=content
                else:files[path]=content
    except (tarfile.TarError,EOFError) as error:raise ValueError('invalid release tar: '+str(error)) from None
    require(version is not None and manifest is not None and REQUIRED<=files.keys(),'release manifest or required source files missing')
    require(source_version(files['moraine_version.py'])==version,'release source version does not match archive version')
    expected=manifest_for(version,files)
    declared=parse_json(manifest)
    require(declared==expected and manifest==canonical_json(expected),'release manifest or file digest mismatch')
    # Exact canonical tar comparison rejects hidden extension records, alternate names,
    # changed metadata/padding, and ignored trailing records even if a tar parser accepts them.
    require(raw==tar_bytes(version,files,manifest),'release tar is noncanonical or contains hidden/trailing data')
    return {'version':version,'files':len(files),'sha256':sha(data)}


def build_release(output,root=ROOT):
    root=Path(root).resolve(strict=True)
    output=Path(output).absolute()
    require(not output.is_symlink() and (not output.exists() or output.is_file()),'output must be a regular non-symlink file')
    require(output.resolve() not in {root/path for path in ALLOWED},'release output cannot overwrite an included source')
    files={};total=0
    for name in sorted(ALLOWED):
        try:content=read_file(root,name,MAX_FILE)
        except FileNotFoundError:
            if name in OPTIONAL:continue
            raise
        files[name]=content;total+=len(content)
        require(len(files)<MAX_FILES and total<=MAX_DATA,'release payload exceeds structural limits')
    version=source_version(files['moraine_version.py'])
    manifest=canonical_json(manifest_for(version,files))
    data=gzip_bytes(tar_bytes(version,files,manifest))
    summary=verify_bytes(data)
    with tempfile.TemporaryDirectory(prefix='.moraine-release-',dir=output.parent) as work:
        stage=Path(work)/'release.tar.gz'
        stage.write_bytes(data)
        os.replace(stage,output)
    return summary


def verify_release(path):
    path=Path(path).absolute()
    return verify_bytes(read_file(path.parent.resolve(strict=True),path.name,MAX_GZIP))


def main(argv,root=None):
    parser=argparse.ArgumentParser(prog='moraine release',description=__doc__)
    commands=parser.add_subparsers(dest='action',required=True)
    build=commands.add_parser('build')
    build.add_argument('-o','--output',type=Path,required=True)
    verify=commands.add_parser('verify')
    verify.add_argument('archive',type=Path)
    args=parser.parse_args(argv)
    try:
        summary=build_release(args.output,ROOT if root is None else root) if args.action=='build' else verify_release(args.archive)
        print(' '.join(f'{key}={value}' for key,value in summary.items()))
        return 0
    except (OSError,ValueError,UnicodeError) as error:
        print('moraine release: '+str(error),file=sys.stderr)
        return 1


if __name__=='__main__':raise SystemExit(main(sys.argv[1:]))
