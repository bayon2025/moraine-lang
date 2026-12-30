"""Offline signed repository snapshots; Ed25519 through OpenSSL, never custom crypto."""
import argparse
import contextlib
import base64
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

from moraine_packages import NAME, VERSION, canonical, decode_json, digest, require, safe_read
from moraine_resolve import entry, MAX_CACHE_FILES, MAX_CACHE_BYTES, directory

INDEX='index.json';SIGNATURE='index.sig'
HASH=re.compile(r'[0-9a-f]{64}\Z')
MAX_INDEX=262144
MAX_PUBLIC=16384
# RFC 8410 SPKI algorithm identifier id-Ed25519 (OID 1.3.101.112), no params.
ED_HEADER=bytes.fromhex('302a300506032b6570032100')


def openssl(*args):
    command=shutil.which('openssl');require(command is not None,'OpenSSL with Ed25519 support is required')
    try:
        result=subprocess.run([command,*map(str,args)],stdin=subprocess.DEVNULL,capture_output=True,timeout=15)
    except subprocess.TimeoutExpired:raise ValueError('OpenSSL operation timed out') from None
    require(result.returncode==0,'OpenSSL key/signature operation failed (Ed25519 required)')
    return result.stdout


def public_der(key,private=False):
    info=key.lstat();require(stat.S_ISREG(info.st_mode) and info.st_nlink==1 and info.st_size<=MAX_PUBLIC,
                            'key must be a bounded regular non-linked file')
    if private:
        require(info.st_mode & 0o077 == 0,'private signing key must not be accessible to group or other users')
        # Never copy private key bytes or print OpenSSL stderr.
        data=openssl('pkey','-in',key,'-pubout','-outform','DER')
    else:
        # Snapshot public key for safe parse; input is PEM only.
        raw=safe_read(key.parent,key.name,MAX_PUBLIC)
        with tempfile.TemporaryDirectory() as d:
            staged=Path(d)/'public.pem';staged.write_bytes(raw)
            data=openssl('pkey','-pubin','-in',staged,'-outform','DER')
    require(len(data)==44 and data.startswith(ED_HEADER),'only Ed25519 SPKI keys are supported')
    return data


def trust_file(path):
    raw=safe_read(path.parent,path.name,MAX_INDEX);value=decode_json(raw)
    base={'format','repo','fingerprint','public_key'}
    require(isinstance(value,dict) and type(value.get('format')) is int and value['format'] in (1,2) and
            set(value)==(base if value['format']==1 else base|{'epoch','disabled','revoked','sequence','accepted_epoch','index_sha256','packages','history'}) and
            isinstance(value['repo'],str) and NAME.fullmatch(value['repo']) and
            isinstance(value['fingerprint'],str) and HASH.fullmatch(value['fingerprint']),'invalid explicit trust file')
    try:der=base64.b64decode(value['public_key'],validate=True)
    except (ValueError,TypeError):raise ValueError('invalid trusted public key encoding') from None
    require(len(der)==44 and der.startswith(ED_HEADER) and digest(der)==value['fingerprint'] and canonical(value)==raw,
            'trusted public key fingerprint mismatch')
    if value['format']==2:
        require(type(value['epoch']) is int and 1<=value['epoch']<=2**53-1 and type(value['disabled']) is bool and
                type(value['sequence']) is int and 0<=value['sequence']<=2**53-1 and type(value['accepted_epoch']) is int and
                0<=value['accepted_epoch']<=value['epoch'],'invalid trust lifecycle state')
        for field in ('revoked','history'):
            rows=value[field];require(isinstance(rows,list) and len(rows)<=128 and all(isinstance(x,str) and HASH.fullmatch(x) for x in rows) and
                                     len(set(rows))==len(rows),'invalid trust history')
        require(value['disabled']==(value['fingerprint'] in value['revoked']),'invalid revoked key state')
        if value['sequence']:
            require(isinstance(value['index_sha256'],str) and HASH.fullmatch(value['index_sha256']) and value['accepted_epoch']>0,
                    'invalid accepted rollback floor')
            index_shape({'format':1,'repo':value['repo'],'sequence':value['sequence'],'expires':1,'packages':value['packages']})
        else:require(value['index_sha256'] is None and value['accepted_epoch']==0 and value['packages']==[],'invalid initial rollback floor')
    return value,der


