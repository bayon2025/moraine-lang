"""Deterministic uncompressed source archives, installed into verified local vendor trees."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from moraine_packages import (ENTRY, MAX_DEPTH, MAX_FILES, MAX_MANIFEST, MAX_PACKAGES,
                              MAX_SOURCE, MAX_TOTAL, canonical, decode_json, digest,
                              read_json, require, resolve_project, safe_read, valid_config, satisfies)

FORMAT=1
SUFFIX='.morpkg'
MAX_ARCHIVE=6*1024*1024
MARKER='.moraine-package.json'
HEX=re.compile(r'[0-9a-f]{64}\Z')


def fingerprint(config,rows,pins):
    return digest(canonical({'manifest':config,'sources':sorted(rows),'dependency_pins':pins}))


def archive_data(config,files,pins=None):
    rows=[(name,digest(content)) for name,content in sorted(files.items())]
    return {'format':FORMAT,'manifest':config,'sha256':fingerprint(config,rows,pins or {}),'dependency_pins':pins or {},
            'files':[{'path':name,'sha256':checksum,
                      'data':base64.b64encode(files[name]).decode('ascii')} for name,checksum in rows]}


def read_archive(path):
    raw=safe_read(path.parent,path.name,MAX_ARCHIVE)
    value=decode_json(raw)
    require(isinstance(value,dict) and set(value)=={'format','manifest','sha256','files','dependency_pins'} and
            type(value['format']) is int and value['format']==FORMAT,'invalid package archive format')
    config=value['manifest'];deps=valid_config(config,dependent=True)
    pins=value['dependency_pins']
    require(isinstance(pins,dict) and set(pins)==set(deps) and all(isinstance(x,str) and HEX.fullmatch(x) for x in pins.values()),'invalid archive dependency content pins')
    require(len(canonical(config))<=MAX_MANIFEST,'archive manifest exceeds limit')
    require(isinstance(value['sha256'],str) and HEX.fullmatch(value['sha256']),'invalid package archive checksum')
    rows=value['files'];require(isinstance(rows,list) and 1<=len(rows)<=MAX_FILES,'invalid archive file count')
    files={};casefold=set();directories={};total=0
    for row in rows:
        require(isinstance(row,dict) and set(row)=={'path','sha256','data'},'invalid archive file record')
        name=row['path'];encoded=row['data'];checksum=row['sha256']
        require(isinstance(name,str) and ENTRY.fullmatch(name) and 'vendor' not in name.split('/') and
                len(name.split('/'))<=32,'invalid archive source path')
        require(name.casefold() not in casefold,'duplicate or case-colliding archive path: '+name)
        # File/directory collisions fail before extraction on case-insensitive as well as case-sensitive hosts.
        for old in casefold:
            require(not old.startswith(name.casefold()+'/') and not name.casefold().startswith(old+'/'),
                    'archive path collides with a directory')
        for directory in Path(name).parents:
            key=directory.as_posix().casefold();spelling=directory.as_posix()
            require(directories.setdefault(key,spelling)==spelling,'case-colliding archive directory')
        casefold.add(name.casefold())
        require(isinstance(encoded,str) and len(encoded)<=4*((MAX_SOURCE+2)//3),'archive source exceeds limit')
        try:content=base64.b64decode(encoded,validate=True)
        except (ValueError,UnicodeError):raise ValueError('invalid archive source encoding') from None
        require(len(content)<=MAX_SOURCE and isinstance(checksum,str) and digest(content)==checksum,
                'archive source checksum mismatch: '+name)
        content.decode('utf-8');total+=len(content)
        require(total<=MAX_TOTAL,'archive exceeds source byte limit')
        files[name]=content
    require(config['entry'] in files,'archive entry missing')
    # Canonical form also rejects alternate encodings, file order, and a modified content manifest.
    require(canonical(archive_data(config,files,pins))==raw,'archive content checksum or canonical encoding mismatch')
    return config,files,value['sha256'],pins


def project_config(path):
    root=path.resolve(strict=True)
    require(root.is_dir(),'project root must be a directory')
    config=read_json(root/'moraine.json');valid_config(config)
    return root,config


def pack(project,output):
    root,config=project_config(project);valid_config(config,dependent=True)
    graph=resolve_project(root/'moraine.json',config)
    files={path.relative_to(root).as_posix():graph.read_source(path)
           for path in graph.source_hashes if graph.root_for(path)==root}
    for name,data in files.items():
        require(digest(data)==graph.source_hashes[root/name],'package source changed during pack: '+name)
    require(read_json(root/'moraine.json')==config,'package manifest changed during pack')
    pins={alias:pkg.digest for alias,pkg in graph.project.dependencies.items()}
    raw=canonical(archive_data(config,files,pins))
    require(len(raw)<=MAX_ARCHIVE,'package archive exceeds size limit')
    require(output.suffix==SUFFIX and not output.exists() and not output.is_symlink(),
            'package output must be a new .morpkg file')
    parent=output.parent.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix='.morpkg-',dir=parent) as td:
        candidate=Path(td)/'package.morpkg';candidate.write_bytes(raw)
        read_archive(candidate)
        # Atomic publication without overwriting an existing file, even if another pack wins the race.
        os.link(candidate,parent/output.name)
    return config,digest(raw)


def expected(dep):
    return dep['path'].split('/')[1],dep['version']


def select_archives(paths):
    require(1<=len(paths)<=MAX_PACKAGES,'supply between 1 and 16 archives')
    archives={}
    for path in paths:
        config,files,checksum,pins=read_archive(path)
        name=config['name']
        if name in archives:
            old=archives[name]
            require(old[0]['package_version']==config['package_version'] and old[2]==checksum and old[3]==pins,
                    'package version or content conflict: '+name)
        archives[name]=(config,files,checksum,pins)
    return archives


def dependency_plan(name,want,archives):
    used=set();files=0;size=0;nodes=0
    def visit(name,want,trail):
        nonlocal files,size,nodes
        require(len(trail)<MAX_DEPTH,'archive dependency graph exceeds depth limit')
        require(name not in trail,'archive dependency cycle: '+' -> '.join((*trail,name)))
        require(name in archives,'missing dependency archive: '+name+'@'+want)
        config,contents,checksum,pins=archives[name]
        require(satisfies(config['package_version'],want),'dependency version conflict: '+name+' requires '+want+
                ', archive provides '+config['package_version'])
        nodes+=1;files+=len(contents);size+=sum(map(len,contents.values()))
        require(nodes<=MAX_PACKAGES and files<=MAX_FILES and size<=MAX_TOTAL,'installed dependency tree exceeds package graph limits')
        used.add(name)
        children=[];links=[]
        for alias,dep in sorted(config.get('dependencies',{}).items()):
            child=visit(*expected(dep),(*trail,name))
            require(child[5]==pins[alias],'dependency content pin mismatch: '+name+' -> '+alias)
            children.append((dep['path'],child));links.append((alias,dep['path'],child[5]))
        graph_hash=digest(canonical({'manifest':config,'sources':sorted((rel,digest(data)) for rel,data in contents.items()),'dependencies':links}))
        return config,contents,checksum,children,pins,graph_hash
    tree=visit(name,want,())
    require(used==set(archives),'unused dependency archive(s): '+', '.join(sorted(set(archives)-used)))
    return tree


def bounded_names(path,limit):
    names=set()
    with os.scandir(path) as scan:
        for item in scan:
            names.add(item.name)
            require(len(names)<=limit,'directory entry limit exceeded')
    return names


def verify_tree(path,tree):
    config,files,checksum,children,pins,_=tree
    require(path.is_dir() and not path.is_symlink(),'installed package root missing or linked')
    require(read_json(path/'moraine.json')==config,'installed manifest differs: '+config['name'])
    require(read_json(path/MARKER)=={'format':FORMAT,'sha256':checksum,'dependency_pins':pins},'installed package marker differs')
    # Verify the entire non-vendor tree, not only imported files.
    expected_files={'moraine.json',MARKER,*files}
    seen=set();directories={str(Path(f).parent) for f in expected_files}
    directories.update(str(p) for f in expected_files for p in Path(f).parents)
    limit=0
    def walk(directory,relative):
        nonlocal limit
        with os.scandir(directory) as entries:
            for entry in entries:
                limit+=1;require(limit<=4096,'installed source scan exceeds limit')
                if relative==Path('.') and entry.name=='vendor':continue
                child=relative/entry.name;name=child.as_posix()
                require(not entry.is_symlink(),'installed package contains a symlink')
                if entry.is_dir(follow_symlinks=False):
                    require(name in directories,'unexpected installed directory: '+name)
                    walk(Path(entry.path),child)
                else:
                    require(name in expected_files and entry.is_file(follow_symlinks=False),'unexpected installed file: '+name)
                    seen.add(name)
                    if name in files:require(safe_read(path,name,MAX_SOURCE)==files[name],
                                            'installed source checksum mismatch: '+name)
    walk(path,Path('.'));require(seen==expected_files,'installed source file missing')
    vendor=path/'vendor'
    if children:
        require(vendor.is_dir() and not vendor.is_symlink(),'installed vendor directory missing or linked')
        require(bounded_names(vendor,MAX_PACKAGES)=={Path(rel).name for rel,_ in children},
                'installed vendor directory differs')
    else:require(not vendor.exists() and not vendor.is_symlink(),'unexpected installed vendor directory')
    for rel,child in children:verify_tree(path/rel,child)


def populate(path,tree):
    config,files,checksum,children,pins,_=tree
    path.mkdir()
    (path/'moraine.json').write_bytes(canonical(config))
    (path/MARKER).write_bytes(canonical({'format':FORMAT,'sha256':checksum,'dependency_pins':pins}))
    for rel,content in files.items():
        target=path/rel;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(content)
    if children:
        (path/'vendor').mkdir()
        for rel,child in children:populate(path/rel,child)


def install(project,alias,paths):
    root,config=project_config(project);deps=config.get('dependencies',{})
    require(alias in deps,'declare the exact dependency alias in moraine.json before installing')
    dep=deps[alias];name,want=expected(dep)
    tree=dependency_plan(name,want,select_archives(paths))
    # Share the project mutation lock with the cache resolver.
    lock=root/'.moraine-resolve-lock'
    try:lock.mkdir()
    except FileExistsError:raise ValueError('package install is busy (or stale lock); inspect it before retrying') from None
    try:
        vendor=root/'vendor'
        if not vendor.exists():vendor.mkdir()
        require(vendor.is_dir() and not vendor.is_symlink(),'project vendor must be a real directory')
        require(not (vendor/'.moraine-resolution.json').exists() and not (vendor/'.moraine-resolution.json').is_symlink(),
                'managed vendor uses package resolve; do not mix archive install and resolution')
        dest=root/dep['path']
        require(read_json(root/'moraine.json')==config,'project manifest changed during install')
        identity={}
        def remember(name,version,checksum):
            old=identity.setdefault(name,(version,checksum))
            require(old[0]==version,'dependency version conflict across installed packages: '+name)
            require(old[1]==checksum,'dependency content conflict for exact version: '+name+'@'+str(version))
        def collect(branch):
            child_config,_,checksum,children,_,_=branch
            remember(child_config['name'],child_config['package_version'],checksum)
            for _,child in children:collect(child)
        collect(tree)
        for other,other_dep in sorted(deps.items()):
            if other==alias:continue
            other_root=root/other_dep['path']
            if not other_root.exists() and not other_root.is_symlink():continue
            require(other_root.is_dir() and not other_root.is_symlink(),'existing dependency root must not be linked')
            other_config=read_json(other_root/'moraine.json')
            require(satisfies(other_config.get('package_version'),other_dep['version']),'existing dependency version mismatch: '+other)
            other_graph=resolve_project(other_root/'moraine.json',other_config)
            for pkg in other_graph.packages.values():
                rows=[(file.relative_to(pkg.root).as_posix(),checksum)
                      for file,checksum in other_graph.source_hashes.items() if other_graph.root_for(file)==pkg.root]
                remember(pkg.config['name'],pkg.config.get('package_version'),fingerprint(pkg.config,rows,{alias:child.digest for alias,child in pkg.dependencies.items()}))
        if dest.exists() or dest.is_symlink():
            verify_tree(dest,tree);return 'already installed',dest
        with tempfile.TemporaryDirectory(prefix='.moraine-install-',dir=vendor) as td:
            stage=Path(td)/name;populate(stage,tree);verify_tree(stage,tree)
            require(read_json(root/'moraine.json')==config,'project manifest changed during install')
            require(not dest.exists() and not dest.is_symlink(),'package destination already exists; refusing overwrite')
            os.rename(stage,dest)
        return 'installed',dest
    finally:lock.rmdir()


def main(argv):
    parser=argparse.ArgumentParser(prog='moraine package',description='Explicit offline source package archives; no registry, network or install scripts.')
    sub=parser.add_subparsers(dest='action',required=True)
    def project_action(name,help):
        p=sub.add_parser(name,help=help);p.add_argument('--project',type=Path,default=Path('.'));return p
    p=project_action('pack','pack own package sources (not its vendored dependencies)');p.add_argument('-o','--output',required=True,type=Path)
    p=sub.add_parser('verify',help='verify canonical archive integrity');p.add_argument('archive',type=Path)
    p=sub.add_parser('interface',help='check and print the ordinary source interface of an archive')
    p.add_argument('archive',type=Path);p.add_argument('--dependency',type=Path,action='append',default=[])
    p=sub.add_parser('compare',help='compare checked source interfaces of two exact package versions')
    p.add_argument('old',type=Path);p.add_argument('new',type=Path)
    p.add_argument('--old-dependency',type=Path,action='append',default=[])
    p.add_argument('--new-dependency',type=Path,action='append',default=[])

    p=project_action('install','install a declared alias with all required archives');p.add_argument('--alias',required=True);p.add_argument('archives',type=Path,nargs='+')
    project_action('tree','show resolved dependency tree and content fingerprints as JSON')
    project_action('list','list resolved packages and content fingerprints as JSON')
    p=sub.add_parser('cache-add',help='add verified archives to an explicit reusable local cache');p.add_argument('--cache',type=Path,required=True);p.add_argument('archives',type=Path,nargs='+')
    p=sub.add_parser('cache-list',help='list and verify shared cached archives');p.add_argument('--cache',type=Path,required=True);p.add_argument('--trust',type=Path)
    p=project_action('resolve','resolve all declared dependencies using only an explicit local cache');p.add_argument('--cache',type=Path,required=True);p.add_argument('--update',action='store_true');p.add_argument('--trust',type=Path)
    args=parser.parse_args(argv)
    try:
        if args.action in ('interface','compare'):
            from moraine_interface import cli
            return cli(args)
        if args.action in ('cache-add','cache-list','resolve'):
            from moraine_resolve import cli
            return cli(args)
        if args.action=='pack':
            config,checksum=pack(args.project,args.output);print(f"{config['name']}@{config['package_version']} archive_sha256={checksum}")
        elif args.action=='verify':
            config,files,checksum,pins=read_archive(args.archive);print(json.dumps({'format':FORMAT,'name':config['name'],'version':config['package_version'],'files':len(files),'content_sha256':checksum,'archive_sha256':digest(canonical(archive_data(config,files,pins))),'dependency_pins':pins},sort_keys=True))
        elif args.action=='install':
            status,path=install(args.project,args.alias,args.archives);print(status+': '+str(path))
        else:
            root,config=project_config(args.project);graph=resolve_project(root/'moraine.json',config)
            if args.action=='list':output=graph.lock_data()
            else:
                def branch(pkg):
                    return {'name':pkg.config['name'],'version':pkg.config.get('package_version'),'sha256':pkg.digest,
                            'dependencies':{alias:branch(child) for alias,child in sorted(pkg.dependencies.items())}}
                output={'version':1,'project':branch(graph.project)}
            print(json.dumps(output,sort_keys=True))
        return 0
    except (ValueError,OSError,UnicodeError,RecursionError) as err:
        print('package error: '+str(err),file=sys.stderr);return 1
