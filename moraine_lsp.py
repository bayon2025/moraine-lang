"""Dependency-free, synchronous Moraine language server over JSON-RPC stdio."""
import json
import platform
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

from moraine import BUILTINS, HOST_TEXT, Compiler, Error, LEX, Modules, STD_MODULES, Token

MAX_FRAME = 4 * 1024 * 1024
MAX_DOC = 1024 * 1024
MAX_DOCS = 64
WORD = r'[A-Za-z_][A-Za-z0-9_]*'
from moraine_version import VERSION

IO_DOCS = {
    name: (f'{name}(literal) -> i32' if index is not None else
           (f'{name}(index: i32, literal) -> bool' if boolean else
            f'{name}(stream: i32, literal) -> i32'))
    for name, (_, index, _, boolean) in HOST_TEXT.items()
}
TYPES = ('bool', 'i8', 'i16', 'i32', 'i64', 'u8', 'u16', 'u32', 'u64', 'ptr', 'unit', 'outcome')
DOCS = {
    'using':'Allocate explicitly or receive a moved owner. Owners stay in their declaring block.',
    'move':'Transfer the owner without copying the buffer. The original name is consumed.',
    'free':'Consume a live owner in its declaring block. Later reads or frees are invalid.',
    'borrow':'Borrow a buffer for a synchronous call, without copying its bytes.',
    'mut':'Request an exclusive writable borrow, unavailable while another loan overlaps.',
    'outcome':'A tagged result: ok(i32) or err(i32). Handle both branches in match.',
    'defer':'Capture arguments now; run the cleanup on ordinary block exit in reverse order.',
    'len':'Return the length of an array, slice, owned buffer or borrowed view as u32.',
    'alloc_u8':'Explicitly allocate and zero a byte buffer. Check buffer_ok before reading.',
    'widen_u64':'Convert u32 to u64 without changing its value.',
    'narrow_u32':'Convert u64 to u32, trapping if the value exceeds u32 max.',
    'narrow_u8':'Convert u32 to u8, trapping if the value exceeds 255.',
    'buffer_ok':'Check whether a byte-buffer allocation succeeded.',
    'ok':'Construct the successful i32 branch of outcome.',
    'err':'Construct the error i32 branch of outcome.',
}

def utf16(text):
    return len(text.encode('utf-16-le')) // 2

def position(text,index):
    index=max(0,min(index,len(text)))
    start=text.rfind('\n',0,index)+1
    return {'line':text.count('\n',0,index),'character':utf16(text[start:index].removesuffix('\r'))}

def offset(text,pos):
    row,col=pos['line'],pos['character']
    if type(row) is not int or type(col) is not int or row<0 or col<0:raise ValueError('invalid document position')
    start=0
    for _ in range(min(row,len(text)+1)):
        start=text.find('\n',start)+1
        if not start:raise ValueError('document line out of range')
    end=text.find('\n',start)
    if end<0:end=len(text)
    if end>start and text[end-1]=='\r':end-=1
    i=start
    while i<end and col:
        col-=2 if ord(text[i])>65535 else 1
        if col<0:raise ValueError('UTF-16 position splits a surrogate pair')
        i+=1
    if col:raise ValueError('document column out of range')
    return i

def span(text,start,end):
    return {'start':position(text,start),'end':position(text,end)}

def uri_path(uri):
    if not isinstance(uri,str):raise ValueError('expected a file URI')
    url=urlsplit(uri)
    if url.scheme!='file' or url.netloc not in ('','localhost') or url.query or url.fragment:
        raise ValueError('only local file URIs are supported')
    p=Path(unquote(url.path,errors='strict'))
    if not p.is_absolute() or '..' in p.parts or '\x00' in str(p):raise ValueError('invalid local file path')
    return p

def lex_index(text,path):
    tokens=[];trivia=[];i=0
    while i<len(text):
        m=LEX.match(text,i)
        if not m:i+=1;continue
        raw=m[0];i=m.end()
        if raw.startswith('//') or raw.startswith('"'):trivia.append((m.start(),i,raw[0]=='"'))
        if not raw.isspace() and not raw.startswith('//'):tokens.append(Token(raw,m.start(),path))
    return tokens,trivia