def state_v2(value):
    return {**value,'format':2,'epoch':1,'disabled':False,'revoked':[],'sequence':0,'accepted_epoch':0,
            'index_sha256':None,'packages':[],'history':[]}


@contextlib.contextmanager
def trust_lock(path):
    lock=path.parent/('.'+path.name+'.state-lock')
    try:lock.mkdir()
    except FileExistsError:raise ValueError('trust state busy or stale lock') from None
    try:yield
    finally:lock.rmdir()


def write_state(path,state):
    raw=canonical(state);require(len(raw)<=MAX_INDEX,'trust state exceeds size limit')
    with tempfile.TemporaryDirectory(prefix='.trust-state-',dir=path.parent) as d:
        temp=Path(d)/'state'
        fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(temp,path)
        directory_fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(directory_fd)
        finally:os.close(directory_fd)


def active(trust):
    require(trust['format']==2,'legacy trust requires registry upgrade-trust with the accepted cache')
    require(not trust['disabled'],'repository active key is revoked; independent recovery required')


def check_floor(index,raw,trust,accepted=False):
    active(trust)
    require(index.get('epoch',1)==trust['epoch'],'repository key epoch mismatch')
    require(index['sequence']>=trust['sequence'],'repository sequence rollback rejected')
    if index['sequence']==trust['sequence']:
        require(digest(raw)==trust['index_sha256'] and trust['accepted_epoch']==trust['epoch'],'same sequence different signed index rejected')
    if accepted:require(index['sequence']==trust['sequence'],'index has not been accepted; explicit registry import required')
    before={(r['name'],r['version']):r for r in trust['packages']}
    after={(r['name'],r['version']):r for r in index['packages']}
    require(all(after.get(k) in (v,dict(v,withdrawn=True)) for k,v in before.items()),'repository update removes or replaces previously trusted package')


def advance(trust,index,raw):
    if digest(raw)==trust['index_sha256']:return trust
    history=list(trust['history'])
    if trust['index_sha256'] is not None:history.append(trust['index_sha256'])
    require(len(history)<=128,'accepted snapshot history limit reached')
    return {**trust,'history':history,'sequence':index['sequence'],'accepted_epoch':index.get('epoch',1),
            'index_sha256':digest(raw),'packages':index['packages']}


