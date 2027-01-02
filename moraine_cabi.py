"""Offline inspection of scalar C ABI bundles. No library is loaded."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import shutil
from moraine_version import VERSION as SDK_VERSION

from moraine_packages import NAME, VERSION, canonical, decode_json, digest, require, safe_read

SCALARS = ('i32', 'u32', 'i64', 'u64', 'f32', 'f64')
MAX_LIBRARY = 64 * 1024 * 1024


def validate_exports(exports, prefix):
    require(isinstance(exports, list) and 0 < len(exports) <= 4096, 'invalid export count')
    seen = set()
    for row in exports:
        require(isinstance(row, dict) and set(row) == {'name', 'parameters', 'result'}, 'invalid export')
        name = row['name']
        require(isinstance(name, str) and re.fullmatch('[A-Za-z][A-Za-z0-9_]*', name)
                and name.startswith(prefix + '_') and name != prefix + '_' and name not in seen,
                'invalid or duplicate export name')
        seen.add(name)
        params = row['parameters']
        require(isinstance(params, list) and all(t in SCALARS for t in params)
                and row['result'] in (*SCALARS, 'unit'), 'unsupported C ABI signature')


def inspect_bundle(root, target, pin=None):
    raw = safe_read(root, 'abi.json', 1024 * 1024)
    checksum = digest(raw)
    if pin is not None:
        require(checksum == pin, 'abi.json SHA-256 mismatch')
    info = decode_json(raw)
    fields = {'format','abi','sdk_version','package','package_version','target','source_sha256','exports','files'}
    require(isinstance(info, dict) and set(info) == fields and raw == canonical(info),
            'expected canonical abi.json')
    require(type(info['format']) is int and info['format'] == 1 and info['abi'] in ('moraine-c-scalar-preview', 'external-c-scalar-preview'),
            'unsupported C ABI bundle')
    require(info['target'] == target, 'bundle target does not match host')
    for key, pattern in [('package', NAME), ('package_version', VERSION), ('sdk_version', VERSION),
                         ('source_sha256', re.compile('[a-f0-9]{64}'))]:
        require(isinstance(info[key], str) and pattern.fullmatch(info[key]), 'invalid ' + key)
    prefix = info['package'].replace('-', '_')
    validate_exports(info['exports'], prefix)
    header = prefix + '.h'
    library = 'lib' + prefix
    files = info['files']
    require(isinstance(files, dict), 'invalid bundle files')
    shared = '.dylib' if '-apple-' in target else '.so'
    library += '.a' if library + '.a' in files else shared
    require(set(files) == {header, library}, 'unexpected bundle filenames')
    with os.scandir(root) as entries:
        for item in entries:
            require(item.name in files or item.name == 'abi.json', 'unexpected bundle contents')
    for name in (header, library):
        data = safe_read(root, name, MAX_LIBRARY if name == library else 1024 * 1024)
        require(data and digest(data) == files[name], 'SHA-256 mismatch: ' + name)
    if library.endswith('.a'):
        require(data.startswith(b'!<arch>\n'), 'expected a regular static archive')
    return info, checksum, library, data


def pack(args, target):
    from moraine import Parser, Compiler, Error
    require(NAME.fullmatch(args.name) and VERSION.fullmatch(args.version), 'invalid package name or version')
    prefix = args.name.replace('-', '_')
    raw = safe_read(args.declarations.parent, args.declarations.name, 256 * 1024)
    try:
        parser = Parser(raw.decode('utf8'))
        functions, *rest = parser.file()
        require(not any(rest) and not parser.public_traits and all(f[4] == 'extern' for f in functions),
                'expected only extern "C" functions')
        exports = [{'name': n.text, 'parameters': [t for _, t in params], 'result': ret}
                   for n, params, ret, _, _ in functions]
        validate_exports(exports, prefix)
        header = Compiler.render_header((*f[:4], 'export') for f in functions).encode()
    except Error as err:
        raise ValueError('invalid C declarations: ' + str(err)) from None
    library = safe_read(args.archive.parent, args.archive.name, MAX_LIBRARY)
    require(library.startswith(b'!<arch>\n') and len(library)>8, 'expected regular static archive')
    files = {prefix+'.h': header, 'lib'+prefix+'.a': library}
    info = dict(format=1, abi='external-c-scalar-preview', sdk_version=SDK_VERSION, target=target,
                package=args.name, package_version=args.version, source_sha256=digest(raw),
                exports=exports, files={k:digest(v) for k,v in files.items()})
    files['abi.json'] = canonical(info)
    require(len(files['abi.json'])<=1024*1024, 'manifest too large')
    args.output.mkdir(mode=0o700)
    try:
        for name, data in files.items():
            with (args.output/name).open('xb') as f:
                f.write(data)
    except OSError:
        shutil.rmtree(args.output)
        raise
    print(digest(files['abi.json']))
    return 0


def bind(args,target):
    from moraine import RESERVED
    from moraine_packages import MAX_SOURCE
    info, pin, library, _ = inspect_bundle(args.bundle, target, args.sha256)
    require(library.endswith('.a'), 'bindings require a static archive')
    config = dict(version=1, name=info['package'], package_version=info['package_version'],
                  entry='lib.mor', capabilities=['ffi','unsafe'])
    lines = ['// Reviewed ABI pin: ' + pin]
    symbols = {item['name'] for item in info['exports']}
    for row in info['exports']:
        name, result = row['name'], row['result']
        wrapper = 'call_' + name
        require(name not in RESERVED and wrapper not in symbols, 'binding name collision: ' + name)
        params = ','.join(f'p{i}:{t}' for i,t in enumerate(row['parameters']))
        values = ','.join(f'p{i}' for i in range(len(row['parameters'])))
        lines.append(f'extern "C" fn {name}({params})->{result};')
        call = f'{name}({values});'
        if result != 'unit':
            call = 'return ' + call
        lines.append(f'pub fn {wrapper}({params})->{result} {{unsafe {{{call}}}}}')
    source = ('\n'.join(lines)+'\n').encode()
    require(len(source)<=MAX_SOURCE, 'binding too large')
    args.output.mkdir(mode=0o700)
    try:
        (args.output/'moraine.json').write_bytes(canonical(config))
        (args.output/'lib.mor').write_bytes(source)
    except OSError:
        shutil.rmtree(args.output)
        raise
    print(args.output)
    return 0


def main(argv, target):
    parser = argparse.ArgumentParser(prog='moraine cabi')
    commands = parser.add_subparsers(dest='action', required=True)
    verify = commands.add_parser('verify')
    verify.add_argument('bundle', type=Path)
    verify.add_argument('--sha256')
    bundle = commands.add_parser('pack', help='package a trusted local archive and reviewed extern declarations')
    bundle.add_argument('--archive', required=True, type=Path)
    bundle.add_argument('--declarations', required=True, type=Path)
    bundle.add_argument('--name', required=True)
    bundle.add_argument('--version', required=True)
    bundle.add_argument('-o','--output', required=True, type=Path)
    binding = commands.add_parser('bind', help='generate a reviewable native wrapper package')
    binding.add_argument('bundle',type=Path)
    binding.add_argument('--sha256', required=True)
    binding.add_argument('-o','--output',required=True,type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == 'bind':return bind(args,target)
        if args.action == 'pack':
            return pack(args, target)
        info, checksum, library, _ = inspect_bundle(args.bundle, target, args.sha256)
        print(json.dumps(dict(info, abi_sha256=checksum, library=library), sort_keys=True))
        return 0
    except (ValueError, OSError) as err:
        print('moraine cabi:', err, file=sys.stderr)
        return 1


def link_input(root, pin, target, modules, trusted, directory):
    """Check all project and dependency declarations, then stage verified bytes."""
    info, _, library, data = inspect_bundle(root, target, pin)
    require(library.endswith('.a'), 'project linking requires a static archive')
    signatures = {row['name']:(row['parameters'], row['result']) for row in info['exports']}
    found = False
    for path, (functions, _, _) in modules.items():
        if path in trusted:
            continue
        for name, params, result, _, mode in functions:
            if mode != 'extern':
                continue
            found = True
            require(signatures.get(name.text) == ([t for _, t in params], result),
                    'missing or mismatched C ABI declaration: ' + name.text)
    require(found, 'project has no external C declarations')
    staged = directory/'verified.a'
    staged.write_bytes(data)
    return staged