@dataclass
class Symbol:
    token:Token
    detail:str
    kind:int=3
    public:bool=False

class Index:
    def __init__(self,path,text):
        self.path=path;self.text=text;self.tokens,self.trivia=lex_index(text,path)
        self.members={};self.imports={};self.bodies=[]
        t=self.tokens;i=0
        while i<len(t):
            cur=t[i].text
            if cur=='import' and i+2<len(t) and t[i+2].text.startswith('"'):
                self.imports[t[i+1].text]=(t[i+1],t[i+2])
                i+=3;continue
            first=i;pub=cur=='pub'
            if cur in ('pub','export'):i+=1
            elif cur=='extern':i+=2
            if i+1>=len(t):break
            if t[i].text=='fn':
                name=t[i+1];j=i+2
                while j<len(t) and t[j].text not in ('{',';','fn','import','struct'):j+=1
                end=t[j].pos if j<len(t) else len(text)
                if re.fullmatch(WORD,name.text):
                    self.members[name.text]=Symbol(name,' '.join(text[t[first].pos:end].split()),3,pub)
                if j<len(t) and t[j].text=='{':
                    depth=1;k=j+1
                    while k<len(t) and depth:
                        depth+=(t[k].text=='{')-(t[k].text=='}');k+=1
                    end=t[k-1].pos if not depth else len(text)
                    params=[]
                    for p in range(i+3,j-1):
                        if t[p].text==')':break
                        if t[p+1].text==':' and re.fullmatch(WORD,t[p].text):
                            params.append(Symbol(t[p],'parameter',6))
                    self.bodies.append((j,k,end,params))
                    i=k;continue
                i=max(j,i+2);continue
            if t[i].text=='struct' and re.fullmatch(WORD,t[i+1].text):
                name=t[i+1];self.members[name.text]=Symbol(name,'struct '+name.text,22,False)
                while i<len(t) and t[i].text!='}':i+=1
            i=max(first+1,i+1)

    def scopes(self,caret):
        for start,limit,end,params in self.bodies:
            if not self.tokens[start].pos<caret<=end:continue
            visible=[{p.token.text:p for p in params}]
            tokens=self.tokens
            for i in range(start+1,limit):
                t=tokens[i]
                if t.pos>=caret:break
                if t.text=='{':
                    visible.append({})
                    if i>=4 and tokens[i-4].text in ('ok','err') and tokens[i-3].text=='(' and tokens[i-1].text==')':
                        n=tokens[i-2];visible[-1][n.text]=Symbol(n,'outcome payload: i32',6)
                elif t.text=='}' and len(visible)>1:visible.pop()
                elif t.text in ('let','var','using') and i+1<limit:
                    n=tokens[i+1]
                    if n.pos+len(n.text)<=caret and re.fullmatch(WORD,n.text):
                        detail=t.text+' '+n.text
                        if t.text=='using':detail+=': owned buffer'
                        elif i+3<limit and tokens[i+2].text==':':detail+=': '+tokens[i+3].text
                        visible[-1][n.text]=Symbol(n,detail,6)
            merged={}
            for frame in visible:merged.update(frame)
            return merged
        return None

    def in_trivia(self,caret):
        return any(a<=caret<b or (not quoted and caret==b) for a,b,quoted in self.trivia)

    def word(self,caret):
        for i,t in enumerate(self.tokens):
            if t.pos<=caret<=t.pos+len(t.text) and re.fullmatch(WORD,t.text):
                alias=self.tokens[i-2].text if i>=2 and self.tokens[i-1].text=='.' else None
                return t,alias
        return None,None

class RpcError(Exception):
    def __init__(self,code,message):
        self.code=code;self.message=message

