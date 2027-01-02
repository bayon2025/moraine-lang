"""Conservative capability audit over resolved source ASTs, not an OS sandbox."""
from pathlib import Path

CAPABILITIES = frozenset(('stdout','stderr','file.read','file.private.read','file.write','fs.directory',
                          'net.loopback','net.loopback.client','db.local','db.mysql.local','db.mysql.tls','ui.desktop','task.parallel','task.worker','ffi','unsafe','heap','args','clock.read','env.read','process.spawn'))
IO = {
    'moraine_os_env_byte': ('args','env.read'),
    'moraine_os_capture': ('args','process.spawn'),
    'moraine_os_output_byte': ('process.spawn',),
    'moraine_os_arg_byte': ('args',), 'moraine_os_arg_equal': ('args',),
    'moraine_os_open_arg': ('args','file.read'), 'moraine_os_open_private_arg': ('args','file.read','file.private.read'), 'moraine_os_read': ('file.read',),
    'moraine_os_create_arg': ('args','file.write'), 'moraine_os_write_file': ('file.write',),
    'moraine_os_close': (),
    'moraine_os_text': ('stdout','stderr'), 'moraine_os_write': ('stdout','stderr'),
    'moraine_os_write_i32': ('stdout','stderr'), 'moraine_os_flush': ('stdout','stderr'),
}

def validate(config):
    if 'capabilities' not in config:
        return None
    caps=config['capabilities']
    if not isinstance(caps,list) or any(not isinstance(c,str) or c not in CAPABILITIES for c in caps) or len(set(caps))!=len(caps):
        raise ValueError('capabilities must be a unique list of known names: '+', '.join(sorted(CAPABILITIES)))
    return sorted(caps)

def report(graph, parsed, project):
    # Only graph-loaded canonical bundled files are trusted, never a package's claimed name.
    from moraine import STD_MODULES, Token, RESULT_OWNER_KINDS, outcome_types
    trusted=set(STD_MODULES.values())
    funcs={n.text:(n,args,ret,body,mode) for n,args,ret,body,mode in parsed[0]}
    effects={}
    records={n.text for n,_ in parsed[3]}
    def owner_type(ty):
        payload=outcome_types(ty)
        return ty in records or bool(payload and (payload[0] in records or payload[0] in RESULT_OWNER_KINDS))
    scanned=set()
    trail=[]
    def record_at(cap, token):
        text=graph.sources[token.origin]
        path=token.origin
        if path in trusted:
            source='std:'+path.stem
        else:
            source=path.relative_to(project.root).as_posix()
        row=text.count('\n',0,token.pos)+1
        column=token.pos-text.rfind('\n',0,token.pos)
        record={'capability':cap,'source':source,'line':row,'column':column}
        effects.setdefault((cap,source,row,column),record)
    def mark(cap,token):
        record_at(cap,token)
        for caller in trail:record_at(cap,caller)
    def stream_caps(args):
        if args and args[0][0]=='lit':
            value=args[0][1].text
            if value=='1': return ('stdout',)
            if value=='2': return ('stderr',)
        return ('stdout','stderr')
    def call(t,args):
        name=t.text
        bundled=t.origin in trusted
        if name.startswith('$io.'):
            key=name[4:]
            caps={'print':('stdout',),'println':('stdout',),'eprintln':('stderr',),'arg_is':('args',)}.get(key)
            if caps is None: caps=stream_caps(args)
            for cap in caps:mark(cap,t)
        elif name in ('task_schedule','task_start','task_cancel','task_cancelled','channel_cancel','channel_timeout','task_submit','channel_wait','channel_open','channel_send','channel_receive','channel_close','channel_drop','parallel2','parallel_map','parallel_until','parallel_pipe'):
            mark('task.parallel',t)
        elif name=='$net.write_text':
            mark('net.loopback',t)
        elif name=='argv_at':
            mark('args',t)
        elif name in funcs:
            n,_,_,body,mode=funcs[name]
            if mode=='extern':
                if not bundled:mark('ffi',t);return
                if name in IO:
                    for cap in IO[name]:mark(cap,t)
                elif name.startswith('moraine_fs_') and t.origin==STD_MODULES['std:fs']:
                    mark('fs.directory',t)
                    if name in ('moraine_fs_mkdir_arg','moraine_fs_move_arg','moraine_fs_copy_arg'):
                        mark('args',t);mark('file.write',t)
                        if name=='moraine_fs_copy_arg':mark('file.read',t)
                    if name in ('moraine_fs_receive_file','moraine_fs_send_file'):
                        mark('args',t);mark('net.loopback',t)
                        mark('file.write' if name=='moraine_fs_receive_file' else 'file.read',t)
                    if name=='moraine_fs_root_arg':mark('args',t)
                    if name=='moraine_fs_open_file':mark('file.read',t)
                    if name.startswith('moraine_fs_atomic_'):mark('file.write',t)
                    if name in ('moraine_fs_atomic_begin','moraine_fs_atomic_update_begin'):mark('args',t)
                    if name=='moraine_fs_atomic_update_begin':mark('file.read',t)
                elif name=='moraine_ws_upgrade' and t.origin==STD_MODULES['std:ws']:
                    mark('net.loopback',t)
                elif name.startswith('moraine_net_') and t.origin==STD_MODULES['std:net']:
                    mark('net.loopback',t)
                    if name.startswith('moraine_net_worker_'):mark('task.worker',t)
                elif name.startswith('moraine_client_') and t.origin==STD_MODULES['std:httpclient']:
                    mark('net.loopback.client',t)
                elif name.startswith('moraine_desktoptext_') and t.origin==STD_MODULES['std:desktoptext']:
                    mark('ui.desktop',t)
                elif name.startswith('moraine_desktop_') and t.origin==STD_MODULES['std:desktop']:
                    mark('ui.desktop',t)
                elif name.startswith('moraine_mysql_') and t.origin==STD_MODULES['std:mysql']:
                    mark('db.mysql.local',t)
                    if name=='moraine_mysql_open_tls':mark('db.mysql.tls',t)
                elif name.startswith('moraine_db_') and t.origin==STD_MODULES['std:sqlite']:
                    mark('db.local',t)
                elif name=='moraine_clock_read' and t.origin==STD_MODULES['std:time']:
                    mark('clock.read',t)
                else:mark('ffi',t)
            else:
                trail.append(t)
                try:scan(name)
                finally:trail.pop()
    def walk(node):
        if isinstance(node,list):
            for child in node:walk(child)
        elif isinstance(node,tuple):
            if len(node)==3 and node[0]=='call' and hasattr(node[1],"origin"):
                call(node[1],node[2])
            if len(node)==2 and hasattr(node[0],"origin"):
                token=node[0]
                if token.text=='unsafe' and token.origin not in trusted:mark('unsafe',token)
                if token.text=='using':mark('heap',token)
            for child in node:walk(child)
    def scan(name):
        if name in scanned:return
        scanned.add(name)
        n,args,ret,body,mode=funcs[name]
        if mode=='extern':
            if n.origin not in trusted:mark('ffi',n)
        else:
            if owner_type(ret) or any(owner_type(ty) for _,ty in args):mark('heap',n)
            walk(body)
    # All functions in imported user modules, even unused ones, are audited.
    # Scan raw module groups too: deduplication of same-named externs cannot hide user declarations.
    for path,(group,_,_) in graph.modules.items():
        if path not in trusted:
            for n,_,_,_,mode in group:
                if mode=='extern':mark('ffi',n)
                else:scan(n.text)
    required=sorted({key[0] for key in effects})
    declared=validate(project.project.config)
    return {'version':1,'strict':declared is not None,'declared':declared,'required':required,
            'missing':sorted(set(required)-set(declared)) if declared is not None else [],
            'evidence':[effects[key] for key in sorted(effects)]}

