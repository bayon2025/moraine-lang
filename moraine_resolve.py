"""Offline cache and deterministic bounded resolver, with exact managed vendor snapshots."""
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

from moraine_archive import (archive_data, bounded_names, expected, populate, project_config,
                             read_archive, verify_tree)
from moraine_packages import (MAX_DEPTH, MAX_FILES, MAX_LOCK, MAX_PACKAGES, MAX_TOTAL,
                              canonical, digest, read_json, require, satisfies, version_tuple)

MAX_CACHE_FILES=128
MAX_CACHE_BYTES=32*1024*1024
MAX_STEPS=4096
CACHE_NAME=re.compile(r'[0-9a-f]{64}\.morpkg\Z')
HASH=re.compile(r'[0-9a-f]{64}\Z')
RESOLUTION='.moraine-resolution.json'


def entry(path):
    config,files,checksum,pins=read_archive(path)
    raw=canonical(archive_data(config,files,pins))
    return (config,files,checksum,pins,digest(raw),raw)


def directory(path,create=False):
    if create and not path.exists() and not path.is_symlink():path.mkdir(mode=0o700)
    require(path.is_dir() and not path.is_symlink(),'cache must be a real directory (not a symlink)')
    return path.resolve(strict=True)


def load_cache(root,owned_lock=False,trust=None):
    signed=(root/'index.json').exists() or (root/'index.json').is_symlink() or (root/'index.sig').exists() or (root/'index.sig').is_symlink()
    if signed:
        require(not owned_lock,'signed cache cannot be modified with unsigned cache-add')
        from moraine_registry import read_cache
        return read_cache(root,trust)
    require(trust is None,'explicit trust requires a signed cache; unsigned local cache refused')
    lock=root/'.moraine-cache-lock'
    if not owned_lock:require(not lock.exists() and not lock.is_symlink(),'cache busy; retry after cache-add')
    entries={};identities={};size=0
    with os.scandir(root) as scan:
        for item in scan:
            if item.name=='.moraine-cache-lock':continue
            require(CACHE_NAME.fullmatch(item.name) and item.is_file(follow_symlinks=False) and not item.is_symlink(),
                    'unexpected or linked cache entry: '+item.name)
            require(len(entries)<MAX_CACHE_FILES,'cache exceeds 128 archive limit')
            require(size+item.stat(follow_symlinks=False).st_size<=MAX_CACHE_BYTES,'cache exceeds byte limit')
            value=entry(Path(item.path));config,_,_,_,sha,raw=value
            size+=len(raw);require(size<=MAX_CACHE_BYTES,'cache exceeds byte limit')
            require(item.name==sha+'.morpkg','cache content-address mismatch: '+item.name)
            key=(config['name'],config['package_version'])
            require(identities.setdefault(key,sha)==sha,'same-version cache content conflict: '+key[0]+'@'+key[1])
            entries[sha]=value
    if not owned_lock:
        require(not lock.exists() and not lock.is_symlink(),'cache busy; retry after cache-add')
        require(bounded_names(root,MAX_CACHE_FILES)=={sha+'.morpkg' for sha in entries},'cache changed during read; retry')
    return entries


def checked_merge(existing,values):
    combined={**existing,**values};identities={}
    require(len(combined)<=MAX_CACHE_FILES and sum(len(v[5]) for v in combined.values())<=MAX_CACHE_BYTES,'cache capacity exceeded')
    for sha,value in combined.items():
        config=value[0];key=(config['name'],config['package_version'])
        require(identities.setdefault(key,sha)==sha,'same-version cache content conflict: '+key[0]+'@'+key[1])
    return combined


def cache_add(path,paths):
    require(1<=len(paths)<=MAX_CACHE_FILES,'supply 1..128 archives')
    values={};size=0
    for path_entry in paths:
        value=entry(path_entry)
        if value[4] not in values:size+=len(value[5])
        require(size<=MAX_CACHE_BYTES,'supplied archives exceed byte limit')
        values[value[4]]=value
    root=directory(path,True);lock=root/'.moraine-cache-lock'
    try:lock.mkdir()
    except FileExistsError:raise ValueError('cache busy or stale lock; inspect before retry')
    added=[]
    try:
        existing=load_cache(root,owned_lock=True)
        combined=checked_merge(existing,values)
        # Temporary writes live inside our exclusive lock directory, never visible as archive entries.
        for sha,value in sorted(values.items()):
            if sha in existing:continue
            temporary=lock/(sha+'.tmp');temporary.write_bytes(value[5])
            require(entry(temporary)[4]==sha,'temporary cache archive checksum mismatch')
            destination=root/(sha+'.morpkg')
            os.link(temporary,destination);added.append(destination);temporary.unlink()
        return {'version':1,'added':len(added),'cached':len(combined)}
    except BaseException:
        for path in added:path.unlink()
        raise
    finally:
        for p in lock.glob('*.tmp'):p.unlink()
        lock.rmdir()