class Server:
    def __init__(self,out):
        self.out=out;self.documents={};self.uris={};self.roots=[];self.published=set()
        self.cancelled=set();self.initialized=False;self.closing=False
        arch=platform.machine().lower()
        arch={'amd64':'x86_64','arm64':'aarch64'}.get(arch,arch)
        os_target='apple-darwin' if sys.platform=='darwin' else 'unknown-linux-gnu'
        self.target=arch+'-'+os_target

    def send(self,message):
        body=json.dumps({'jsonrpc':'2.0',**message},ensure_ascii=True,separators=(',',':')).encode('utf-8')
        self.out.write(f'Content-Length: {len(body)}\r\n\r\n'.encode('ascii')+body);self.out.flush()

    def workspace_path(self,uri,allow_root=False):
        p=uri_path(uri)
        if p.suffix!='.mor':raise ValueError('document must be a .mor file')
        if not self.roots:
            if not allow_root:raise ValueError('open a document or initialize a workspace first')
            if not p.parent.is_dir():raise ValueError('document directory does not exist')
            self.roots=[(p.parent,p.parent.resolve())]
        # A chosen root URI may itself be an OS alias; links inside it are still rejected.
        candidates=[(prefix,root) for alias,root in self.roots for prefix in (alias,root) if prefix in p.parents]
        if not candidates:raise ValueError('document is outside the workspace')
        prefix,root=max(candidates,key=lambda pair:len(pair[0].parts))
        current=root/p.relative_to(prefix)
        walk=root
        for part in current.relative_to(root).parts:
            walk=walk/part
            if walk.is_symlink():raise ValueError('document path contains a symbolic link')
        return current

    def project_root(self,path):
        return max((r for _,r in self.roots if r in path.parents),key=lambda r:len(r.parts))

    def initialize(self,params):
        if self.initialized:raise RpcError(-32600,'already initialized')
        uris=[f['uri'] for f in params.get('workspaceFolders') or []]
        if not uris and params.get('rootUri'):uris=[params['rootUri']]
        for value in uris:
            alias=uri_path(value);root=alias.resolve()
            if root.is_dir():self.roots.append((alias,root))
        if uris and not self.roots:raise ValueError('workspace root is not a local directory')
        self.initialized=True
        return {'serverInfo':{'name':'Moraine','version':VERSION},'capabilities':{
            'positionEncoding':'utf-16','textDocumentSync':{'openClose':True,'change':2},
            'completionProvider':{'triggerCharacters':['.',':']},'definitionProvider':True,'hoverProvider':True}}

    def overlays(self):
        return {p:d['text'] for p,d in self.documents.items()}

    def validate_text(self,value):
        if not isinstance(value,str) or len(value.encode('utf-8'))>MAX_DOC:raise ValueError('document exceeds 1 MiB')

    def diagnostics(self):
        overlays=self.overlays();errors={};seen=set()
        for path in sorted(overlays):
            graph=Modules(path,overlays=overlays,project_root=self.project_root(path))
            try:
                self.workspace_path(path.as_uri())
                Compiler(graph.parse(path),self.target).compile()
            except (Error, OSError, UnicodeError, RecursionError, ValueError) as caught:
                if isinstance(caught,Error):
                    origin=caught.token.origin or path
                    text=graph.sources.get(origin,overlays.get(origin,''))
                    pos=caught.token.pos
                    # Use the source token since resolved names can include internal namespaces.
                    token=LEX.match(text,pos)
                    end=token.end() if token and not token[0].isspace() else min(pos+1,len(text))
                    message=caught.message
                else:
                    origin=path;text=overlays[path];pos=end=0
                    message='Project cannot be checked: '+str(caught)
                key=(origin,pos,message)
                if key not in seen:
                    errors.setdefault(origin,[]).append({'range':span(text,pos,end),'severity':1,'source':'moraine','message':message})
                    seen.add(key)
        targets=set(overlays)|set(errors)
        for path in sorted(targets|self.published):
            data={'uri':self.uris.get(path,path.as_uri()),'diagnostics':errors.get(path,[])}
            if path in self.documents:data['version']=self.documents[path]['version']
            self.send({'method':'textDocument/publishDiagnostics','params':data})
        for path in self.published-targets:self.uris.pop(path,None)
        self.published=targets

    def document_event(self,method,params):
        doc=params['textDocument'];path=self.workspace_path(doc['uri'],allow_root=(method=='textDocument/didOpen'))
        if method=='textDocument/didClose':
            self.documents.pop(path,None)
        else:
            version=doc.get('version')
            if type(version) is not int:raise ValueError('expected a document version')
            previous=self.documents.get(path)
            if previous and version<=previous['version']:return
            if method=='textDocument/didOpen':
                if not previous and len(self.documents)>=MAX_DOCS:raise ValueError('too many open documents')
                text=doc['text'];self.validate_text(text)
            else:
                if not previous:return
                text=previous['text']
                for change in params['contentChanges']:
                    update=change['text'];self.validate_text(update)
                    if 'range' in change:
                        a=offset(text,change['range']['start']);b=offset(text,change['range']['end'])
                        if b<a:raise ValueError('reversed edit range')
                        text=text[:a]+update+text[b:]
                    else:text=update
                    self.validate_text(text)
            self.documents[path]={'text':text,'version':version}
            self.uris[path]=doc['uri']
        self.diagnostics()

    def index(self,path):
        graph=Modules(path,overlays=self.overlays(),project_root=self.project_root(path))
        try:
            if path in graph.overlays:text=graph.overlays[path]
            else:
                data=graph.read(path)
                if len(data)>MAX_DOC:return None
                text=data.decode('utf-8')
            return Index(path,text)
        except (OSError,UnicodeError):return None

    def imported(self,index,alias):
        record=index.imports.get(alias)
        if not record:return None
        graph=Modules(index.path,overlays=self.overlays(),project_root=self.project_root(index.path))
        try:
            target=graph.import_path(index.path,record[1])
            # Built-ins are read-only and resolved from the compiler bundle, not arbitrary URIs.
            if target in STD_MODULES.values():
                reader=Modules(index.path)
                return Index(target,reader.read(target).decode('utf-8'))
            return self.index(target)
        except (Error,ValueError,OSError,UnicodeError):return None

    def language(self,method,params):
        path=self.workspace_path(params['textDocument']['uri']);index=self.index(path)
        if not index:return [] if method.endswith('/completion') else None
        caret=offset(index.text,params['position'])
        if index.in_trivia(caret):return [] if method.endswith('/completion') else None
        local=index.scopes(caret)
        if method.endswith('/completion'):
            before=index.text[index.text.rfind('\n',0,caret)+1:caret]
            qualified=re.search(r'('+WORD+r')\.([A-Za-z_0-9]*)$',before)
            fragment=re.search(r'[A-Za-z_][A-Za-z0-9_]*$',before)
            items={}
            def add(label,kind,detail):items.setdefault(label,{'label':label,'kind':kind,'detail':detail})
            if qualified:
                alias,prefix=qualified.groups();module=self.imported(index,alias)
                if module:
                    for label,symbol in module.members.items():
                        if symbol.public:add(label,symbol.kind,symbol.detail)
                    if module.path==STD_MODULES['std:io']:
                        for label,detail in IO_DOCS.items():add(label,3,detail)
                    if module.path==STD_MODULES['std:net']:
                        add('write_text',3,'write_text(socket: i32, literal, deadline: u64) -> i32')
            else:
                prefix=fragment[0] if fragment else ''
                tail=before[:fragment.start()] if fragment else before
                typing=bool(re.search(r'(:|->)\s*$',tail))
                if typing:
                    for label in TYPES:add(label,25,'Moraine type')
                    for label,symbol in index.members.items():
                        if symbol.kind==22:add(label,22,symbol.detail)
                else:
                    for source in (local or {},index.members):
                        for label,symbol in source.items():add(label,symbol.kind,symbol.detail)
                    for alias in index.imports:add(alias,9,'module alias')
                    if local is not None:
                        for name in sorted(BUILTINS|set(DOCS)):add(name,3 if name in BUILTINS else 14,DOCS.get(name,'Moraine built-in'))
                        for name in ('let','var','return','if','while','match','unsafe'):add(name,14,'Moraine keyword')
                    else:
                        for name in ('import','fn','pub','export','extern','struct'):add(name,14,'Moraine declaration')
            return [items[k] for k in sorted(items) if k.startswith(prefix)][:100]
        token,alias=index.word(caret)
        if not token:return None
        doc=index;symbol=None;intrinsic=None
        if alias:
            imported=self.imported(index,alias)
            if imported:
                member=imported.members.get(token.text)
                if member and member.public:symbol=member;doc=imported
                if imported.path==STD_MODULES['std:io']:intrinsic=IO_DOCS.get(token.text)
                if imported.path==STD_MODULES['std:net'] and token.text=='write_text':
                    intrinsic='write_text(socket: i32, literal, deadline: u64) -> i32'
        else:
            symbol=(local or {}).get(token.text) or index.members.get(token.text)
            if not symbol and token.text in index.imports:
                entry,_=index.imports[token.text];symbol=Symbol(entry,'module alias '+token.text,9)
        if method.endswith('/definition'):
            if not symbol:return None
            t=symbol.token
            return {'uri':self.uris.get(doc.path,doc.path.as_uri()),'range':span(doc.text,t.pos,t.pos+len(t.text))}
        detail=symbol.detail if symbol else (DOCS.get(token.text) if not alias else intrinsic)
        if not detail:return None
        return {'contents':{'kind':'plaintext','value':detail},'range':span(index.text,token.pos,token.pos+len(token.text))}

    def dispatch(self,msg):
        if not isinstance(msg,dict) or msg.get('jsonrpc')!='2.0' or not isinstance(msg.get('method'),str):
            self.send({'id':None,'error':{'code':-32600,'message':'Invalid request'}});return None
        method=msg['method'];params=msg.get('params',{});has_id='id' in msg;key=msg.get('id')
        if has_id and key is not None and type(key) not in (str,int):
            self.send({'id':None,'error':{'code':-32600,'message':'Invalid request id'}});return None
        try:
            if method=='exit':return 0 if self.closing else 1
            if not isinstance(params,dict):raise ValueError('expected parameters object')
            if method=='$/cancelRequest':
                cancelled=params.get('id')
                if type(cancelled) in (str,int) and len(self.cancelled)<256:self.cancelled.add(cancelled)
                return None
            if has_id and key in self.cancelled:
                self.cancelled.discard(key);raise RpcError(-32800,'Request cancelled')
            if method=='initialize':result=self.initialize(params)
            elif not self.initialized:raise RpcError(-32002,'Server not initialized')
            elif method=='shutdown':self.closing=True;result=None
            elif self.closing:raise RpcError(-32600,'Server has shut down')
            elif method in ('initialized','$/setTrace','textDocument/didSave'):result=None
            elif method in ('textDocument/didOpen','textDocument/didChange','textDocument/didClose'):
                self.document_event(method,params);result=None
            elif method in ('textDocument/completion','textDocument/definition','textDocument/hover'):
                result=self.language(method,params)
            else:raise RpcError(-32601,'Method not found')
            if has_id:self.send({'id':key,'result':result})
        except (KeyError,TypeError,ValueError,OSError,UnicodeError) as err:
            if has_id:self.send({'id':key,'error':{'code':-32602,'message':str(err)}})
        except RpcError as err:
            if has_id:self.send({'id':key,'error':{'code':err.code,'message':err.message}})
        except Exception:
            if has_id:self.send({'id':key,'error':{'code':-32603,'message':'Internal error'}})
        return None

def serve(inp=None,out=None):
    inp=sys.stdin.buffer if inp is None else inp
    server=Server(sys.stdout.buffer if out is None else out)
    while True:
        length=None;total=0
        while True:
            line=inp.readline(8193);total+=len(line)
            if not line:return 0 if server.closing else 1
            if total>8192:return 1
            if line in (b'\r\n',b'\n'):break
            key,sep,value=line.partition(b':')
            if not sep:return 1
            if key.lower()==b'content-length':
                value=value.strip()
                if length is not None or not value.isdigit() or len(value)>7:return 1
                length=int(value)
        if length is None or not 0<length<=MAX_FRAME:return 1
        raw=inp.read(length)
        if len(raw)!=length:return 1
        try:message=json.loads(raw.decode('utf-8'))
        except (ValueError,UnicodeError,RecursionError):
            server.send({'id':None,'error':{'code':-32700,'message':'Parse error'}});continue
        result=server.dispatch(message)
        if result is not None:return result
