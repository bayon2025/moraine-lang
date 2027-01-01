"""Dependency-free, synchronous Moraine language server over JSON-RPC stdio."""
import json
import platform
import moraine_frontends as frontends
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

from moraine import BUILTINS, HOST_TEXT, Compiler, Error, LEX, Modules, STD_MODULES, Token, GENERIC_DOMAINS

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
TYPES = ('bool', 'i8', 'i16', 'i32', 'i64', 'u8', 'u16', 'u32', 'u64', 'f32', 'f64', 'ptr', 'unit', 'outcome')
DOCS = {
    'break':'Exit the innermost while loop, running cleanup for the scopes exited.',
    'continue':'Reevaluate the innermost while condition after cleaning up the current iteration.',
    'f32':'IEEE-754 binary32 floating point; explicit decimal suffix, no implicit conversion.',
    'f64':'IEEE-754 binary64 floating point; default decimal literal type.',
    'to_f32':'Explicit integer or float conversion to binary32, rounded; narrowing may overflow to infinity.',
    'to_f64':'Explicit integer or float conversion to binary64, rounded.',
    'to_i32':'Checked float to i32; traps on nonfinite or outside [-2^31,2^31), truncates toward zero.',
    'to_u32':'Checked float to u32; traps on nonfinite or outside [0,2^32), truncates toward zero.',
    'try':'Explicit typed outcome propagation, only as a let/var/using initializer. Same error type; on failure returns after lexical cleanup. Owned outcomes require using try move or a returning call.',
    'using':'Allocate explicitly, receive a moved owner, or group owners in an owned struct. Cross-if consumption requires all continuing paths to agree; loops, match and unsafe remain ownership barriers.',
    'owned':'Declare a bounded acyclic owning record of concrete resource leaves, named owned records and integer/bool values. Move resource fields; initialize and assign scalar fields by value.',
    'move':'Transfer the owner without copying the buffer. The original name is consumed.',
    'free':'Consume a live owner; across if branches only when continuing paths agree. Later reads or frees are invalid.',
    'borrow':'Borrow a buffer or a named shared owned-record view for a synchronous call, without copying heap bytes or transferring ownership. Named records are read-only.',
    'mut':'Request an exclusive writable borrow, unavailable while another loan overlaps.',
    'float':'Explicit generic domain T: float, instantiated for f32 and f64.',
    'number':'Explicit generic domain T: number, instantiated for all fixed-width integers and f32/f64.',
    'integer':'Explicit generic domain T: integer (default), instantiated for eight fixed-width integers.',
    'outcome':'A tagged result: legacy i32 or explicit outcome<Success, Error> scalar payloads; owned string_utf8, vec_u8/vec_i32/vec_u32 or named owned struct success with u8 or a non-owning enum error (unit or one integer/bool payload per variant) is affine: using, explicit move and exhaustive match move. Handle both branches in match.',
    'defer':'Capture arguments now; run the cleanup on ordinary block exit in reverse order.',
    'len':'Return the length of an array, slice, owned buffer or borrowed view as u32.',
    'parallel_pipe':'Two pure u32 stages with a bounded FIFO, shared input, exclusive output and capacity 1..4096.',
    'parallel_until':'Bounded parallel_map with a fifth u32 cancellation value. Error 4 leaves the output unchanged.',
    'parallel_map':'Run a bounded native task group on up to 8 threads: pure u32 worker, shared input and exclusive equal-length output (max 4096). Join all before publishing ordered results; failure leaves output unchanged.',
    'parallel2':'Run two independent u32 workers on native threads and join; returns outcome<u64,u8>.',
    'task_first':'Return the first u32 result from a successful parallel2 pair.',
    'task_second':'Return the second u32 result from a successful parallel2 pair.',
    'vec':'Create a fixed-width integer vector with vec::<T>(); integer widths share a checked 1 MiB byte limit. vec::<string_utf8>() owns text elements with explicit transfers.',
    'textvec_push_move':'Move the UTF-8 allocation into a text vector, resetting the source owner to empty only on success. Failure preserves both.',
    'textvec_pop_move':'Move the last text allocation into a fresh/unallocated empty text owner. Failure preserves both.',
    'vec_contains':'Check a vector for an integer or exact UTF-8 text.',
    'vec_remove_at':'Remove a zero-based element, preserving order. Return false outside bounds.',
    'map_contains':'Check whether a map contains the key.',
    'textvec_copy_at':'Copy an indexed string into a fresh empty text owner. Return false on failure.',
    'textvec_replace_move':'Replace an indexed string and empty the source on success.',
    'textvec_at_len':'Return the byte length at an index without exposing a borrowed element or pointer.',
    'textvec_payload_capacity':'Total retained text allocation capacity in bytes, bounded to 1 MiB.',
    'vec_take':'Pop a typed outcome<T,u8> for every integer vector; empty is err(1u8). Legacy byte vec_pop remains unchanged.',
    'vec_u8':'Create an empty owned growable byte vector using using; no allocation until reserve or push.',
    'map_u32_u32':'Create an empty owning u32 to u32 map; no allocation until first insert.',
    'map_utf8_u32':'Create an empty owning UTF-8 key to u32 map; keys are copied, exact byte equality, max 4096 bytes each.',
    'map_next':'Next u32 map cursor. Zero starts or ends iteration. Restart after mutation.',
    'map_key':'Copy the u32 key at a live cursor or return error 1.',
    'set_insert':'Ensure a u32 key is present, preserving any existing value.',
    'map_put':'Insert or replace a key and u32 value; false preserves map on illegal key, capacity or allocation failure. Text keys accept literal or borrow + byte count.',
    'map_get':'Look up key; outcome<u32,u8> error 1 missing, error 2 invalid text key.',
    'map_remove':'Remove key; outcome<u32,u8> old value, error 1 missing, error 2 invalid text key.',
    'map_clear':'Clear all entries while retaining allocated capacity.',
    'string_utf8':'Create an empty owned UTF-8 string; only validated append or clear can mutate it.',
    'str_append':'Append literal or explicit prefix of a borrowed byte view; false on invalid UTF-8, bounds or capacity/allocation failure.',
    'str_append_slice':'Append a Unicode scalar range of a fully valid borrowed UTF-8 view; false on failure, destination unchanged.',
    'str_scalars':'Count Unicode scalars in an owned UTF-8 string (not grapheme clusters).',
    'str_clear':'Clear owned UTF-8 text, retaining capacity.',
    'vec_i32':'Create an empty owned growable signed i32 vector using using.',
    'vec_u32':'Create an empty owned growable unsigned u32 vector using using.',
    'vec_push':'Append one element of the vector type; false if allocation fails or total byte limit is reached.',
    'vec_reserve':'Reserve capacity; failure preserves existing contents.',
    'vec_pop':'Remove last element: legacy outcome for u8, typed outcome<i32,u8> or outcome<u32,u8> for 32-bit vectors; error 1 if empty.',
    'vec_clear':'Clear logical length, retaining capacity.',
    'vec_capacity':'Return capacity in elements (u8 elements are bytes).',
    'alloc_u8':'Explicitly allocate and zero a byte buffer. Check buffer_ok before reading.',
    'widen_u64':'Convert u32 to u64 without changing its value.',
    'narrow_u32':'Convert u64 to u32, trapping if the value exceeds u32 max.',
    'narrow_u8':'Convert u32 to u8, trapping if the value exceeds 255.',
    'buffer_ok':'Check whether a byte-buffer allocation succeeded.',
    'ok':'Construct success with ok(i32) or explicit ok::<Success, Error>(value).',
    'err':'Construct failure with err(i32) or explicit err::<Success, Error>(value).',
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
    owner_type:str=None
    result_owner:tuple=None

def result_owner_at(tokens,index):
    """Tolerant recognition of explicit outcome<Good, Error> annotations."""
    if index+5>=len(tokens) or tokens[index].text!='outcome' or tokens[index+1].text!='<':return None
    def type_at(j):
        if j>=len(tokens):return '',j
        name=tokens[j].text;j+=1
        if name=='vec' and j+2<len(tokens) and tokens[j].text=='<' and tokens[j+2].text=='>':
            name='vec_'+tokens[j+1].text;j+=3
        if j+1<len(tokens) and tokens[j].text=='.':
            name+='.'+tokens[j+1].text;j+=2
        return name,j
    good,j=type_at(index+2)
    if j>=len(tokens) or tokens[j].text!=',':return None
    bad,j=type_at(j+1)
    if j>=len(tokens) or tokens[j].text!='>':return None
    return good,bad

class Index:
    def __init__(self,path,text):
        self.path=path;self.text=text;self.tokens,self.trivia=lex_index(text,path)
        self.members={};self.imports={};self.bodies=[];self.enums={};self.records={}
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
                while j<len(t) and t[j].text not in ('{',';','fn','import','struct','enum'):j+=1
                end=t[j].pos if j<len(t) else len(text)
                if re.fullmatch(WORD,name.text):
                    self.members[name.text]=Symbol(name,' '.join(text[t[first].pos:end].split()),3,pub)
                if j<len(t) and t[j].text=='{':
                    depth=1;k=j+1
                    while k<len(t) and depth:
                        depth+=(t[k].text=='{')-(t[k].text=='}');k+=1
                    end=t[k-1].pos if not depth else len(text)
                    params=[]
                    start_params=next((k for k in range(i+2,j) if t[k].text=='('),j)
                    for p in range(start_params+1,j-1):
                        if t[p].text==')':break
                        if t[p+1].text==':' and re.fullmatch(WORD,t[p].text):
                            offset=p+2
                            shared=offset+1<j and t[offset].text=='borrow' and re.fullmatch(WORD,t[offset+1].text) and t[offset+1].text!='mut'
                            if shared:offset+=1
                            type_name=t[offset].text if offset<j else ''
                            if offset+2<j and t[offset+1].text=='.':type_name+='.'+t[offset+2].text
                            result=result_owner_at(t,p+2)
                            params.append(Symbol(t[p],'parameter: '+('outcome<'+','.join(result)+'>' if result else ('borrow ' if shared else '')+type_name),6,owner_type=None if result else type_name,result_owner=result))
                    self.bodies.append((j,k,end,params))
                    i=k;continue
                i=max(j,i+2);continue
            if t[i].text=='enum' and re.fullmatch(WORD,t[i+1].text):
                name=t[i+1];self.members[name.text]=Symbol(name,('pub ' if pub else '')+'enum '+name.text,13,pub)
                j=i+2;variants={}
                if j<len(t) and t[j].text=='{':
                    j+=1
                    while j<len(t) and t[j].text!='}':
                        if re.fullmatch(WORD,t[j].text):
                            v=t[j];detail='enum '+name.text+'::'+v.text
                            if j+1<len(t) and t[j+1].text=='(':
                                k=j+2
                                while k<len(t) and t[k].text not in (')','}'):k+=1
                                detail+='('+''.join(token.text for token in t[j+2:k])+')'
                                j=k if k<len(t) and t[k].text==')' else max(j,k-1)
                            variants.setdefault(v.text,Symbol(v,detail,20,pub))
                        j+=1
                self.enums[name.text]=variants
                i=max(i+2,j+1);continue
            if t[i].text=='owned' and i+2<len(t) and t[i+1].text=='struct':
                name=t[i+2];self.members[name.text]=Symbol(name,('pub ' if pub else '')+'owned struct '+name.text,7,pub)
                j=i+3;fields={}
                if j<len(t) and t[j].text=='{':
                    j+=1
                    while j+2<len(t) and t[j].text!='}':
                        if re.fullmatch(WORD,t[j].text) and t[j+1].text==':':
                            field=t[j];k=j+3
                            if k+1<len(t) and t[k].text=='.':k+=2
                            fields[field.text]=Symbol(field,'owned field '+field.text+': '+''.join(x.text for x in t[j+2:k]),5);j=k
                        else:j+=1
                self.records[name.text]=fields;i=max(i+3,j+1);continue
            if t[i].text=='struct' and re.fullmatch(WORD,t[i+1].text):
                name=t[i+1];self.members[name.text]=Symbol(name,'struct '+name.text,22,False)
                j=i+2;fields={}
                if j<len(t) and t[j].text=='{':
                    j+=1
                    while j+2<len(t) and t[j].text!='}':
                        if re.fullmatch(WORD,t[j].text) and t[j+1].text==':':
                            field=t[j];k=j+2;angle=0
                            while k<len(t):
                                word=t[k].text
                                if angle==0 and word in (',','}'):break
                                if word=='<':angle+=1
                                if word=='>':angle-=1
                                k+=1
                            fields[field.text]=Symbol(field,'value field '+field.text+': '+''.join(x.text for x in t[j+2:k]),5)
                            j=k
                        else:j+=1
                self.records[name.text]=fields;i=max(i+2,j+1);continue
            i=max(first+1,i+1)

    def scopes(self,caret,resolve_owner=None):
        for start,limit,end,params in self.bodies:
            if not self.tokens[start].pos<caret<=end:continue
            visible=[{p.token.text:p for p in params}]
            matches=[None]
            tokens=self.tokens
            for i in range(start+1,limit):
                t=tokens[i]
                if t.pos>=caret:break
                if t.text=='{':
                    matched=None
                    if (i>=3 and tokens[i-3].text=='match' and tokens[i-2].text=='move') or (i>=2 and tokens[i-2].text=='match'):
                        source=tokens[i-1].text
                        for frame in reversed(visible):
                            if source in frame:matched=frame[source].result_owner;break
                    visible.append({});matches.append(matched)
                    if i>=4 and tokens[i-4].text in ('ok','err') and tokens[i-3].text=='(' and tokens[i-1].text==')':
                        n=tokens[i-2];parts=matches[-2] if len(matches)>1 else None
                        success=tokens[i-4].text=='ok';payload=parts[0 if success else 1] if parts else None
                        visible[-1][n.text]=Symbol(n,'outcome payload: '+payload if payload else 'outcome payload (branch-specific type)',6,owner_type=payload if success else None)
                    elif i>=6 and tokens[i-6].text==tokens[i-5].text==':' and tokens[i-3].text=='(' and tokens[i-1].text==')' and re.fullmatch(WORD,tokens[i-2].text):
                        n=tokens[i-2];visible[-1][n.text]=Symbol(n,'enum payload (branch-specific type)',6)
                elif t.text=='}' and len(visible)>1:visible.pop();matches.pop()
                elif t.text in ('let','var','using') and i+1<limit:
                    n=tokens[i+1]
                    if n.pos+len(n.text)<=caret and re.fullmatch(WORD,n.text):
                        detail=t.text+' '+n.text
                        owner_type=None;result=None
                        if t.text=='using':
                            detail+=': owned buffer'
                            if i+3<limit and tokens[i+2].text==':':
                                result=result_owner_at(tokens,i+3)
                                if not result and resolve_owner:
                                    annotation=tokens[i+3].text
                                    if i+5<limit and tokens[i+4].text=='.':annotation+='.'+tokens[i+5].text
                                    owner_type=resolve_owner(annotation)
                            if result:detail=t.text+' '+n.text+': outcome<'+','.join(result)+'>'
                            if i+3<limit and tokens[i+2].text=='=':
                                candidate=tokens[i+3].text
                                if candidate in self.records and self.members[candidate].kind==7:owner_type=candidate
                                elif candidate!='move' and resolve_owner:
                                    if i+5<limit and tokens[i+4].text=='.':candidate+='.'+tokens[i+5].text
                                    owner_type=resolve_owner(candidate)
                                elif candidate=='move' and i+4<limit:
                                    source=tokens[i+4].text
                                    for frame in reversed(visible):
                                        if source in frame:owner_type=frame[source].owner_type;result=frame[source].result_owner;break
                            if owner_type:detail=t.text+' '+n.text+': owned struct '+owner_type
                        elif i+3<limit and tokens[i+2].text==':':
                            name=tokens[i+3].text;result=result_owner_at(tokens,i+3)
                            detail+=': '+('outcome<'+','.join(result)+'>' if result else name)
                            if name in self.records and self.members[name].kind==22:owner_type=name
                        visible[-1][n.text]=Symbol(n,detail,6,owner_type=owner_type,result_owner=result)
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
        if p.suffix!='.mor' and not frontends.for_suffix(p.suffix):raise ValueError('unsupported document suffix')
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
            'documentFormattingProvider':True,'referencesProvider':True,'renameProvider':{'prepareProvider':True},
            'signatureHelpProvider':{'triggerCharacters':['(',',','（','，']},
            'codeActionProvider':{'codeActionKinds':['quickfix']},
            'completionProvider':{'triggerCharacters':['.',':']},'definitionProvider':True,'hoverProvider':True}}

    def overlays(self):
        return {p:d['text'] for p,d in self.documents.items()}

    def validate_text(self,value):
        if not isinstance(value,str) or len(value.encode('utf-8'))>MAX_DOC:raise ValueError('document exceeds 1 MiB')

    def source_graph(self,path):
        root=self.project_root(path);manifest=root/'moraine.json';package_graph=None
        if manifest.exists() or manifest.is_symlink():
            from moraine_packages import read_json,resolve_project
            config=read_json(manifest)
            if not isinstance(config,dict):raise ValueError('invalid project manifest')
            if config.get('dependencies'):
                package_graph=resolve_project(manifest,config)
        return Modules(path,overlays=self.overlays(),project_root=root,package_graph=package_graph)

    def frontend_project(self,path):
        workspace=self.project_root(path)
        project=next((p for p in path.parents if (p==workspace or workspace in p.parents)
                      and ((p/'moraine.json').exists() or (p/'moraine.json').is_symlink())),None)
        return project

    def frontend_diagnostics(self,path,text,name):
        return frontends.load(name).diagnostics(text,path,self.frontend_project(path),self.target,span)

    def package_symbols(self,path,spec):
        """Read the public entry from the same verified graph as diagnostics."""
        from moraine_packages import resolve_project,read_json
        project=self.frontend_project(path)
        if not project or not spec.startswith('pkg:'):return {}
        try:
            manifest=project/'moraine.json'
            graph=resolve_project(manifest,read_json(manifest),locked=True)
            if path!=graph.project.entry.with_suffix(path.suffix):return {}
            if any(pkg is not graph.project and not pkg.content_digest for pkg in graph.packages.values()):return {}
            target=graph.import_path(graph.project.entry,spec)
            self.workspace_path(target.as_uri())
            source=graph.read_source(target).decode('utf-8')
            if self.documents.get(target,{}).get('text',source)!=source:return {}
            def location(token):
                return {'uri':target.as_uri(),'range':span(source,token.pos,token.pos+len(token.text))}
            result={key:(symbol.detail,location(symbol.token))
                    for key,symbol in Index(target,source).members.items() if symbol.public and symbol.kind==3}
            if 'trait' in source:
                from moraine import Parser
                parser=Parser(source,target)
                parser.file(syntax_only=True)
                for name,(token,methods) in parser.trait_locations.items():
                    result[name]=('特征 '+name,location(token))
                    for key,member in methods.items():
                        ret=parser.public_traits[name][0][key]
                        result[name+'.'+key]=(f'{key}(值: Self) 返回 {ret}',location(member))
            return result
        except (OSError,ValueError,Error,RecursionError):return {}

    def diagnostics(self):
        overlays=self.overlays();errors={};seen=set()
        for path in sorted(overlays):
            if frontends.for_suffix(path.suffix):
                try:
                    self.workspace_path(path.as_uri())
                    errors[path]=self.frontend_diagnostics(path,overlays[path],frontends.for_suffix(path.suffix))
                except (ValueError,OSError,ImportError,SyntaxError) as err:
                    errors[path]=[{'range':span(overlays[path],0,0),'severity':1,'source':'moraine','message':str(err)}]
                continue
            graph=None
            try:
                self.workspace_path(path.as_uri())
                graph=self.source_graph(path)
                Compiler(graph.parse(path),self.target).compile()
            except (Error, OSError, UnicodeError, RecursionError, ValueError) as caught:
                if isinstance(caught,Error):
                    origin=caught.token.origin or path
                    text=(graph.sources if graph else {}).get(origin,overlays.get(origin,''))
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
            if path in self.documents:
                data['version']=self.documents[path]['version']
                self.documents[path]['diagnostics']=data['diagnostics']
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
        try:
            graph=self.source_graph(index.path)
            target=graph.import_path(index.path,record[1])
            # Built-ins are read-only and resolved from the compiler bundle, not arbitrary URIs.
            if target in STD_MODULES.values():
                reader=Modules(index.path)
                return Index(target,reader.read(target).decode('utf-8'))
            return self.index(target)
        except (Error,ValueError,OSError,UnicodeError):return None

    def enum_symbols(self,index,qualifier):
        if '.' in qualifier:
            alias,name=qualifier.split('.',1);doc=self.imported(index,alias)
            if doc and name in doc.enums and doc.members[name].public:return doc,doc.enums[name]
        elif qualifier in index.enums:return index,index.enums[qualifier]
        return None,{}

    def owner_fields(self,index,qualifier):
        if qualifier and '.' in qualifier:
            alias,name=qualifier.split('.',1);doc=self.imported(index,alias)
            if doc and name in doc.records and doc.members[name].public:return doc,doc.records[name]
        elif qualifier in index.records:return index,index.records[qualifier]
        return None,{}

    def nested_owner_fields(self,index,local,path):
        base,*fields=path.split('.')
        binding=(local or {}).get(base)
        if not binding or not binding.owner_type:return None,{}
        doc,members=self.owner_fields(index,binding.owner_type)
        for field in fields:
            symbol=members.get(field)
            if not doc or not symbol:return None,{}
            ty=symbol.detail.rsplit(': ',1)[-1]
            doc,members=self.owner_fields(doc,ty)
        return doc,members

    def owner_result(self,index,candidate):
        if '.' in candidate:
            alias,name=candidate.split('.',1);doc=self.imported(index,alias)
            if not doc:return None
            member=doc.members.get(name)
            if not member or not member.public:return None
            if name in doc.records:return candidate
            match=re.search(r'->\s*('+WORD+r')$',member.detail)
            if match and match[1] in doc.records and doc.members[match[1]].public:return alias+'.'+match[1]
        else:
            if candidate in index.records:return candidate
            member=index.members.get(candidate)
            if member:
                match=re.search(r'->\s*((?:'+WORD+r'\.)?'+WORD+r')$',member.detail)
                if match and self.owner_fields(index,match[1])[0]:return match[1]
        return None

    def code_actions(self,params):
        uri=params['textDocument']['uri']
        path=self.workspace_path(uri)
        doc=self.documents.get(path)
        if not doc or self.uris.get(path)!=uri or not frontends.for_suffix(path.suffix):return []
        context=params['context']
        if context.get('only') and 'quickfix' not in context['only']:return []
        text=doc['text']
        start=offset(text,params['range']['start'])
        end=offset(text,params['range']['end'])
        actions=[]
        # Use only server-produced edits from the current document version.
        for item in doc.get('diagnostics',[]):
            replacement=item.get('data',{}).get('replacement')
            if not replacement:continue
            target=item['range']
            a=offset(text,target['start']);b=offset(text,target['end'])
            if not (start<=end and start<b and (end>a or start==end==a)):continue
            if context.get('diagnostics') and not any(
                d.get('range')==target and d.get('message')==item['message']
                for d in context['diagnostics'] if isinstance(d,dict)):continue
            edit={'textDocument':{'uri':uri,'version':doc['version']},
                  'edits':[{'range':target,'newText':replacement}]}
            actions.append({'title':f'将「{text[a:b]}」改为「{replacement}」',
                            'kind':'quickfix','diagnostics':[item],
                            'edit':{'documentChanges':[edit]}})
        return actions

    def package_references(self,path,text,caret,include):
        """Reverse navigation is confined to the direct consumer of this installed package."""
        from moraine_packages import read_json,resolve_project,safe_read
        workspace=self.project_root(path)
        vendor=next((p for p in path.parents if p.name=='vendor' and workspace in p.parents),None)
        if not vendor:return []
        index=Index(path,text)
        token,_=index.word(caret)
        member=index.members.get(token.text) if token else None
        if not member or not member.public or member.kind!=3 or member.token!=token:return []
        root=vendor.parent;manifest=root/'moraine.json'
        try:
            graph=resolve_project(manifest,read_json(manifest),locked=True)
            specs={'pkg:'+name for name,pkg in graph.project.dependencies.items()
                   if pkg.entry==path and pkg.content_digest}
            if not specs or graph.read_source(path).decode('utf-8')!=text:return []
            result=[]
            for name,suffix in frontends.FRONTENDS.items():
                source=graph.project.entry.with_suffix(suffix)
                self.workspace_path(source.as_uri())
                hook=getattr(frontends.load(name),'package_uses',None)
                if not hook:continue
                draft=self.documents.get(source)
                if not draft and not source.exists():continue
                content=draft['text'] if draft else safe_read(root,source.relative_to(root),MAX_DOC).decode('utf-8')
                for a,b in hook(content,specs,token.text):
                    result.append({'uri':self.uris.get(source,source.as_uri()),'range':span(content,a,b)})
            if include and result:
                result.insert(0,{'uri':self.uris[path],'range':span(text,token.pos,token.pos+len(token.text))})
            return result
        except (OSError,ValueError,Error,RecursionError):return []

    def package_alias(self,path,text,caret,new):
        # Only edit the importing entry. Reject ambiguous shadowing and generated files.
        if path.suffix!='.mor' or any(path.with_suffix(s).exists() for s in frontends.FRONTENDS.values()):
            return None
        index=Index(path,text)
        token=next((t for t in index.tokens if t.pos<=caret<t.pos+len(t.text)),None)
        if not token or token.text not in index.imports:return None
        name=token.text
        declaration,literal=index.imports[name]
        if not literal.text.startswith('"pkg:') or not self.package_symbols(path,literal.text[1:-1]):return None
        uses=[]
        for i,t in enumerate(index.tokens):
            if t.text!=name:continue
            if t!=declaration and (i+1==len(index.tokens) or index.tokens[i+1].text!='.' or
                                   (i and index.tokens[i-1].text=='.')):return None
            uses.append((t.pos,t.pos+len(name)))
        if new is not None:
            from moraine import RESERVED
            if (len(new)>256 or not re.fullmatch(WORD,new) or new in RESERVED or
                    (new!=name and any(t.text==new for t in index.tokens))):
                raise ValueError('Invalid or conflicting package alias')
        return name,token.pos,declaration.pos,uses,None,True

    def refactor(self,method,params):
        path=self.workspace_path(params['textDocument']['uri'])
        doc=self.documents.get(path)
        frontend=frontends.for_suffix(path.suffix)
        refs=method.endswith('/references')
        if not doc:return [] if refs else None
        if not refs and 'vendor' in path.relative_to(self.project_root(path)).parts[:-1]:return None
        uri=self.uris[path];text=doc['text']
        new=params['newName'] if method.endswith('/rename') else None
        if method.endswith('/rename') and not isinstance(new,str):raise ValueError('expected newName')
        try:
            caret=offset(text,params['position'])
            if frontend:
                plugin=frontends.load(frontend)
                if not hasattr(plugin,'occurrences'):return [] if refs else None
                hit=plugin.occurrences(text,caret,lambda spec:self.package_symbols(path,spec),new)
            else:
                hit=self.package_alias(path,text,caret,new)
                if refs and not hit:
                    return self.package_references(path,text,caret,params.get('context',{}).get('includeDeclaration',True))
        except ValueError as e:raise RpcError(-32803,str(e)) from None
        if not hit:return [] if refs else None
        name,start,key,uses,external,writable=hit
        if refs:
            include=params.get('context',{}).get('includeDeclaration',True)
            return ([external] if external and include else [])+[
                {'uri':uri,'range':span(text,a,b)} for a,b in uses if include or a!=key]
        if not writable:return None
        if new is None:return {'range':span(text,start,start+len(name)),'placeholder':name}
        chunks=[];last=0
        for a,b in uses:
            chunks.extend((text[last:a],new));last=b
        updated=''.join(chunks)+text[last:]
        if not frontend:
            try:
                self.validate_text(updated)
                for source in (text,updated):
                    graph=self.source_graph(path)
                    graph.overlays[path]=source
                    Compiler(graph.parse(path),self.target).compile()
            except (Error,ValueError,OSError,RecursionError) as err:
                raise RpcError(-32803,'Cannot verify package alias change: '+str(err)) from None
        elif self.frontend_diagnostics(path,text,frontend) or self.frontend_diagnostics(path,updated,frontend):
            raise RpcError(-32803,'重命名前后均须通过中文检查，请检查命名冲突和源码诊断')
        edits=[{'range':span(text,a,b),'newText':new} for a,b in uses]
        return {'documentChanges':[{'textDocument':{'uri':uri,'version':doc['version']},'edits':edits}]}

    def language(self,method,params):
        path=self.workspace_path(params['textDocument']['uri'])
        if method=='textDocument/formatting':
            from moraine_fmt import format_document
            if path not in self.documents:return []
            text=self.documents[path]['text']
            try:
                formatted=format_document(path,text)
            except (Error,ValueError,RecursionError) as err:
                raise RpcError(-32803,err.message if isinstance(err,Error) else str(err)) from None
            if formatted==text:return []
            return [{'range':span(text,0,len(text)),'newText':formatted}]
        frontend=frontends.for_suffix(path.suffix)
        if frontend:
            completion=method.endswith('/completion')
            if path not in self.documents:return [] if completion else None
            try:
                plugin=frontends.load(frontend)
            except (ImportError,OSError,SyntaxError,ValueError):
                return [] if completion else None
            text=self.documents[path]['text']
            caret=offset(text,params['position'])
            resolve=lambda spec:self.package_symbols(path,spec)
            if completion:
                complete=getattr(plugin,'complete',None)
                return complete(text,caret,span,resolve) if complete else []
            inspect=getattr(plugin,'inspect_draft',None)
            return inspect(method,text,caret,self.uris[path],span,resolve) if inspect else None
        if method.endswith('/signatureHelp'):return None
        index=self.index(path)
        if not index:return [] if method.endswith('/completion') else None
        caret=offset(index.text,params['position'])
        if index.in_trivia(caret):return [] if method.endswith('/completion') else None
        local=index.scopes(caret,lambda candidate:self.owner_result(index,candidate))
        if method.endswith('/completion'):
            before=index.text[index.text.rfind('\n',0,caret)+1:caret]
            variant=re.search(r'((?:'+WORD+r'\.)?'+WORD+r')::([A-Za-z_0-9]*)$',before)
            qualified=re.search(r'('+WORD+r'(?:\.'+WORD+r')*)\.([A-Za-z_0-9]*)$',before)
            fragment=re.search(r'[A-Za-z_][A-Za-z0-9_]*$',before)
            items={}
            def add(label,kind,detail):items.setdefault(label,{'label':label,'kind':kind,'detail':detail})
            type_args=re.search(r'((?:'+WORD+r'\.)?'+WORD+r')::\s*<\s*((?:'+WORD+r'\s*,\s*)?)([A-Za-z_0-9]*)$',before)
            if type_args:
                callee,prior,prefix=type_args.groups()
                module=index;name=callee
                if '.' in callee:
                    alias,name=callee.split('.',1);module=self.imported(index,alias)
                symbol=module.members.get(name) if module else None
                if callee=='vec' and not prior:
                    for label in GENERIC_DOMAINS['integer']:add(label,25,'Fixed-width vector element type')
                    add('string_utf8',25,'Owning UTF-8 text vector element')
                if symbol and (module is index or symbol.public):
                    generic=re.search(r'fn\s+'+WORD+r'\s*<([^>]+)>',symbol.detail)
                    if generic:
                        params=generic[1].split(',');position=1 if prior else 0
                        if position<len(params):
                            parts=params[position].split(':');domain=parts[1].strip() if len(parts)==2 else 'integer'
                            for label in GENERIC_DOMAINS.get(domain,()):add(label,25,'Explicit '+domain+' type argument')
            elif variant:
                qualifier,prefix=variant.groups();_,symbols=self.enum_symbols(index,qualifier)
                for label,symbol in symbols.items():add(label,symbol.kind,symbol.detail)
            elif qualified:
                alias,prefix=qualified.groups();record=(local or {}).get(alias.split('.')[0])
                if record and record.owner_type:
                    for label,symbol in self.nested_owner_fields(index,local,alias)[1].items():add(label,symbol.kind,symbol.detail)
                module=None if record and record.owner_type or '.' in alias else self.imported(index,alias)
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
                if re.search(r'fn\s+'+WORD+r'\s*<[^>{}]*\b[A-Z][A-Za-z0-9]*\s*:\s*$',tail):
                    for label in ('integer','float','number'):add(label,25,DOCS[label])
                elif typing:
                    for label in TYPES:add(label,25,'Moraine type')
                    for label,symbol in index.members.items():
                        if symbol.kind in (22,13,7):add(label,symbol.kind,symbol.detail)
                else:
                    for source in (local or {},index.members):
                        for label,symbol in source.items():add(label,symbol.kind,symbol.detail)
                    for alias in index.imports:add(alias,9,'module alias')
                    if local is not None:
                        for name in sorted(BUILTINS|set(DOCS)):add(name,3 if name in BUILTINS else 14,DOCS.get(name,'Moraine built-in'))
                        for name in ('let','var','return','if','while','break','continue','match','unsafe'):add(name,14,'Moraine keyword')
                    else:
                        for name in ('import','fn','pub','export','extern','struct','enum','owned'):add(name,14,'Moraine declaration')
            return [items[k] for k in sorted(items) if k.startswith(prefix)][:100]
        token,alias=index.word(caret)
        if not token:return None
        doc=index;symbol=None;intrinsic=None
        preceding=index.text[index.text.rfind('\n',0,token.pos)+1:token.pos]
        variant=re.search(r'((?:'+WORD+r'\.)?'+WORD+r')::\s*$',preceding)
        if variant:
            found,symbols=self.enum_symbols(index,variant.group(1))
            if found:doc=found;symbol=symbols.get(token.text)
        elif alias:
            chain=re.search(r'('+WORD+r'(?:\.'+WORD+r')*)\.\s*$',preceding)
            alias=chain[1] if chain else alias
            record=(local or {}).get(alias.split('.')[0])
            if record and record.owner_type:
                found,fields=self.nested_owner_fields(index,local,alias)
                if found:doc=found;symbol=fields.get(token.text)
            imported=None if record and record.owner_type or '.' in alias else self.imported(index,alias)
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
            elif method in ('textDocument/references','textDocument/prepareRename','textDocument/rename'):
                result=self.refactor(method,params)
            elif method=='textDocument/codeAction':result=self.code_actions(params)
            elif method in ('textDocument/formatting','textDocument/completion','textDocument/definition','textDocument/hover','textDocument/signatureHelp'):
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