class Resolver:
    def __init__(self,cache):
        self.cache=cache;self.index={};self.steps=0;self.memo={}
        for value in cache.values():self.index.setdefault(value[0]['name'],[]).append(value)
        for values in self.index.values():values.sort(key=lambda item:version_tuple(item[0]['package_version']),reverse=True)

    def tick(self):
        self.steps+=1;require(self.steps<=MAX_STEPS,'dependency resolution exceeds bounded search limit')

    def candidates(self,name,want):
        return [v for v in self.index.get(name,[]) if satisfies(v[0]['package_version'],want)]

    def build(self,value,trail=()):
        self.tick()
        config,files,checksum,pins,sha,_=value;name=config['name']
        require(name not in trail,'dependency cycle: '+' -> '.join((*trail,name)))
        require(len(trail)<MAX_DEPTH,'dependency depth exceeds limit')
        if sha in self.memo:return self.memo[sha]
        children=[];links=[]
        for alias,dep in sorted(config.get('dependencies',{}).items()):
            child_name,want=expected(dep);child=None;errors=[]
            for candidate in self.candidates(child_name,want):
                try:possibility=self.build(candidate,(*trail,name))
                except ValueError as err:
                    if self.steps>MAX_STEPS:raise
                    errors.append(str(err));continue
                if possibility[5]==pins[alias]:child=possibility;break
            require(child is not None,'missing or incompatible pinned dependency: '+name+' -> '+child_name+' '+want+
                    (' ('+errors[0]+')' if errors else ''))
            children.append((dep['path'],child));links.append((alias,dep['path'],child[5]))
        graph=digest(canonical({'manifest':config,'sources':sorted((p,digest(content)) for p,content in files.items()),'dependencies':links}))
        tree=(config,files,checksum,children,pins,graph,sha)
        # Memoize only successful complete trees (never cycle failures).
        self.identities([tree]);self.memo[sha]=tree
        return tree

    @staticmethod
    def identity_rows(tree,path):
        require(path.count('vendor/')<=MAX_DEPTH,'resolved package depth exceeds limit')
        config,files,checksum,children,_,graph,sha=tree
        yield ({'path':path,'name':config['name'],'version':config['package_version'],'sha256':graph,
                'archive_sha256':sha,'content_sha256':checksum},len(files),sum(map(len,files.values())))
        for relative,child in children:
            yield from Resolver.identity_rows(child,path+'/'+relative)

    def identities(self,trees):
        identities={};count=files=size=0
        for tree in trees:
            for record,n,b in self.identity_rows(tree,''):
                name=record['name'];sha=record['archive_sha256']
                require(identities.setdefault(name,sha)==sha,'transitive version/content conflict: '+name)
                count+=1;files+=n;size+=b
                require(count<=MAX_PACKAGES and files<=MAX_FILES and size<=MAX_TOTAL,'resolved package tree exceeds limits')
        return identities

    def forest(self,deps,pinned=None):
        choices=[];errors=[]
        for alias,dep in sorted(deps.items()):
            name,want=expected(dep);trees=[]
            for value in self.candidates(name,want):
                try:
                    tree=self.build(value)
                    identities=self.identities([tree])
                    if pinned is not None and any(pinned.get(n)!=s for n,s in identities.items()):continue
                    trees.append(tree)
                except ValueError as err:
                    if self.steps>MAX_STEPS:raise
                    errors.append(str(err))
            require(trees,'no compatible offline package for '+alias+' ('+name+' '+want+')'+
                    ('; '+errors[-1] if errors else ''))
            choices.append((dep['path'],trees))
        def search(i,selected):
            self.tick()
            if i==len(choices):return selected
            path,trees=choices[i]
            for tree in trees:
                try:self.identities([t for _,t in selected]+[tree])
                except ValueError as err:
                    errors.append(str(err));continue
                result=search(i+1,[*selected,(path,tree)])
                if result is not None:return result
            return None
        solution=search(0,[])
        require(solution is not None,'dependency conflict: '+(errors[-1] if errors else 'no compatible combination'))
        identities=self.identities([tree for _,tree in solution])
        if pinned is not None:require(identities==pinned,'locked package set changed; use --update explicitly')
        return solution