def enforce(graph, parsed, project):
    if project is None:return
    if 'capabilities' not in project.project.config:
        from moraine import STD_MODULES
        private=report(graph,parsed,project)
        if 'task.worker' in private['required']:
            raise ValueError('service workers require explicit capabilities including task.worker')
        if 'file.private.read' in private['required']:
            raise ValueError('private file access requires explicit capabilities including file.private.read')
        if STD_MODULES['std:httpclient'] in graph.modules:
            raise ValueError('std:httpclient project requires explicit capabilities including net.loopback.client')
        if STD_MODULES['std:desktop'] in graph.modules:
            raise ValueError('std:desktop project requires explicit capabilities including ui.desktop')
        if STD_MODULES['std:mysql'] in graph.modules:
            raise ValueError('std:mysql project requires explicit capabilities including db.mysql.local')
        if STD_MODULES['std:sqlite'] in graph.modules:
            raise ValueError('std:sqlite project requires explicit capabilities including db.local')
        return
    result=report(graph,parsed,project)
    if 'task.worker' in result['required']:
        # MySQL TLS may run only in the same bounded child-worker model as socket MySQL.
        # connect_one marks DB initialization before mysql_init; host.c refuses any
        # later worker fork in that process. Other network clients/threads remain forbidden.
        forbidden=set(result['required'])&{'task.parallel','ffi','unsafe','ui.desktop','net.loopback.client','db.local'}
        if forbidden:
            raise ValueError('service worker project cannot combine with: '+', '.join(sorted(forbidden)))
    if result['missing']:
        missing=set(result['missing'])
        evidence=next(e for e in result['evidence'] if e['capability'] in missing)
        raise ValueError(f"{evidence['source']}:{evidence['line']}:{evidence['column']}: missing capabilities: "+', '.join(result['missing'])+'; review project capabilities and explicitly declare only approved effects')