def create_trust(repo,key,fingerprint,output):
    require(NAME.fullmatch(repo) and HASH.fullmatch(fingerprint),'invalid repository ID or trusted fingerprint')
    der=public_der(key);require(digest(der)==fingerprint,'public key does not match independently supplied fingerprint')
    value=state_v2({'format':1,'repo':repo,'fingerprint':fingerprint,'public_key':base64.b64encode(der).decode('ascii')})
    fd=os.open(output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:stream.write(canonical(value))
    return {'repo':repo,'fingerprint':fingerprint}


def identity_record(row):
    return {k:v for k,v in row.items() if k!="withdrawn"}


def record(value):
    config,_,content,_,archive,_=value
    return {'name':config['name'],'version':config['package_version'],'archive_sha256':archive,'content_sha256':content}


def index_shape(value):
    require(isinstance(value,dict) and set(value) in ({'format','repo','sequence','expires','packages'},{'format','repo','epoch','sequence','expires','packages'}) and
            type(value['format']) is int and value['format'] in (1,2) and ((value['format']==1 and 'epoch' not in value) or (value['format']==2 and type(value.get('epoch')) is int and 1<=value['epoch']<=2**53-1)) and isinstance(value['repo'],str) and NAME.fullmatch(value['repo']) and
            type(value['sequence']) is int and 1<=value['sequence']<=2**53-1 and
            type(value['expires']) is int and 1<=value['expires']<=2**53-1,'invalid repository index metadata')
    rows=value['packages'];require(isinstance(rows,list) and 1<=len(rows)<=MAX_CACHE_FILES,'invalid index package count')
    seen=set();addresses=set()
    for row in rows:
        require(isinstance(row,dict) and set(row)-{'withdrawn'}=={'name','version','archive_sha256','content_sha256'} and row.get('withdrawn',True) is True and
                isinstance(row['name'],str) and NAME.fullmatch(row['name']) and isinstance(row['version'],str) and VERSION.fullmatch(row['version']) and
                all(isinstance(row[key],str) and HASH.fullmatch(row[key]) for key in ('archive_sha256','content_sha256')),
                'invalid index package record')
        identity=(row['name'],row['version']);address=row['archive_sha256']
        require(identity not in seen and address not in addresses,'duplicate/conflicting signed package identity')
        seen.add(identity);addresses.add(address)
    require(rows==sorted(rows,key=lambda r:(r['name'],r['version'])),'index rows not canonical order')


def sign_index(repo,sequence,expires,key,paths,output,epoch=1,withdrawn=()):
    require(1<=len(paths)<=MAX_CACHE_FILES,'invalid package count')
    values={};size=0
    for path in paths:
        item=entry(path);sha=item[4];require(sha not in values,'duplicate input archive')
        size+=len(item[5]);require(size<=MAX_CACHE_BYTES,'repository archive byte limit exceeded')
        values[sha]=item
    index={'format':2,'repo':repo,'epoch':epoch,'sequence':sequence,'expires':expires,
           'packages':sorted([record(v) for v in values.values()],key=lambda r:(r['name'],r['version']))}
    for row in index['packages']:
        if row['archive_sha256'] in withdrawn:row['withdrawn']=True
    index_shape(index);require(not output.exists() and not output.is_symlink(),'repository output must be new')
    public=public_der(key,private=True)
    with tempfile.TemporaryDirectory(prefix='.registry-sign-',dir=output.parent.resolve(strict=True)) as work:
        staged=Path(work)/'snapshot';staged.mkdir()
        (staged/INDEX).write_bytes(canonical(index))
        openssl('pkeyutl','-sign','-rawin','-inkey',key,'-in',staged/INDEX,'-out',staged/SIGNATURE)
        require((staged/SIGNATURE).stat().st_size==64,'invalid Ed25519 signature size')
        for sha,item in values.items():(staged/(sha+'.morpkg')).write_bytes(item[5])
        # Verify the actual signature before publication; no private key copied.
        verify_snapshot(staged,{'repo':repo,'fingerprint':digest(public)},public,allow_expired=True)
        require(not output.exists() and not output.is_symlink(),'repository output collision')
        os.rename(staged,output)
    return {'repo':repo,'sequence':sequence,'fingerprint':digest(public),'packages':len(values)}


def publish(repo,sequence,expires,key,paths,output,trust_path,previous=None,withdraw=()):
    """Build a new cumulative static snapshot using a dedicated publisher trust floor."""
    parent=output.parent.resolve(strict=True);output=parent/output.name
    trust_path=trust_path.parent.resolve(strict=True)/trust_path.name
    require(output not in trust_path.parents and output!=trust_path,'trust state must be outside output')
    require(not output.exists() and not output.is_symlink(),'repository output must be new')
    with trust_lock(trust_path):
        trust,der=trust_file(trust_path);active(trust)
        require(repo==trust['repo'] and public_der(key,private=True)==der,
                'publisher repository/key must match explicitly pinned trust')
        require(expires>int(time.time()),'publication expiry must be in the future')
        prior_paths=[]
        withdrawn=set()
        require(not withdraw or previous is not None,"withdrawal needs previous snapshot")
        if previous is not None:
            # Current key or an exact formerly accepted index after key rotation.
            prev_raw=safe_read(previous,INDEX,MAX_INDEX)
            prev_hash=digest(prev_raw)
            known={trust['index_sha256'],*trust['history']}
            prev,items,_,_=verify_snapshot(previous,trust,der,allow_expired=True,
                                          known_hashes=known if prev_hash in known else None)
            require(prev['sequence']<sequence and prev.get('epoch',1)<=trust['epoch'],
                    'publication must advance previous sequence/epoch')
            require(prev_hash in known or prev.get('epoch',1)==trust['epoch'],
                    'previous snapshot epoch not trusted')
            prior={r['name']+'@'+r['version']:r for r in prev['packages']}
            require(set(withdraw)<=prior.keys(),"unknown withdrawal")
            withdrawn={r['archive_sha256'] for k,r in prior.items() if k in withdraw or r.get('withdrawn')}
            prior_paths=[previous/(sha+'.morpkg') for sha in items]
        else:
            require(trust['sequence'] in (0,sequence),'previous signed snapshot required for continuing publication')
        # Merge by content identity; identical repeats are harmless, replacements are not.
        require(len(paths)<=MAX_CACHE_FILES,'invalid package count')
        merged={}
        for path in [*prior_paths,*paths]:
            item=entry(path);row=record(item);identity=(row['name'],row['version'])
            require(identity not in merged or merged[identity][0]==row,
                    'publication replaces existing package version: '+row['name'])
            merged[identity]=(row,path)
        with tempfile.TemporaryDirectory(prefix='.registry-publish-',dir=parent) as tmp:
            staged=Path(tmp)/'snapshot'
            sign_index(repo,sequence,expires,key,[v[1] for v in merged.values()],staged,trust['epoch'],withdrawn)
            index,_,raw,_=verify_snapshot(staged,trust,der)
            require([identity_record(row) for row in index['packages']]==sorted([v[0] for v in merged.values()],key=lambda r:(r['name'],r['version'])),'archive changed during publication')
            # Enforce predecessor continuity; exact retries after floor-first failure allowed.
            if trust['sequence'] and index['sequence']!=trust['sequence']:
                require(previous is not None and prev_hash==trust['index_sha256'],
                        'previous snapshot does not match publisher rollback floor')
            check_floor(index,raw,trust)
            if previous is not None:
                before={(r['name'],r['version']):r for r in prev['packages']}
                after={(r['name'],r['version']):r for r in index['packages']}
                require(all(after.get(k) in (v,dict(v,withdrawn=True)) for k,v in before.items()),'publication removes previous packages')
            require(not output.exists() and not output.is_symlink(),'repository output collision')
            next_state=advance(trust,index,raw)
            if next_state!=trust:write_state(trust_path,next_state)
            os.rename(staged,output)
        return {'repo':repo,'epoch':trust['epoch'],'sequence':sequence,'expires':expires,
                'fingerprint':trust['fingerprint'],'index_sha256':digest(raw),'packages':len(merged),
                'status':'published-local'}


def verify_snapshot(root,trust,der,allow_expired=False,known_hashes=None):
    root=directory(root);raw=safe_read(root,INDEX,MAX_INDEX);index=decode_json(raw);index_shape(index)
    require(canonical(index)==raw,'index is not canonical JSON')
    require(index['repo']==trust['repo'],'repository ID does not match pinned trust')
    signature=safe_read(root,SIGNATURE,64);require(len(signature)==64,'invalid Ed25519 signature size')
    if known_hashes is not None:
        require(digest(raw) in known_hashes,'existing cache is not a previously accepted snapshot')
    else:verify_signature(raw,signature,der)
    if not allow_expired:require(index['expires']>int(time.time()),'signed repository index expired')
    items={};size=0;expected={INDEX,SIGNATURE}
    for row in index['packages']:
        sha=row['archive_sha256'];name=sha+'.morpkg';expected.add(name)
        path=root/name
        info=path.lstat();require(stat.S_ISREG(info.st_mode) and info.st_nlink==1,'linked or non-regular repository archive')
        require(size+info.st_size<=MAX_CACHE_BYTES,'repository archive byte limit exceeded')
        item=entry(path);require(record(item)==identity_record(row),'signed archive identity/content mismatch: '+row['name'])
        size+=len(item[5]);require(size<=MAX_CACHE_BYTES,'repository archive byte limit exceeded');items[sha]=item
    actual=set()
    with os.scandir(root) as files:
        for item in files:
            actual.add(item.name);require(len(actual)<=MAX_CACHE_FILES+2,'unexpected repository entry')
    require(actual==expected,'repository contains unlisted or missing files')
    return index,items,raw,signature


def verify_signature(raw,signature,der):
    require(len(signature)==64,'invalid Ed25519 signature size')
    with tempfile.TemporaryDirectory(prefix='moraine-verify-') as work:
        work=Path(work);(work/'key.der').write_bytes(der);(work/'index').write_bytes(raw);(work/'signature').write_bytes(signature)
        openssl('pkeyutl','-verify','-pubin','-keyform','DER','-inkey',work/'key.der','-rawin','-in',work/'index','-sigfile',work/'signature')


def read_cache(root,trust_path):
    require(trust_path is not None,'signed cache requires explicit --trust FILE')
    trust,der=trust_file(trust_path);active(trust)
    index,items,raw,_=verify_snapshot(root,trust,der)
    check_floor(index,raw,trust,accepted=True)
    require(trust_file(trust_path)[0]==trust,'trust state changed during verification')
    for row in index['packages']:
        if row.get('withdrawn'):items.pop(row['archive_sha256'])
    return items


def import_snapshot(source,cache,trust_path):
    require(cache.parent.is_dir() and not cache.is_symlink(),'cache must be a non-linked directory path')
    parent=cache.parent.resolve(strict=True);cache=parent/cache.name
    trust_path=trust_path.parent.resolve(strict=True)/trust_path.name
    require(cache!=trust_path.parent and cache not in trust_path.parents,'trust state must be outside cache')
    with trust_lock(trust_path):
        trust,der=trust_file(trust_path);active(trust)
        index,items,raw,sig=verify_snapshot(source,trust,der);check_floor(index,raw,trust)
        lock=parent/('.'+cache.name+'.registry-lock')
        try:lock.mkdir()
        except FileExistsError:raise ValueError('registry cache import busy or stale lock') from None
        work=None;previous=None;committed=False
        try:
            if cache.exists():
                require(cache.is_dir() and not cache.is_symlink(),'cache must be a real directory')
                known={trust['index_sha256'],*trust['history']}
                old,_,old_raw,_=verify_snapshot(cache,trust,der,allow_expired=True,known_hashes=known)
                if raw==old_raw:
                    require(digest(raw)==trust['index_sha256'],'cache snapshot not accepted')
                    return {'repo':index['repo'],'sequence':index['sequence'],'status':'unchanged','packages':len(items)}
            work=Path(tempfile.mkdtemp(prefix='.registry-stage-',dir=parent));staged=work/'snapshot';staged.mkdir()
            (staged/INDEX).write_bytes(raw);(staged/SIGNATURE).write_bytes(sig)
            for sha,item in items.items():(staged/(sha+'.morpkg')).write_bytes(item[5])
            verify_snapshot(staged,trust,der)
            # Persist the rollback floor BEFORE publishing cache. If publish fails, retry same accepted signed index.
            next_state=advance(trust,index,raw)
            if next_state!=trust:write_state(trust_path,next_state)
            previous=work/'previous-cache'
            if cache.exists():os.rename(cache,previous)
            try:os.rename(staged,cache);committed=True
            except BaseException:
                if previous.exists():
                    try:os.rename(previous,cache)
                    except OSError:raise ValueError('registry rollback blocked; previous cache preserved at '+str(previous)) from None
                raise
            return {'repo':index['repo'],'sequence':index['sequence'],'status':'imported','packages':len(items)}
        finally:
            if work is not None and (committed or previous is None or not previous.exists()):shutil.rmtree(work)
            lock.rmdir()


def upgrade_trust(path,cache):
    require(cache.resolve(strict=True) not in path.resolve(strict=True).parents,'trust state must be outside cache')
    with trust_lock(path):
        trust,der=trust_file(path);require(trust['format']==1,'trust already has rollback state')
        index,_,raw,_=verify_snapshot(cache,trust,der,allow_expired=True)
        require(index.get('epoch',1)==1,'legacy trust only supports epoch1')
        state=advance(state_v2(trust),index,raw);write_state(path,state)
        return {'repo':state['repo'],'epoch':1,'sequence':state['sequence']}


def make_rotation(repo,epoch,old_key,new_key,output):
    require(NAME.fullmatch(repo) and 1<=epoch<2**53-1,'invalid rotation repo/epoch')
    old=public_der(old_key,private=True);new=public_der(new_key,private=True)
    require(old!=new,'rotation must use a different key')
    message=canonical({'format':1,'purpose':'moraine-registry-rotation','repo':repo,'old_epoch':epoch,'new_epoch':epoch+1,
                       'old_fingerprint':digest(old),'new_fingerprint':digest(new),'new_public_key':base64.b64encode(new).decode('ascii')})
    require(not output.exists() and not output.is_symlink(),'rotation output must be new')
    with tempfile.TemporaryDirectory(prefix='.rotation-',dir=output.parent) as td:
        stage=Path(td)/'certificate';stage.mkdir();(stage/'rotation.json').write_bytes(message)
        for key,der,name in ((old_key,old,'old.sig'),(new_key,new,'new.sig')):
            openssl('pkeyutl','-sign','-rawin','-inkey',key,'-in',stage/'rotation.json','-out',stage/name)
            verify_signature(message,(stage/name).read_bytes(),der)
        os.rename(stage,output)
    return {'repo':repo,'old_epoch':epoch,'new_epoch':epoch+1,'new_fingerprint':digest(new)}


def replace_key(trust,new,fp):
    require(fp not in trust['revoked'] and fp!=trust['fingerprint'] and len(trust['revoked'])<128,'new key already used or revoked')
    revoked=list(trust['revoked'])
    if trust['fingerprint'] not in revoked:revoked.append(trust['fingerprint'])
    require(trust['epoch']<2**53-1,'epoch limit reached')
    return {**trust,'epoch':trust['epoch']+1,'disabled':False,'revoked':revoked,'fingerprint':fp,'public_key':base64.b64encode(new).decode('ascii')}


def rotate(path,certificate,fingerprint):
    with trust_lock(path):
        trust,old=trust_file(path);active(trust)
        raw=safe_read(certificate,'rotation.json',MAX_PUBLIC);message=decode_json(raw)
        require(isinstance(message,dict) and set(message)=={'format','purpose','repo','old_epoch','new_epoch','old_fingerprint','new_fingerprint','new_public_key'} and canonical(message)==raw and
                message['format']==1 and message['purpose']=='moraine-registry-rotation' and message['repo']==trust['repo'] and
                message['old_epoch']==trust['epoch'] and message['new_epoch']==trust['epoch']+1 and message['old_fingerprint']==trust['fingerprint'] and
                message['new_fingerprint']==fingerprint and HASH.fullmatch(fingerprint),'rotation does not match pinned repo/epoch/fingerprint')
        try:new=base64.b64decode(message['new_public_key'],validate=True)
        except (ValueError,TypeError):raise ValueError('invalid new rotation key') from None
        require(len(new)==44 and new.startswith(ED_HEADER) and digest(new)==fingerprint,'rotation public key mismatch')
        verify_signature(raw,safe_read(certificate,'old.sig',64),old)
        verify_signature(raw,safe_read(certificate,'new.sig',64),new)
        state=replace_key(trust,new,fingerprint);write_state(path,state)
        return {'repo':state['repo'],'epoch':state['epoch'],'fingerprint':fingerprint,'sequence':state['sequence']}


def revoke(path,fingerprint):
    with trust_lock(path):
        trust,_=trust_file(path);active(trust);require(fingerprint==trust['fingerprint'],'revoke fingerprint does not match active key')
        require(len(trust['revoked'])<128,'revocation history limit reached')
        state={**trust,'disabled':True,'revoked':[*trust['revoked'],fingerprint]};write_state(path,state)
        return {'repo':state['repo'],'epoch':state['epoch'],'disabled':True,'fingerprint':fingerprint}


def recover(path,key,fingerprint,confirmed):
    require(confirmed,'independent recovery requires explicit --confirm-recovery')
    with trust_lock(path):
        trust,_=trust_file(path);require(trust['format']==2 and trust['disabled'],'revoke compromised key first; independent recovery required')
        new=public_der(key);require(digest(new)==fingerprint,'independent new fingerprint mismatch')
        state=replace_key(trust,new,fingerprint);write_state(path,state)
        return {'repo':state['repo'],'epoch':state['epoch'],'fingerprint':fingerprint,'sequence':state['sequence']}


def review(path,previous):
    candidate=entry(path)
    config,files,_,pins,_,_=candidate
    capabilities=set(config.get("capabilities",[]))
    prior=set()
    old_files,old_pins={},{}
    if previous:
        old,old_files,_,old_pins,_,_=entry(previous)
        require(config["name"]==old["name"],"different package name")
        def version(c):return tuple(map(int,c["package_version"].split(".")))
        require(version(config)>version(old),"package version must increase")
        prior=set(old.get("capabilities",[]))
    def changes(before,after):
        return dict(added=sorted(after.keys()-before.keys()),removed=sorted(before.keys()-after.keys()),
                    modified=sorted(k for k in before.keys() & after.keys() if before[k]!=after[k]))
    return dict(record(candidate),files=sorted(files),dependencies=pins,
                file_changes=changes(old_files,files),pin_changes=changes(old_pins,pins),
                capabilities=sorted(capabilities),added_capabilities=sorted(capabilities-prior),
                removed_capabilities=sorted(prior-capabilities))


def main(argv):
    parser=argparse.ArgumentParser(prog='moraine registry',description='Explicit signed repository snapshots and optional HTTPS fetch; no scripts or implicit trust.')
    sub=parser.add_subparsers(dest='action',required=True)
    p=sub.add_parser('review',help='inspect a community archive without installing or executing it')
    p.add_argument('archive',type=Path)
    p.add_argument('--previous',type=Path)
    p.add_argument('--deny-new-capabilities',action='store_true',help='fail review for new declared permissions')
    sub.add_parser('sync',help='refresh the pinned online installation registry')
    p=sub.add_parser('fingerprint');p.add_argument('--public-key',type=Path,required=True)
    p=sub.add_parser('trust');p.add_argument('--repo',required=True);p.add_argument('--public-key',type=Path,required=True);p.add_argument('--fingerprint',required=True);p.add_argument('--trust',type=Path,required=True)
    p=sub.add_parser('sign');p.add_argument('--repo',required=True);p.add_argument('--sequence',type=int,required=True);p.add_argument('--epoch',type=int,default=1);p.add_argument('--expires',type=int,required=True);p.add_argument('--private-key',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('archives',type=Path,nargs='+')
    p=sub.add_parser('publish');p.add_argument('--withdraw',action='append',default=[]);p.add_argument('--repo',required=True);p.add_argument('--sequence',type=int,required=True);p.add_argument('--expires',type=int,required=True);p.add_argument('--private-key',type=Path,required=True);p.add_argument('--trust',type=Path,required=True);p.add_argument('--previous',type=Path);p.add_argument('--output',type=Path,required=True);p.add_argument('archives',type=Path,nargs='*')
    p=sub.add_parser('verify');p.add_argument('--trust',type=Path,required=True);p.add_argument('--repository',type=Path,required=True)
    p=sub.add_parser('import');p.add_argument('--trust',type=Path,required=True);p.add_argument('--repository',type=Path,required=True);p.add_argument('--cache',type=Path,required=True)
    p=sub.add_parser('upgrade-trust');p.add_argument('--trust',type=Path,required=True);p.add_argument('--cache',type=Path,required=True)
    p=sub.add_parser('rotation-sign');p.add_argument('--repo',required=True);p.add_argument('--epoch',type=int,required=True);p.add_argument('--old-private-key',type=Path,required=True);p.add_argument('--new-private-key',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p=sub.add_parser('rotate');p.add_argument('--trust',type=Path,required=True);p.add_argument('--certificate',type=Path,required=True);p.add_argument('--fingerprint',required=True)
    p=sub.add_parser('revoke');p.add_argument('--trust',type=Path,required=True);p.add_argument('--fingerprint',required=True)
    p=sub.add_parser('recover');p.add_argument('--trust',type=Path,required=True);p.add_argument('--public-key',type=Path,required=True);p.add_argument('--fingerprint',required=True);p.add_argument('--confirm-recovery',action='store_true')
    p=sub.add_parser('fetch');p.add_argument('--url',required=True);p.add_argument('--trust',type=Path,required=True);p.add_argument('--cache',type=Path,required=True);p.add_argument('--ca-file',type=Path);p.add_argument('--allow-loopback',action='store_true')
    args=parser.parse_args(argv)
    try:
        if args.action=='sync':
            from moraine_online import sync
            out=sync()
        elif args.action=='review':
            out=review(args.archive,args.previous)
            if args.deny_new_capabilities:
                require(not out['added_capabilities'],'new capabilities: '+', '.join(out['added_capabilities']))
        elif args.action=='fingerprint':out={'algorithm':'Ed25519','fingerprint':digest(public_der(args.public_key))}
        elif args.action=='trust':out=create_trust(args.repo,args.public_key,args.fingerprint,args.trust)
        elif args.action=='sign':out=sign_index(args.repo,args.sequence,args.expires,args.private_key,args.archives,args.output,args.epoch)
        elif args.action=='publish':out=publish(args.repo,args.sequence,args.expires,args.private_key,args.archives,args.output,args.trust,args.previous,args.withdraw)
        elif args.action=='verify':
            trust,der=trust_file(args.trust);active(trust);index,_,raw,_=verify_snapshot(args.repository,trust,der);check_floor(index,raw,trust)
            out={'repo':index['repo'],'sequence':index['sequence'],'expires':index['expires'],'index_sha256':digest(raw),'packages':index['packages'],'fingerprint':trust['fingerprint']}
        elif args.action=='fetch':
            import http.client
            from moraine_fetch import fetch
            try:out=fetch(args.url,args.trust,args.cache,args.ca_file,args.allow_loopback)
            except http.client.HTTPException:raise ValueError('malformed HTTPS repository response') from None
        elif args.action=='upgrade-trust':out=upgrade_trust(args.trust,args.cache)
        elif args.action=='rotation-sign':out=make_rotation(args.repo,args.epoch,args.old_private_key,args.new_private_key,args.output)
        elif args.action=='rotate':out=rotate(args.trust,args.certificate,args.fingerprint)
        elif args.action=='revoke':out=revoke(args.trust,args.fingerprint)
        elif args.action=='recover':out=recover(args.trust,args.public_key,args.fingerprint,args.confirm_recovery)
        else:out=import_snapshot(args.repository,args.cache,args.trust)
        print(json.dumps(out,sort_keys=True));return 0
    except (OSError,ValueError,UnicodeError,RecursionError) as err:
        print('registry error: '+str(err),file=sys.stderr);return 1