def simple_tree(tree):
    # Existing archive verifier/populator uses a six-field tree tuple.
    config,files,checksum,children,pins,graph,_=tree
    return config,files,checksum,[(rel,simple_tree(child)) for rel,child in children],pins,graph


def metadata(deps,forest,source=None):
    rows=[record for path,tree in forest for record,_,_ in Resolver.identity_rows(tree,path)]
    if source is not None:
        for row in rows:row['source']=source
    return {'version':1,'dependencies_sha256':digest(canonical(deps)),
            'packages':sorted(rows,key=lambda row:row['path'])}


def pin_map(rows):
    require(isinstance(rows,list) and len(rows)<=MAX_PACKAGES+1,'invalid locked package records')
    result={}
    for row in rows:
        require(isinstance(row,dict),'invalid locked package record')
        if row.get('path')=='.':continue
        name=row.get('name');sha=row.get('archive_sha256')
        require(isinstance(name,str) and isinstance(sha,str) and HASH.fullmatch(sha),
                'lock lacks archive identity; explicit --update required (legacy local lock)')
        require(result.setdefault(name,sha)==sha,'conflicting locked package identities: '+name)
    return result


def managed_source(rows):
    if not rows:return None
    source=rows[0].get('source')
    require(all(row.get('source')==source for row in rows),'mixed repository identities in resolution')
    if source is not None:
        require(isinstance(source,dict) and set(source)=={'kind','repo','fingerprint'} and source['kind']=='signed-registry' and
                isinstance(source['repo'],str) and isinstance(source['fingerprint'],str) and HASH.fullmatch(source['fingerprint']),
                'invalid signed repository provenance')
    return source

def source_for_trust(trust):
    if trust is None:return None
    from moraine_registry import trust_file
    info,_=trust_file(trust)
    return {'kind':'signed-registry','repo':info['repo'],'fingerprint':info['fingerprint']}


def allowed_source(previous,current,trust,update):
    if previous is None or previous==current:return True
    if not update or trust is None or current is None or previous.get('repo')!=current.get('repo'):return False
    from moraine_registry import trust_file
    state,_=trust_file(trust)
    return state.get('format')==2 and not state['disabled'] and previous.get('fingerprint') in state['revoked']


def verify_managed(vendor,cache,resolver):
    require(vendor.is_dir() and not vendor.is_symlink(),'vendor must be a real directory')
    actual=read_json(vendor/RESOLUTION,MAX_LOCK)
    require(isinstance(actual,dict) and set(actual)=={'version','dependencies_sha256','packages'} and
            type(actual['version']) is int and actual['version']==1 and isinstance(actual['dependencies_sha256'],str) and
            HASH.fullmatch(actual['dependencies_sha256']),'invalid managed resolution lock')
    rows=actual['packages'];pin_map(rows);forest=[];seen=set()
    for row in rows:
        path=row.get('path')
        require(isinstance(path,str) and path not in seen,'invalid or duplicate managed package path');seen.add(path)
        if re.fullmatch(r'vendor/[a-z][a-z0-9_-]{0,62}',path):
            sha=row['archive_sha256'];require(sha in cache,'old locked archive absent from cache: '+row['name'])
            tree=resolver.build(cache[sha]);forest.append((path,tree))
    require(forest,'managed snapshot has no direct packages')
    expected_rows=sorted([r for path,t in forest for r,_,_ in Resolver.identity_rows(t,path)],key=lambda row:row['path'])
    source=managed_source(rows)
    if source is not None:
        for row in expected_rows:row['source']=source
    require(expected_rows==rows,'managed resolution lock differs from cached dependency graph')
    require(bounded_names(vendor,MAX_PACKAGES+1)=={RESOLUTION,*[Path(path).name for path,_ in forest]},'managed vendor contains extra files')
    for path,tree in forest:verify_tree(vendor/Path(path).name,simple_tree(tree))
    resolver.identities([t for _,t in forest])
    return actual


