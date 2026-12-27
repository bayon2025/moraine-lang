"""Bounded, offline vendor-only package resolution and deterministic lockfiles."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import tempfile

NAME=re.compile(r'[a-z][a-z0-9_-]{0,62}\Z')
VERSION=re.compile(r'(?:0|[1-9][0-9]{0,8})\.(?:0|[1-9][0-9]{0,8})\.(?:0|[1-9][0-9]{0,8})\Z')
ENTRY=re.compile(r'(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.mor\Z')
VENDOR=re.compile(r'vendor/[a-z][a-z0-9_-]{0,62}\Z')
MAX_MANIFEST=16384
MAX_LOCK=65536
MAX_PACKAGES=16
MAX_DEPTH=8
MAX_FILES=64
MAX_SOURCE=1048576
MAX_TOTAL=4194304
MAX_SCAN=4096
FIELDS={'version','name','entry','tests','package_version','dependencies','capabilities'}


def require(condition,message):
    if not condition:raise ValueError(message)


def decode_json(raw):
    def unique(pairs):
        result={}
        for key,value in pairs:
            require(key not in result,'duplicate JSON key: '+key)
            result[key]=value
        return result
    def nonfinite(value):raise ValueError('non-finite JSON number: '+value)
    def finite(value):
        number=float(value)
        if not math.isfinite(number):return nonfinite(value)
        return number
    try:return json.loads(raw.decode('utf-8'),object_pairs_hook=unique,parse_constant=nonfinite,parse_float=finite)
    except RecursionError:raise ValueError('JSON nesting exceeds limit') from None


def open_directory(root,parts):
    directory=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        for part in parts:
            require(part not in ('','.','..','/'),'directory must be confined to package root')
            child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=directory)
            os.close(directory);directory=child
        return directory
    except BaseException:
        os.close(directory)
        raise


def safe_read(root,relative,limit):
    relative=Path(relative)
    require(not relative.is_absolute() and relative.parts and all(p not in ('','.','..') for p in relative.parts),
            'file must be confined to package root')
    directory=open_directory(root,relative.parts[:-1])
    try:
        fd=os.open(relative.parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=directory)
        with os.fdopen(fd,'rb') as stream:
            info=os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_nlink==1,'package file must be a regular non-linked file: '+str(relative))
            data=stream.read(limit+1)
        require(len(data)<=limit,'package file exceeds byte limit: '+str(relative))
        return data
    finally:os.close(directory)


def read_json(path,limit=MAX_MANIFEST):
    path=Path(path)
    return decode_json(safe_read(path.parent,path.name,limit))


def canonical(value):
    return (json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('utf-8')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def version_tuple(value):
    require(isinstance(value,str) and VERSION.fullmatch(value), 'expected exact numeric major.minor.patch')
    return tuple(map(int,value.split('.')))


def version_range(value):
    require(isinstance(value,str),'dependency version must be a string')
    if VERSION.fullmatch(value):
        exact=version_tuple(value);return exact,exact,True
    if value.startswith('^'):
        low=version_tuple(value[1:])
        major,minor,patch=low
        high=(major+1,0,0) if major else ((0,minor+1,0) if minor else (0,0,patch+1))
        return low,high,False
    match=re.fullmatch(r'>=([^ ]+) <([^ ]+)',value)
    if match:
        low,high=map(version_tuple,match.groups())
        require(low<high,'dependency version range is empty or reversed')
        return low,high,False
    raise ValueError('dependency version must be exact, ^X.Y.Z or >=X.Y.Z <A.B.C')


def satisfies(version,constraint):
    number=version_tuple(version);low,high,exact=version_range(constraint)
    return number==low if exact else low<=number<high


def valid_config(config,dependent=False):
    require(isinstance(config,dict) and {'version','name','entry'}<=set(config)<=FIELDS and
            type(config['version']) is int and config['version']==1,'invalid package manifest fields or version')
    require(isinstance(config['name'],str) and NAME.fullmatch(config['name']),'invalid package name')
    require(isinstance(config['entry'],str) and ENTRY.fullmatch(config['entry']) and
            config['entry'].split('/')[0]!='vendor','invalid package entry')
    from moraine_capabilities import validate
    validate(config)
    version=config.get('package_version')
    require(('package_version' not in config and not dependent) or isinstance(version,str) and VERSION.fullmatch(version),
            'package_version must be an exact numeric major.minor.patch')
    deps=config.get('dependencies',{})
    require(isinstance(deps,dict) and len(deps)<=MAX_PACKAGES,'invalid dependency map')
    paths=set()
    for alias,dep in deps.items():
        require(isinstance(alias,str) and NAME.fullmatch(alias),'invalid dependency alias')
        require(isinstance(dep,dict) and set(dep)=={'path','version'},'dependency requires only path and exact version')
        path,want=dep['path'],dep['version']
        require(isinstance(path,str) and VENDOR.fullmatch(path),'dependency path must be vendor/<name>')
        require(path not in paths,'duplicate dependency path: '+path);paths.add(path)
        version_range(want)
    return deps


class Package:
    def __init__(self,root,config):
        self.root=root
        self.config=config
        self.entry=root/config['entry']
        self.dependencies={}
        self.digest=None
        self.content_digest=None


class PackageGraph:
    def __init__(self,manifest,config):
        self.manifest=Path(manifest).absolute()
        self.root=self.manifest.parent.resolve(strict=True)
        require(self.manifest.name=='moraine.json','expected moraine.json project manifest')
        self.manifest=self.root/'moraine.json'
        self.packages={}
        self.files=0
        self.total=0
        self.scanned=0
        self.source_hashes={}
        self.locked=False
        require(read_json(self.manifest)==config,'project manifest changed during resolution')
        self.project=self._load(self.root,config,0,None)
        self.archive_records=self._managed_records(config)

    def _child(self,owner,relative):
        root=owner
        for piece in relative.split('/'):
            root=root/piece
            info=root.lstat()
            require(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode),
                    'dependency path contains a symbolic link or non-directory: '+relative)
        require(root.resolve(strict=True)==root and owner in root.parents,'dependency path leaves package')
        return root

    def _sources(self,package):
        # Hash every .mor source in the package, not arbitrary data or build outputs.
        # Nested vendor packages are hashed independently through declared dependencies.
        rows=[]
        def walk(directory,relative,depth):
            require(depth<=32,'package source tree exceeds depth limit')
            with os.scandir(directory) as iterator:
                entries=[]
                for entry in iterator:
                    self.scanned+=1
                    require(self.scanned<=MAX_SCAN,'package source tree exceeds scan limit')
                    entries.append(entry)
            for entry in sorted(entries,key=lambda e:e.name):
                if entry.name.startswith('.') or entry.name=='vendor':
                    continue
                rel=relative/entry.name
                require(not entry.is_symlink(),'symbolic link in package source tree: '+str(rel))
                if entry.is_dir(follow_symlinks=False):
                    child=os.open(entry.name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=directory)
                    try:walk(child,rel,depth+1)
                    finally:os.close(child)
                elif entry.name.endswith('.mor'):
                    require(entry.is_file(follow_symlinks=False),'package source must be a regular file')
                    require(ENTRY.fullmatch(rel.as_posix()),'invalid package source path: '+str(rel))
                    self.files+=1
                    require(self.files<=MAX_FILES,'package graph exceeds source file limit')
                    content=safe_read(self.root,package.root.relative_to(self.root)/rel,MAX_SOURCE)
                    self.total+=len(content)
                    require(self.total<=MAX_TOTAL,'package graph exceeds source byte limit')
                    content.decode('utf-8')
                    checksum=digest(content)
                    self.source_hashes[package.root/rel]=checksum
                    rows.append((rel.as_posix(),checksum))
        root_fd=open_directory(self.root,package.root.relative_to(self.root).parts)
        try:walk(root_fd,Path(),0)
        finally:os.close(root_fd)
        require(any(path==package.config['entry'] for path,_ in rows),'package entry missing: '+package.config['entry'])
        return sorted(rows)

    def _load(self,root,config,depth,expected):
        require(depth<=MAX_DEPTH,'package dependency graph exceeds depth limit')
        require(root not in self.packages,'duplicate or cyclic package root')
        require(len(self.packages)<MAX_PACKAGES+1,'package graph exceeds dependency limit')
        deps=valid_config(config,expected is not None)
        if expected is not None:
            require(satisfies(config.get('package_version'),expected),'dependency version mismatch: '+str(root.relative_to(self.root)))
        package=Package(root,config)
        self.packages[root]=package
        sources=self._sources(package)
        marker=root/'.moraine-package.json'
        actual=None
        if marker.exists() or marker.is_symlink():
            actual=decode_json(safe_read(self.root,marker.relative_to(self.root),MAX_MANIFEST))
            require(isinstance(actual,dict) and set(actual)=={'format','sha256','dependency_pins'} and
                    type(actual['format']) is int and actual['format']==1 and actual['sha256']==digest(canonical({'manifest':config,'sources':sources,'dependency_pins':actual['dependency_pins']})),
                    'installed package checksum mismatch: '+config['name'])
            package.content_digest=actual['sha256']
        for alias,dep in sorted(deps.items()):
            child=self._child(root,dep['path'])
            package.dependencies[alias]=self._load(child,decode_json(safe_read(self.root,child.relative_to(self.root)/'moraine.json',MAX_MANIFEST)),depth+1,dep['version'])
        links=[(alias,child.root.relative_to(root).as_posix(),child.digest) for alias,child in sorted(package.dependencies.items())]
        if actual is not None:
            require(actual['dependency_pins']=={alias:child.digest for alias,child in package.dependencies.items()},
                    'installed dependency content pin mismatch: '+config['name'])
        package.digest=digest(canonical({'manifest':config,'sources':sources,'dependencies':links}))
        return package

    def _package_for(self,path):
        path=Path(path).absolute()
        if '..' in path.parts:return None
        for root in sorted(self.packages,key=lambda r:len(r.parts),reverse=True):
            if path==root:return self.packages[root]
            if root in path.parents:
                rel=path.relative_to(root)
                # A raw relative import cannot bypass dependency declaration into a vendor tree.
                if 'vendor' in rel.parts:return None
                return self.packages[root]
        return None

    def root_for(self,path):
        package=self._package_for(path)
        return package.root if package else None

    def validate_local(self,owner,target):
        package=self._package_for(owner)
        require(package is not None and self._package_for(target) is package,
                'relative import leaves its package; use a declared pkg:alias')
        require(not Path(target).is_symlink(),'package source may not be a symbolic link')
        return Path(target)

    def import_path(self,owner,spec):
        if not spec.startswith('pkg:'):return None
        alias=spec[4:]
        require(NAME.fullmatch(alias),'invalid package import; expected pkg:alias')
        package=self._package_for(owner)
        require(package is not None and alias in package.dependencies,'undeclared package dependency: '+alias)
        return package.dependencies[alias].entry

    def read_source(self,path):
        path=Path(path).absolute()
        require(self.root_for(path) is not None,'module source is not in a declared package')
        data=safe_read(self.root,path.relative_to(self.root),MAX_SOURCE)
        self.check_source(path,data)
        return data

    def check_source(self,path,data):
        if not self.locked:return
        path=Path(path).absolute()
        if self.root_for(path) is None:return
        require(path in self.source_hashes and digest(data)==self.source_hashes[path],
                'locked package source changed after graph validation: '+str(path.relative_to(self.root)))

    def _managed_records(self,config):
        relative=Path('vendor/.moraine-resolution.json');marker=self.root/relative
        if not marker.exists() and not marker.is_symlink():return {}
        data=decode_json(safe_read(self.root,relative,MAX_LOCK))
        require(isinstance(data,dict) and set(data)=={'version','dependencies_sha256','packages'} and
                type(data['version']) is int and data['version']==1 and
                data['dependencies_sha256']==digest(canonical(config.get('dependencies',{}))),
                'managed package resolution is stale or invalid; explicitly run package resolve --update')
        rows=data['packages'];require(isinstance(rows,list) and len(rows)==len(self.packages)-1,
                                      'managed package resolution records differ')
        expected={}
        for path,pkg in self.packages.items():
            if path==self.root:continue
            rel=path.relative_to(self.root).as_posix()
            expected[rel]={'path':rel,'name':pkg.config['name'],'version':pkg.config['package_version'],
                           'sha256':pkg.digest,'content_sha256':pkg.content_digest}
        found={};identities={}
        for row in rows:
            require(isinstance(row,dict) and set(row) in ({'path','name','version','sha256','content_sha256','archive_sha256'},{'path','name','version','sha256','content_sha256','archive_sha256','source'}),
                    'invalid managed package record')
            path=row['path'];archive=row['archive_sha256']
            require(isinstance(path,str) and path in expected and path not in found and
                    isinstance(archive,str) and re.fullmatch(r'[0-9a-f]{64}',archive) and
                    {k:v for k,v in row.items() if k not in ('archive_sha256','source')}==expected[path] and
                    isinstance(row['content_sha256'],str) and re.fullmatch(r'[0-9a-f]{64}',row['content_sha256']),
                    'managed package record does not match installed content')
            require(identities.setdefault(row['name'],archive)==archive,'managed package has conflicting identities')
            found[path]=row
        sources=[row.get('source') for row in found.values()]
        if sources:
            same=sources[0]
            require(all(src==same for src in sources),'mixed signed repository provenance')
            if same is not None:
                require(isinstance(same,dict) and set(same)=={'kind','repo','fingerprint'} and same['kind']=='signed-registry' and
                        isinstance(same['repo'],str) and NAME.fullmatch(same['repo']) and
                        isinstance(same['fingerprint'],str) and re.fullmatch(r'[0-9a-f]{64}',same['fingerprint']),
                        'invalid signed repository provenance')
        vendor=self.root/'vendor';names={'.moraine-resolution.json',*[Path(dep['path']).name for dep in config.get('dependencies',{}).values()]}
        with os.scandir(vendor) as scan:
            actual=set()
            for entry in scan:
                actual.add(entry.name)
                require(len(actual)<=MAX_PACKAGES+1,'managed vendor contains unexpected entries')
        require(actual==names,'managed vendor contains unexpected entries')
        return found

    def lock_data(self):
        records=[]
        for root,package in sorted(self.packages.items(),key=lambda pair:pair[0].relative_to(self.root).as_posix()):
            relative=root.relative_to(self.root).as_posix()
            records.append(self.archive_records.get(relative,{'path':relative,'name':package.config['name'],
                            'version':package.config.get('package_version'),'sha256':package.digest}))
        return {'version':1,'root_sha256':self.project.digest,'packages':records}

    def check_lock(self):
        lock=self.root/'moraine.lock'
        require(lock.is_file() and not lock.is_symlink(),'missing or invalid moraine.lock; run moraine project lock explicitly')
        actual=read_json(lock,MAX_LOCK)
        require(canonical(actual)==canonical(self.lock_data()),'moraine.lock is stale or does not match the local package graph; run project lock explicitly')

    def write_lock(self):
        lock=self.root/'moraine.lock'
        require(not lock.is_symlink() and (not lock.exists() or lock.is_file()),'lock output must be a regular non-symlink file')
        with tempfile.TemporaryDirectory(prefix='.moraine-lock-',dir=self.root) as work:
            temporary=Path(work)/'moraine.lock'
            temporary.write_bytes(canonical(self.lock_data()))
            os.replace(temporary,lock)
        return lock


def resolve_project(manifest,config,locked=False):
    graph=PackageGraph(manifest,config)
    if locked:
        graph.check_lock()
        graph.locked=True
    return graph