def resolve(project,cache_path,update,trust=None):
    root,config=project_config(project);deps=config.get('dependencies',{})
    require(deps,'project declares no dependencies')
    source=source_for_trust(trust);cache=load_cache(directory(cache_path),trust=trust);resolver=Resolver(cache)
    require(source==source_for_trust(trust),'trust file changed during cache verification')
    vendor=root/'vendor';lock=root/'.moraine-resolve-lock';old=None
    try:lock.mkdir()
    except FileExistsError:raise ValueError('project resolver busy or stale lock; inspect before retry')
    try:
        require(read_json(root/'moraine.json')==config,'project manifest changed during resolution')
        if vendor.exists() or vendor.is_symlink():
            require(vendor.is_dir() and not vendor.is_symlink(),'vendor must be a real directory')
            if any(vendor.iterdir()):
                require((vendor/RESOLUTION).is_file() and not (vendor/RESOLUTION).is_symlink(),
                        'existing vendor is not a managed snapshot; refusing to overwrite local packages')
                old=verify_managed(vendor,cache,resolver)
                old_source=managed_source(old['packages'])
                require(allowed_source(old_source,source,trust,update),'signed project repository trust mismatch; refusing unsigned or different source')
                require(old_source==source or update,'repository provenance changed; use --update explicitly')
                if not update:
                    existing_lock=root/'moraine.lock'
                    if existing_lock.exists() or existing_lock.is_symlink():
                        saved_lock=read_json(existing_lock,MAX_LOCK);records=saved_lock.get('packages') if isinstance(saved_lock,dict) else None
                        require(isinstance(records,list) and all(isinstance(row,dict) for row in records),'invalid project lock packages')
                        locked_source=managed_source([r for r in records if r.get('path')!='.'])
                        require(allowed_source(locked_source,source,trust,update),'signed project lock repository trust mismatch')
                    require(old['dependencies_sha256']==digest(canonical(deps)),'dependency declarations changed; use --update explicitly')
                    return {'version':1,'status':'locked','packages':old['packages']}
        pinned=None
        project_lock=root/'moraine.lock'
        if project_lock.exists() or project_lock.is_symlink():
            saved=read_json(project_lock,MAX_LOCK);require(isinstance(saved,dict) and saved.get('version')==1,'invalid project lock')
            records=saved.get('packages')
            require(isinstance(records,list) and all(isinstance(row,dict) for row in records),'invalid project lock packages')
            locked_source=managed_source([r for r in records if r.get('path')!='.'])
            require(allowed_source(locked_source,source,trust,update),'signed project lock repository trust mismatch')
            if old is None and not update:pinned=pin_map(records)
        forest=resolver.forest(deps,pinned)
        resolved=metadata(deps,forest,source)
        if pinned is not None:
            prior=[r for r in saved['packages'] if r.get('path')!='.']
            require(prior==resolved['packages'],'project lock dependency paths or content changed; use --update explicitly')
        if old==resolved:return {'version':1,'status':'unchanged','packages':resolved['packages']}
        # Stage a complete snapshot; copy no files from an untrusted mutable vendor.
        work=Path(tempfile.mkdtemp(prefix='.moraine-resolve-stage-',dir=root));staged=work/'vendor';previous=work/'previous-vendor'
        committed=False
        try:
            staged.mkdir()
            for path,tree in forest:populate(staged/Path(path).name,simple_tree(tree))
            (staged/RESOLUTION).write_bytes(canonical(resolved))
            verify_managed(staged,cache,resolver)
            require(read_json(root/'moraine.json')==config,'project manifest changed during resolution')
            if vendor.exists():
                if old is not None:require(verify_managed(vendor,cache,resolver)==old,'vendor changed during resolution')
                else:require(not any(vendor.iterdir()),'vendor changed during resolution')
                os.rename(vendor,previous)
            try:os.rename(staged,vendor);committed=True
            except BaseException:
                if previous.exists():
                    try:os.rename(previous,vendor)
                    except OSError:raise ValueError('rollback blocked; previous vendor preserved at '+str(previous)) from None
                raise
        finally:
            # Never erase the only prior snapshot if rollback itself failed.
            if committed or not previous.exists():shutil.rmtree(work)
        return {'version':1,'status':'resolved','packages':resolved['packages']}
    finally:lock.rmdir()


def cli(args):
    if args.action=='cache-add':output=cache_add(args.cache,args.archives)
    elif args.action=='cache-list':
        output={'version':1,'source':source_for_trust(args.trust) or {'kind':'unsigned-local'},'archives':[{'name':v[0]['name'],'version':v[0]['package_version'],'archive_sha256':sha,
                  'content_sha256':v[2]} for sha,v in sorted(load_cache(directory(args.cache),trust=args.trust).items())]}
    else:output=resolve(args.project,args.cache,args.update,args.trust)
    print(json.dumps(output,sort_keys=True));return 0
