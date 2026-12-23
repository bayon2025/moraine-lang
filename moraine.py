#!/usr/bin/env python3
"""Moraine 0.20: typed systems subset compiled directly to LLVM IR."""
import argparse
import json
import os
import platform
import selectors
import shutil
import signal
import time
import re
import subprocess
import stat
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from moraine_version import VERSION

LEX = re.compile(r'\s+|//[^\n]*|"(?:[^"\\\n]|\\.)*"|[0-9]+(?:[iu](?:8|16|32|64))?|[A-Za-z_][A-Za-z_0-9]*|->|==|!=|<=|>=|&&|\|\||[(){}\[\].:,;=+*/%<>!-]')
INTEGERS = {s+str(n): n for s in 'iu' for n in (8,16,32,64)}
TYPES = {t:'i'+str(n) for t,n in INTEGERS.items()} | {'bool':'i1','ptr':'ptr','unit':'void'}
BORROWS = ('borrow[u8]', 'borrow mut[u8]')
OUTCOME = 'outcome'
STDLIB = Path(__file__).resolve().parent/'stdlib'
STD_MODULES = {'std:core':STDLIB/'core.mor','std:io':STDLIB/'io.mor','std:stats':STDLIB/'stats.mor','std:text':STDLIB/'text.mor','std:fs':STDLIB/'fs.mor','std:net':STDLIB/'net.mor'}
# Literal-only hosted calls never expose a C pointer as a Moraine value.
HOST_TEXT = {
    'print': ('moraine_os_text', '1', False, False),
    'println': ('moraine_os_text', '1', True, False),
    'eprintln': ('moraine_os_text', '2', True, False),
    'write_text': ('moraine_os_text', None, False, False),
    'arg_is': ('moraine_os_arg_equal', None, False, True),
}
BUILTINS = {'cstr','argv_at','null_ptr','slice','len','widen_u32','widen_u64','narrow_u32','narrow_u8','widen_i32','unsafe_view_i16','ptr_aligned_i16','buffer_ok','ok','err'}
RESERVED = {'fn','extern','export','let','var','if','else','while','return','unsafe','true','false','struct','import','pub','defer','using','move','alloc_u8','borrow','mut','match',OUTCOME} | set(TYPES) | BUILTINS

@dataclass
class Token:
    text: str
    pos: int
    origin: Path = None

@dataclass
class Owned:
    pointer: str
    length: str
    state: str = 'live'

@dataclass
class Borrow:
    pointer: str
    length: str
    mutable: bool

class Error(Exception):
    def __init__(self, token, message):
        self.token, self.message = token, message

class Parser:
    def __init__(self, source, origin=None):
        self.tokens=[]; self.i=0
        p=0
        while p<len(source):
            m=LEX.match(source,p)
            if not m: raise Error(Token(source[p],p,origin),'unexpected character')
            text=m[0]
            if not text.isspace() and not text.startswith('//'): self.tokens.append(Token(text,p,origin))
            p=m.end()
        self.tokens.append(Token('',p,origin))

    def peek(self): return self.tokens[self.i]
    def take(self):
        t=self.peek()
        if not t.text: raise Error(t,'unexpected end of input')
        self.i+=1
        return t
    def accept(self,s):
        if self.peek().text==s: return self.take()
    def need(self,s):
        return self.accept(s) or self.fail(f'expected {s!r}')
    def fail(self,message): raise Error(self.peek(),message)
    def name(self):
        t=self.take()
        if not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*',t.text) or t.text in RESERVED:
            raise Error(t,'expected an identifier')
        return t
    def typ(self, unit=False):
        if self.accept('borrow'):
            mutable=bool(self.accept('mut'))
            self.need('[');self.need('u8');self.need(']')
            return BORROWS[mutable]
        if self.accept('['):
            item=self.take()
            if item.text not in INTEGERS: raise Error(item,'array and slice elements must be fixed-width integers')
            if self.accept(']'): return item.text+'[]'
            self.need(';'); count=self.take()
            if not re.fullmatch(r'[0-9]{1,4}',count.text) or not 1<=int(count.text)<=256:
                raise Error(count,'array length must be between 1 and 256')
            self.need(']')
            return f'{item.text}[{int(count.text)}]'
        t=self.take()
        if not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*',t.text) or (t.text=='unit' and not unit): raise Error(t,'expected a value type' if not unit else 'unknown type')
        return t.text
    def args(self, parse):
        self.need('('); items=[]
        if self.peek().text!=')':
            while True:
                items.append(parse())
                if not self.accept(','): break
        self.need(')')
        return items
    def param(self):
        n=self.name(); self.need(':')
        return n,self.typ()
    def file(self):
        out=[]; structs=[]; imports=[]
        while self.peek().text:
            if self.accept('import'):
                alias=self.name(); source=self.take()
                if not source.text.startswith('"'):raise Error(source,'expected a quoted module path')
                self.need(';'); imports.append((alias,source)); continue
            if self.accept('struct'):
                ident=self.name(); self.need('{'); fields=[]
                while not self.accept('}'):
                    fields.append(self.param())
                    if not self.accept(','):
                        self.need('}'); break
                structs.append((ident,fields)); continue
            mode=(self.accept('extern') or self.accept('export') or self.accept('pub'))
            if mode and mode.text=='extern': self.need('"C"')
            self.need('fn')
            n=self.name(); args=self.args(self.param)
            self.need('->'); ret=self.typ(True)
            if mode and mode.text=='extern':
                self.need(';'); body=None
            else: body=self.block()
            out.append((n,args,ret,body,mode.text if mode else ''))
        return out,structs,imports
    def block(self):
        self.need('{'); body=[]
        while not self.accept('}'): body.append(self.stmt())
        return body
    def stmt(self):
        t=self.peek()
        if t.text in ('let','var'):
            self.take(); n=self.name(); self.need(':'); typ=self.typ(); self.need('='); e=self.expr(); self.need(';')
            return t,(n,typ,e)
        if self.accept('using'):
            n=self.name(); self.need('=')
            if self.accept('move'):payload=(True,self.name())
            else:
                self.need('alloc_u8');self.need('(')
                payload=(False,self.expr());self.need(')')
            self.need(';');return t,(n,payload)
        if t.text=='free' and re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*',self.tokens[self.i+1].text):
            self.take();name=self.name();self.need(';');return t,name
        if self.accept('defer'):
            e=self.expr(); self.need(';'); return t,e
        if self.accept('return'):
            e=None if self.peek().text==';' else self.expr()
            self.need(';'); return t,e
        if self.accept('match'):
            value=self.expr();self.need('{')
            self.need('ok');self.need('(');ok=self.name();self.need(')');yes=self.block()
            self.need('err');self.need('(');err=self.name();self.need(')');no=self.block()
            self.need('}');return t,(value,ok,yes,err,no)
        if self.accept('if'):
            e=self.expr(); yes=self.block()
            return t,(e,yes,self.block() if self.accept('else') else [])
        if self.accept('while'): return t,(self.expr(),self.block())
        if self.accept('unsafe'): return t,self.block()
        if re.fullmatch(r'[A-Za-z_]\w*',t.text) and self.tokens[self.i+1].text=='=':
            n=self.name(); self.need('='); e=self.expr(); self.need(';')
            return Token('=',n.pos,n.origin),(n,e)
        e=self.expr()
        if self.accept('='):
            if e[0]!='index':raise Error(e[1],'expected an indexed owned buffer assignment')
            value=self.expr();self.need(';')
            return Token('index=',e[1].pos,e[1].origin),(e,value)
        self.need(';')
        return Token('expr',t.pos,t.origin),e
    PRECEDENCE={'==':1,'!=':1,'<':2,'>':2,'<=':2,'>=':2,'+':3,'-':3,'*':4,'/':4,'%':4}
    def expr(self, min_prec=1):
        t=self.take()
        if t.text=='borrow':
            mutable=bool(self.accept('mut'))
            e=('borrow',t,(self.name(),mutable))
        elif t.text in ('-','!'):
            e=('unary',t,self.expr(5))
        elif t.text=='(':
            e=self.expr(); self.need(')')
        elif t.text=='[':
            elements=[]
            if not self.accept(']'):
                while True:
                    elements.append(self.expr())
                    if self.accept(']'): break
                    self.need(',')
                    if self.accept(']'): break
            e=('array',t,elements)
        elif t.text in ('true','false') or t.text[0].isdigit() or t.text.startswith('"'):
            e=('lit',t,None)
        elif re.fullmatch(r'[A-Za-z_]\w*',t.text):
            e=('call',t,self.args(self.expr)) if self.peek().text=='(' else ('name',t,None)
        else: raise Error(t,'expected an expression')
        while self.peek().text in ('[','.'):
            if self.accept('['):
                index=self.expr();self.need(']')
                e=('index',index[1],(e,index))
            else:
                self.need('.');field=self.name()
                if self.peek().text=='(' and e[0]=='name':
                    e=('call',Token(e[1].text+'.'+field.text,e[1].pos,field.origin),self.args(self.expr))
                else:e=('field',field,e)
        while self.PRECEDENCE.get(self.peek().text,0)>=min_prec:
            op=self.take()
            e=('bin',op,(e,self.expr(self.PRECEDENCE[op.text]+1)))
        return e

class Modules:
    """Resolve a confined source graph, then qualify private IR names."""
    def __init__(self,root,overlays=None,project_root=None,profile=None,package_graph=None):
        self.root=project_root if project_root is not None else root.resolve().parent
        self.package_graph=package_graph
        self.project_root=project_root
        self.overlays={} if overlays is None else overlays
        self.modules={}
        self.pending=[]
        self.sources={}
        self.total=0
        self.hosted=False
        self.profile=profile

    def import_path(self,owner,t):
        try:value=json.loads(t.text)
        except ValueError:raise Error(t,'invalid module path') from None
        if value in STD_MODULES:
            if value in ('std:io','std:fs','std:net'):
                if self.profile in ('core','kernel','user'):
                    raise Error(t,f'profile {self.profile} forbids hosted {value}')
                self.hosted=True
            return STD_MODULES[value]
        if owner in STD_MODULES.values():raise Error(t,'bundled modules may import only bundled modules')
        if value.startswith('pkg:'):
            if self.package_graph is None:
                raise Error(t,'local package imports require moraine project check/build/run')
            try:
                path=self.package_graph.import_path(owner,value)
            except ValueError as err:raise Error(t,str(err)) from None
            if path is None:raise Error(t,'undeclared local package import: '+value)
            return path
        if not re.fullmatch(r'(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.mor',value):
            raise Error(t,'module path must be relative, use .mor and not traverse directories')
        path=owner.parent
        for piece in value.split('/'):
            path=path/piece
            if path.is_symlink():raise Error(t,'module path cannot contain a symlink')
        if self.package_graph is None:
            if self.root not in path.resolve().parents:raise Error(t,'module path leaves the project')
        else:
            try:self.package_graph.validate_local(owner,path)
            except ValueError as err:raise Error(t,str(err)) from None
        if path not in self.overlays and not path.is_file():raise Error(t,'module file not found: '+value)
        return path

    def read(self,path):
        bundled=path in STD_MODULES.values()
        root=STDLIB if bundled else self.root
        if self.package_graph is not None and not bundled:
            try:return self.package_graph.read_source(path)
            except ValueError as err:raise OSError(str(err)) from None
        parts=path.relative_to(root).parts
        directory=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            for part in parts[:-1]:
                child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=directory)
                os.close(directory);directory=child
            fd=os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=directory)
            with os.fdopen(fd,'rb') as source:
                if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                    raise OSError('module source is not a regular file')
                return source.read(1048577)
        finally:os.close(directory)

    def load(self,path,edge=None):
        if path in self.pending:raise Error(edge,'import cycle: '+' -> '.join(p.name for p in [*self.pending,path]))
        if path in self.modules:return self.modules[path]
        if len(self.modules)+len(self.pending)>=64:raise Error(edge or Token('',0,path),'project exceeds 64 source files')
        self.pending.append(path)
        try:
            data=self.overlays[path].encode("utf-8") if path in self.overlays and path not in STD_MODULES.values() else self.read(path)
            self.total+=len(data)
            if len(data)>1048576 or self.total>4194304:
                raise Error(edge or Token('',0,path),'source exceeds project size limit')
            text=data.decode('utf-8')
        except (OSError,UnicodeError) as err:
            raise Error(edge or Token('',0,path),'cannot read module: '+str(err)) from None
        self.sources[path]=text
        funcs,structs,imports=Parser(text,path).file()
        names={};public={}
        prefix=''
        # Assign imported namespaces after dependencies load to avoid sibling collisions.
        aliases={};children=set()
        for alias,where in imports:
            dest=self.import_path(path,where)
            if alias.text in aliases:raise Error(alias,'duplicate module alias')
            if dest in children:raise Error(where,'module already imported in this file')
            children.add(dest);aliases[alias.text]=self.load(dest,where)[2]
        if edge is not None:prefix=f'm{len(self.modules)+1}.'
        for n,_ in structs:
            if n.text in names:raise Error(n,'duplicate function or struct name')
            names[n.text]=prefix+n.text
        for n,args,ret,_,mode in funcs:
            if n.text in names:raise Error(n,'duplicate function or struct name')
            if edge is not None and mode=='export':raise Error(n,'only the entry file can export a C symbol')
            names[n.text]=n.text if mode in ('export','extern') else prefix+n.text
            if mode=='pub':
                if any(t not in TYPES and t!=OUTCOME and '[' not in t for t in [ret]+[x for _,x in args]):
                    raise Error(n,'pub function signatures cannot expose private struct types')
                public[n.text]=names[n.text]
        if path == STD_MODULES['std:io']:
            public.update({name:'$io.'+name for name in HOST_TEXT})
        if path == STD_MODULES['std:net']:
            public['write_text']='$net.write_text'
        def rename(n,v):return Token(v,n.pos,n.origin)
        def typ(t):return names.get(t,t)
        def expr(e):
            if e is None:return None
            k,t,x=e
            if k=='call':
                if '.' in t.text:
                    alias,member=t.text.split('.',1)
                    if alias not in aliases:raise Error(t,'unknown module alias '+alias)
                    if member not in aliases[alias]:raise Error(t,'module function is private or missing: '+t.text)
                    name=aliases[alias][member]
                else:
                    if t.text not in names and t.text not in BUILTINS:raise Error(t,'unknown function '+t.text)
                    name=names.get(t.text,t.text)
                return k,rename(t,name),[expr(a) for a in x]
            if k=='array':return k,t,[expr(a) for a in x]
            if k in ('index','bin'):return k,t,tuple(expr(a) for a in x)
            if k in ('field','unary'):return k,t,expr(x)
            return e
        def block(body):
            result=[]
            for t,x in body:
                if t.text in ('let','var'):
                    n,ty,e=x;x=(n,typ(ty),expr(e))
                elif t.text=='=':x=(x[0],expr(x[1]))
                elif t.text=='index=':x=(expr(x[0]),expr(x[1]))
                elif t.text=='using':
                    n,(move,payload)=x;x=(n,(move,payload if move else expr(payload)))
                elif t.text in ('return','expr','defer'):x=expr(x)
                elif t.text=='while':x=(expr(x[0]),block(x[1]))
                elif t.text=='if':x=(expr(x[0]),block(x[1]),block(x[2]))
                elif t.text=='match':x=(expr(x[0]),x[1],block(x[2]),x[3],block(x[4]))
                elif t.text=='unsafe':x=block(x)
                result.append((t,x))
            return result
        functions=[(rename(n,names[n.text]),[(token,typ(ty)) for token,ty in args],typ(ret),None if body is None else block(body),'' if mode=='pub' else mode) for n,args,ret,body,mode in funcs]
        structures=[(rename(n,names[n.text]),fields) for n,fields in structs]
        self.pending.pop()
        self.modules[path]=(functions,structures,public)
        return self.modules[path]

    def parse(self,entry):
        self.load(entry if self.project_root is not None else entry.resolve())
        funcs=[];structs=[];external={}
        for group,records,_ in self.modules.values():
            for n,args,ret,body,mode in group:
                if mode=='extern':
                    signature=([ty for _,ty in args],ret)
                    if n.text in external:
                        if signature!=external[n.text]:raise Error(n,'conflicting extern declarations')
                        # Do not skip malformed parameter names in repeated declarations.
                        if len({a.text for a,_ in args})!=len(args):raise Error(n,'duplicate parameter')
                        continue
                    external[n.text]=signature
                funcs.append((n,args,ret,body,mode))
            structs.extend(records)
        return funcs,structs

class DebugInfo:
    """DWARF line tables and function names, not local variable descriptions."""
    def __init__(self,entry,sources):
        self.sources=sources
        self.records=[]
        self.files={}
        self.locations={}
        file=self.file(entry)
        self.unit=self.add(f'distinct !DICompileUnit(language: DW_LANG_C99, file: !{file}, producer: "Moraine {VERSION}", isOptimized: false, runtimeVersion: 0, emissionKind: LineTablesOnly)')
        empty=self.add('!{}')
        self.signature=self.add(f'!DISubroutineType(types: !{empty})')
        self.dwarf=self.add('!{i32 2, !"Dwarf Version", i32 4}')
        self.version=self.add('!{i32 2, !"Debug Info Version", i32 3}')

    @staticmethod
    def quote(value):
        return '"'+''.join(chr(x) if 32<=x<127 and x not in (34,92) else f'\\{x:02X}' for x in str(value).encode('utf-8'))+'"'

    def add(self,value):
        self.records.append(value);return len(self.records)-1

    def file(self,path):
        if path not in self.files:
            self.files[path]=self.add(f'!DIFile(filename: {self.quote(path.name)}, directory: {self.quote(path.parent)})')
        return self.files[path]

    def locate(self,token):
        source=self.sources.get(token.origin,'')
        start=source.rfind('\n',0,token.pos)+1
        return source.count('\n',0,token.pos)+1,min(65535,len(source[start:token.pos].encode('utf-8'))+1)

    def subprogram(self,token):
        f=self.file(token.origin)
        line,_=self.locate(token)
        name=self.quote(token.text.rsplit('.',1)[-1])
        linkage=self.quote(token.text)
        return self.add(f'distinct !DISubprogram(name: {name}, linkageName: {linkage}, scope: !{f}, file: !{f}, line: {line}, type: !{self.signature}, scopeLine: {line}, spFlags: DISPFlagDefinition, unit: !{self.unit})')

    def location(self,scope,token):
        line,column=self.locate(token)
        key=scope,line,column
        if key not in self.locations:
            self.locations[key]=self.add(f'!DILocation(line: {line}, column: {column}, scope: !{scope})')
        return self.locations[key]

    def render(self):
        return [f'!llvm.dbg.cu = !{{!{self.unit}}}', f'!llvm.module.flags = !{{!{self.dwarf}, !{self.version}}}',
                *[f'!{i} = {r}' for i,r in enumerate(self.records)]]

class Compiler:
    def __init__(self, parsed,target,debug=None):
        self.funcs={}; self.defs=[]; self.globals=[]; self.target=target; self.trap=False; self.heap=False; self.heap_token=None; self.debug=debug
        functions,structs=parsed
        self.structs={}
        for n,fields in structs:
            if n.text in self.structs or not fields or len(fields)>16:
                raise Error(n,'expected a unique struct with 1 to 16 fields')
            if len({f.text for f,_ in fields})!=len(fields): raise Error(n,'duplicate struct field')
            if any(t not in INTEGERS and t!='bool' for _,t in fields):
                raise Error(n,'struct fields must be fixed-width integers or bool')
            self.structs[n.text]=fields
        for n,args,ret,body,mode in functions:
            if n.text in self.funcs or n.text in self.structs: raise Error(n,'duplicate function or struct name')
            for where,typ in [(n,ret),*args]:
                self.validate_type(where,typ)
                if mode and typ not in TYPES: raise Error(where,'aggregate values are not supported at the C ABI boundary')
            if ret.endswith('[]'):raise Error(n,'slices cannot be returned')
            if ret in BORROWS:raise Error(n,'borrowed views cannot be returned')
            seen=set()
            for param,_ in args:
                if param.text in seen: raise Error(param,'duplicate parameter')
                seen.add(param.text)
            if mode and (ret=='bool' or any(t=='bool' for _,t in args)):
                raise Error(n,'C ABI currently supports i32/u32/i64/u64/ptr and unit return only')
            if mode and any(t in ('i8','u8','i16','u16') for t in [ret]+[t for _,t in args]):
                raise Error(n,'C ABI narrow integers are not yet supported')
            if any(t=='ptr' for _,t in args) or ret=='ptr':
                if mode not in ('extern','export'): raise Error(n,'ptr may only occur in unsafe local bindings and C ABI signatures')
            self.funcs[n.text]=(n,args,ret,body,mode)

    def validate_type(self,token,typ):
        if typ not in TYPES and typ!=OUTCOME and typ not in BORROWS and typ not in self.structs and not self.array_info(typ) and not typ.endswith('[]'):
            raise Error(token,'unknown type '+typ)
    @staticmethod
    def array_info(typ):
        m=re.fullmatch(r'([iu](?:8|16|32|64))\[([0-9]+)\]',typ)
        return (m[1],int(m[2])) if m else None
    def llvm(self,typ):
        if typ in TYPES:return TYPES[typ]
        if typ in BORROWS:return '{ ptr, i32 }'
        if typ==OUTCOME:return '{ i1, i32 }'
        if typ in self.structs:return '%struct.'+typ
        if typ.endswith('[]'):return '{ ptr, i32 }'
        item,n=self.array_info(typ)
        return f'[{n} x {TYPES[item]}]'
    def checked(self,bad):
        trap,ok=self.label(),self.label()
        self.emit(f'br i1 {bad}, label %{trap}, label %{ok}')
        self.start(trap); self.trap=True; self.emit('call void @llvm.trap()'); self.emit('unreachable')
        self.start(ok)
    def pack(self,typ,values):
        value='poison';llvm=self.llvm(typ)
        for i,(child,v) in enumerate(values):
            value=self.result(f'insertvalue {llvm} {value}, {self.llvm(child)} {v}, {i}')
        return value
    def spill(self,typ,value):
        slot=self.temp();llvm=self.llvm(typ)
        self.alloc.append(f'  {slot} = alloca {llvm}')
        self.emit(f'store {llvm} {value}, ptr {slot}')
        return slot
    def view(self,expr,with_owned=False):
        if expr[0]=='name':
            _,entry=self.binding_entry(expr[1])
            if isinstance(entry,(Owned,Borrow)):
                if not with_owned:raise Error(expr[1],'owned buffers cannot be borrowed via slice; borrowed views cannot escape their call')
                if isinstance(entry,Owned):self.live_owned(expr[1],entry)
                self.access(expr[1],entry)
                return 'u8',entry.pointer,entry.length
            ty,slot,_=entry;info=self.array_info(ty)
            if info:return info[0],slot,str(info[1])
        ty,val=self.expr(expr)
        if ty.endswith('[]'):
            return ty[:-2],self.result(f'extractvalue {{ ptr, i32 }} {val}, 0'),self.result(f'extractvalue {{ ptr, i32 }} {val}, 1')
        info=self.array_info(ty)
        if info:return info[0],self.spill(ty,val),str(info[1])
        raise Error(expr[1],'expected a fixed array or slice')
    def header(self):
        ctypes={'i32':'int32_t','u32':'uint32_t','i64':'int64_t','u64':'uint64_t','ptr':'void *','unit':'void'}
        c_words=set(("alignas alignof asm auto bool char const constexpr double enum float goto inline int long "
                     "register restrict short signed sizeof static static_assert switch typedef typeof typeof_unqual "
                     "union unsigned void volatile Thread_local class template namespace new delete operator "
                     "this public private protected wchar_t typename nullptr using friend try catch throw "
                     "noexcept explicit virtual mutable thread_local decltype concept requires import module "
                     "export dynamic_cast const_cast static_cast reinterpret_cast char8_t char16_t char32_t "
                     "and and_eq bitand bitor compl not not_eq or or_eq xor xor_eq int8_t uint8_t int16_t uint16_t "
                     "int32_t uint32_t int64_t uint64_t intptr_t uintptr_t intmax_t uintmax_t").split())
        lines=['/* Generated by Moraine. See the library contract before passing pointers. */',
               '#include <stdint.h>','#ifdef __cplusplus','extern "C" {','#endif']
        for name,args,ret,_,mode in self.funcs.values():
            if mode!='export':continue
            if name.text in c_words or name.text.startswith('_') or name.text.isupper():
                raise Error(name,'export name is not safe for a generated C/C++ header')
            # Keep parameter names out of the declaration to avoid clashes with C macros.
            params=', '.join(ctypes[t] for _,t in args) or 'void'
            lines.append(f'{ctypes[ret]} {name.text}({params});')
        lines+=['#ifdef __cplusplus','}','#endif','']
        return '\n'.join(lines)
    def compile(self):
        for n,args,ret,body,mode in self.funcs.values():
            if mode=='extern':
                self.defs.append(f'declare {self.llvm(ret)} @{n.text}('+', '.join(TYPES[t] for _,t in args)+')')
            else: self.function(n,args,ret,body,mode)
        declarations=[f'%struct.{name} = type {{ '+', '.join(self.llvm(ty) for _,ty in fields)+' }' for name,fields in self.structs.items()]
        heap_declarations=[]
        if self.heap:
            for name,signature,ret,ir in [('calloc',['u64','u64'],'ptr','declare ptr @calloc(i64, i64)'),('free',['ptr'],'unit','declare void @free(ptr)')]:
                existing=self.funcs.get(name)
                if existing is None:heap_declarations.append(ir)
                elif existing[4]!='extern' or existing[2]!=ret or [t for _,t in existing[1]]!=signature:
                    raise Error(existing[0],'owned buffers require the standard C signature for '+name)
        return '\n'.join([f'target triple = "{self.target}"','']+declarations+self.globals+heap_declarations+(['declare void @llvm.trap()'] if self.trap else [])+['']+self.defs+(self.debug.render() if self.debug else []))+'\n'
    def emit(self,s):
        if self.debug:s+=f', !dbg !{self.debug.location(self.debug_scope,self.debug_token)}'
        self.code.append('  '+s)
    def temp(self):
        self.seq+=1
        return '%r'+str(self.seq)
    def label(self):
        self.seq+=1
        return 'b'+str(self.seq)
    def start(self,label): self.code.append(label+':')
    def result(self,inst):
        r=self.temp(); self.emit(r+' = '+inst)
        return r
    def function(self,n,args,ret,body,mode):
        self.code=[]; self.alloc=[]; self.seq=0; self.env=[{}]; self.cleanups=[[]]; self.loans={}; self.ret=ret; self.unsafe=0
        self.debug_token=n
        self.debug_scope=self.debug.subprogram(n) if self.debug else None
        for i,(name,t) in enumerate(args):
            if t in BORROWS:
                value='%a'+str(i)
                pointer=self.result(f'extractvalue {{ ptr, i32 }} {value}, 0')
                length=self.result(f'extractvalue {{ ptr, i32 }} {value}, 1')
                self.env[-1][name.text]=Borrow(pointer,length,t==BORROWS[1])
            else:self.binding(name,t,'%a'+str(i),False,parameter=True)
        done=self.block(body,False)
        if not done:
            if ret!='unit': raise Error(n,'not all paths return a value')
            self.emit('ret void')
        self.defs += [f'define {"internal " if mode!="export" else ""}{self.llvm(ret)} @{n.text}('+', '.join(f'{self.llvm(t)} %a{i}' for i,(_,t) in enumerate(args)) + ')' + (f' !dbg !{self.debug_scope}' if self.debug else '') + ' {','entry:',*self.alloc,*self.code,'}']
    def guard(self,tok):
        if not self.unsafe: raise Error(tok,'requires an explicit unsafe block')
    def binding(self,n,t,value,mutable,parameter=False):
        if n.text in self.env[-1]: raise Error(n,'duplicate binding')
        if t=='ptr' and not parameter: self.guard(n)
        slot=self.temp(); self.alloc.append(f'  {slot} = alloca {self.llvm(t)}')
        self.emit(f'store {self.llvm(t)} {value}, ptr {slot}')
        self.env[-1][n.text]=(t,slot,mutable)
    def binding_entry(self,n):
        for i in reversed(range(len(self.env))):
            if n.text in self.env[i]:return i,self.env[i][n.text]
        raise Error(n,'unknown binding '+n.text)
    def live_owned(self,n,entry):
        if entry.state!='live':raise Error(n,'owned buffer was '+entry.state)
    def access(self,token,entry,mutable=False):
        modes=self.loans.get(id(entry),[])
        if modes and (mutable or any(modes)):
            raise Error(token,'conflicting borrow: mutable access must be exclusive')

    def acquire(self,arg,expected):
        kind,t,payload=arg
        if kind!='borrow':raise Error(t,'expected an explicit borrow argument')
        name,mut=payload
        if BORROWS[mut]!=expected:raise Error(t,'borrow argument mode must match parameter')
        _,owner=self.binding_entry(name)
        if isinstance(owner,Owned):self.live_owned(name,owner)
        elif not isinstance(owner,Borrow):raise Error(name,'borrow requires an owned buffer or borrowed parameter')
        elif mut and not owner.mutable:raise Error(name,'cannot mutably reborrow a read-only view')
        self.access(name,owner,mut)
        value=self.pack(expected,[('ptr',owner.pointer),('i32',owner.length)])
        self.loans.setdefault(id(owner),[]).append(mut)
        return owner,value

    def lookup(self,n):
        _,entry=self.binding_entry(n)
        if isinstance(entry,Owned):
            self.live_owned(n,entry)
            raise Error(n,'owned buffers cannot be copied, passed or returned')
        if isinstance(entry,Borrow):raise Error(n,'borrowed views cannot be copied, stored or returned')
        return entry
    def owned(self,n,same_scope=False):
        i,entry=self.binding_entry(n)
        if not isinstance(entry,Owned):raise Error(n,'expected an owned buffer')
        self.live_owned(n,entry)
        self.access(n,entry,same_scope)
        if same_scope and i!=len(self.env)-1:
            raise Error(n,'move/free must occur in the block that declared this owner')
        return entry
    def allocate(self,n,arg):
        if self.target.split('-')[0] not in ('x86_64','aarch64','arm64'):
            raise Error(n,'owned heap buffers currently require a 64-bit x86 or ARM target')
        ty,count=self.expr(arg);self.need(arg[1],ty,'u32')
        self.heap=True
        self.heap_token=n
        size_ok=self.result(f'icmp ule i32 {count}, 1048576')
        nonzero=self.result(f'icmp ne i32 {count}, 0')
        attempt=self.result(f'and i1 {size_ok}, {nonzero}')
        alloc,skip,join=self.label(),self.label(),self.label()
        self.emit(f'br i1 {attempt}, label %{alloc}, label %{skip}')
        self.start(alloc)
        length=self.result(f'zext i32 {count} to i64')
        raw=self.result(f'call ptr @calloc(i64 {length}, i64 1)')
        self.emit('br label %'+join)
        self.start(skip);self.emit('br label %'+join)
        self.start(join)
        pointer=self.result(f'phi ptr [{raw}, %{alloc}], [null, %{skip}]')
        ok=self.result(f'icmp ne ptr {pointer}, null')
        used=self.result(f'select i1 {ok}, i32 {count}, i32 0')
        return Owned(pointer,used)
    def cleanup(self,entry):
        if isinstance(entry,str):self.emit(entry);return
        if entry.state!='live':return
        raw=entry.pointer
        valid=self.result(f'icmp ne ptr {raw}, null')
        release,again=self.label(),self.label()
        self.emit(f'br i1 {valid}, label %{release}, label %{again}')
        self.start(release);self.emit(f'call void @free(ptr {raw})');self.emit('br label %'+again)
        self.start(again)
    def index_address(self,ty,p,length,index):
        it,i=self.expr(index);self.need(index[1],it,'u32')
        self.checked(self.result(f'icmp uge i32 {i}, {length}'))
        return self.result(f'getelementptr {self.llvm(ty)}, ptr {p}, i32 {i}')
    @staticmethod
    def need(t,actual,wanted):
        if actual!=wanted: raise Error(t,f'expected {wanted}, found {actual}')
    def block(self,body,scope=True,payload=None):
        if scope:self.env.append({}); self.cleanups.append([])
        if payload:self.binding(payload[0],'i32',payload[1],False)
        done=False
        for t,x in body:
            if done: raise Error(t,'unreachable statement')
            previous=self.debug_token;self.debug_token=t
            done=self.stmt(t,x)
            self.debug_token=previous
        if not done:
            for entry in reversed(self.cleanups[-1]):self.cleanup(entry)
        if scope:self.env.pop(); self.cleanups.pop()
        return done
    def stmt(self,t,x):
        if t.text in ('let','var'):
            n,typ,e=x; self.validate_type(n,typ)
            if typ.endswith('[]'):raise Error(n,'slices cannot be stored in bindings')
            if typ in BORROWS:raise Error(n,'borrowed views cannot be stored')
            ty,val=self.expr(e); self.need(e[1],ty,typ); self.binding(n,typ,val,t.text=='var')
        elif t.text=='=':
            n,e=x; ty,slot,mut=self.lookup(n)
            if not mut: raise Error(n,'cannot assign to immutable binding')
            if ty=='ptr': self.guard(n)
            actual,v=self.expr(e); self.need(e[1],actual,ty); self.emit(f'store {self.llvm(ty)} {v}, ptr {slot}')
        elif t.text=='using':
            n,(move,payload)=x
            if n.text in self.env[-1]:raise Error(n,'duplicate binding')
            if move:
                old=self.owned(payload,same_scope=True)
                old.state='moved';owner=Owned(old.pointer,old.length)
            else:owner=self.allocate(n,payload)
            self.env[-1][n.text]=owner;self.cleanups[-1].append(owner)
        elif t.text=='free':
            owner=self.owned(x,same_scope=True)
            self.cleanup(owner);owner.state='freed'
        elif t.text=='index=':
            indexed,value=x
            base,index=indexed[2]
            if base[0]!='name':raise Error(base[1],'expected a named writable buffer or mutable fixed array')
            _,target=self.binding_entry(base[1])
            if isinstance(target,(Owned,Borrow)):
                if isinstance(target,Owned):self.live_owned(base[1],target)
                elif not target.mutable:raise Error(base[1],'cannot write through a read-only borrow')
                self.access(base[1],target,True)
                item,slot,length='u8',target.pointer,target.length
            else:
                array,slot,mutable=target
                info=self.array_info(array)
                if not info or not mutable:
                    raise Error(base[1],'expected a mutable fixed array, owned buffer or writable borrow')
                item,n=info;length=str(n)
            addr=self.index_address(item,slot,length,index)
            ty,val=self.expr(value);self.need(value[1],ty,item)
            self.emit(f'store {self.llvm(item)} {val}, ptr {addr}')
        elif t.text=='defer':
            kind,callee,args=x
            if kind!='call' or callee.text not in self.funcs:raise Error(t,'defer requires a named function call')
            ret,call=self.function_call(callee,args,deferred=True)
            if ret!='unit':raise Error(t,'defer cleanup must return unit')
            self.cleanups[-1].append(call)
        elif t.text=='return':
            ty,v=self.expr(x) if x else ('unit','')
            self.need(t,ty,self.ret)
            for scope in reversed(self.cleanups):
                for entry in reversed(scope):self.cleanup(entry)
            self.emit(f'ret {self.llvm(ty)}'+(' '+v if ty!='unit' else '')); return True
        elif t.text=='match':
            value,ok,yes,err,no=x
            ty,result=self.expr(value);self.need(value[1],ty,OUTCOME)
            tag=self.result(f'extractvalue {{ i1, i32 }} {result}, 0')
            payload=self.result(f'extractvalue {{ i1, i32 }} {result}, 1')
            a,b,end=self.label(),self.label(),self.label()
            self.emit(f'br i1 {tag}, label %{a}, label %{b}')
            self.start(a);da=self.block(yes,payload=(ok,payload))
            if not da:self.emit('br label %'+end)
            self.start(b);db=self.block(no,payload=(err,payload))
            if not db:self.emit('br label %'+end)
            if da and db:return True
            self.start(end)
        elif t.text=='unsafe':
            self.unsafe+=1; done=self.block(x); self.unsafe-=1; return done
        elif t.text in ('while','if'):
            if t.text=='while':
                e,body=x; check,yes,end=self.label(),self.label(),self.label()
                self.emit('br label %'+check); self.start(check)
                ty,v=self.expr(e); self.need(e[1],ty,'bool')
                self.emit(f'br i1 {v}, label %{yes}, label %{end}'); self.start(yes)
                if not self.block(body): self.emit('br label %'+check)
                self.start(end)
            else:
                e,a,b=x; yes,no,end=self.label(),self.label(),self.label()
                ty,v=self.expr(e); self.need(e[1],ty,'bool')
                self.emit(f'br i1 {v}, label %{yes}, label %{no}'); self.start(yes)
                da=self.block(a)
                if not da:self.emit('br label %'+end)
                self.start(no); db=self.block(b)
                if not db:self.emit('br label %'+end)
                if da and db:return True
                self.start(end)
        else:
            ty,_=self.expr(x)
            if ty!='unit': raise Error(t,'non-unit expression must be used')
        return False
    def literal_int(self,t,negative=False):
        m=re.fullmatch(r'([0-9]+)([iu](?:8|16|32|64))?',t.text)
        if not m: raise Error(t,'invalid integer literal')
        typ=m[2] or 'i32'; bits=INTEGERS[typ]
        digits=m[1].lstrip('0') or '0'
        if len(digits)>20: raise Error(t,f'integer literal outside {typ} range')
        value=int(digits)*(-1 if negative else 1)
        low,high=(-(1<<(bits-1)), (1<<(bits-1))-1) if typ[0]=='i' else (0,(1<<bits)-1)
        if not low<=value<=high: raise Error(t,f'integer literal outside {typ} range')
        return typ,str(value)
    def expr(self,e):
        kind,t,x=e
        if kind=='borrow':raise Error(t,'borrow is only allowed as a direct argument to a borrowed parameter')
        if kind=='lit':
            if t.text in ('true','false'):return 'bool','1' if t.text=='true' else '0'
            if t.text.startswith('"'):raise Error(t,'string literals belong in std:io text calls or unsafe cstr("…")')
            return self.literal_int(t)
        if kind=='name':
            ty,p,_=self.lookup(t)
            if ty=='ptr': self.guard(t)
            return ty,self.result(f'load {self.llvm(ty)}, ptr {p}')
        if kind=='array':
            if not 1<=len(x)<=256:raise Error(t,'array literal needs 1 to 256 elements')
            items=[self.expr(e) for e in x]
            ty=items[0][0]
            if ty not in INTEGERS:raise Error(t,'array elements must be fixed-width integers')
            for e,(actual,_) in zip(x,items):self.need(e[1],actual,ty)
            array=f'{ty}[{len(items)}]'
            return array,self.pack(array,items)
        if kind=='field':
            ty,val=self.expr(x)
            for i,(field,child) in enumerate(self.structs.get(ty,[])):
                if t.text==field.text:return child,self.result(f'extractvalue {self.llvm(ty)} {val}, {i}')
            raise Error(t,'unknown field '+t.text+' on '+ty)
        if kind=='index':
            base,index=x
            ty,p,length=self.view(base,with_owned=True)
            addr=self.index_address(ty,p,length,index)
            return ty,self.result(f'load {self.llvm(ty)}, ptr {addr}')
        if kind=='unary':
            if t.text=='-' and x[0]=='lit' and x[1].text[0].isdigit(): return self.literal_int(x[1],True)
            ty,v=self.expr(x)
            if t.text=='!':
                self.need(t,ty,'bool'); return ty,self.result(f'xor i1 {v}, 1')
            if ty not in INTEGERS or ty[0]!='i':raise Error(t,'negation needs a signed integer')
            return ty,self.result(f'sub {self.llvm(ty)} 0, {v}')
        if kind=='bin':
            a,b=x; ty,v=self.expr(a); other,w=self.expr(b); self.need(t,other,ty)
            if ty in ('ptr','bool') and t.text in ('==','!=') or ty in INTEGERS:
                ops={'+':'add','-':'sub','*':'mul'}
                if t.text in ops:return ty,self.result(f'{ops[t.text]} {self.llvm(ty)} {v}, {w}')
                if t.text in ('/','%'):
                    bits=INTEGERS[ty]; llvm=TYPES[ty]; signed=ty[0]=='i'
                    bad=self.result(f'icmp eq {llvm} {w}, 0')
                    if signed:
                        minval=self.result(f'icmp eq {llvm} {v}, {-1 << (bits-1)}')
                        minus1=self.result(f'icmp eq {llvm} {w}, -1')
                        overflow=self.result(f'and i1 {minval}, {minus1}')
                        bad=self.result(f'or i1 {bad}, {overflow}')
                    trap,ok=self.label(),self.label()
                    self.emit(f'br i1 {bad}, label %{trap}, label %{ok}')
                    self.start(trap); self.trap=True; self.emit('call void @llvm.trap()'); self.emit('unreachable')
                    self.start(ok)
                    op=('s' if signed else 'u')+('div' if t.text=='/' else 'rem')
                    return ty,self.result(f'{op} {llvm} {v}, {w}')
                codes={'==':'eq','!=':'ne','<':'lt','>':'gt','<=':'le','>=':'ge'}
                op=codes[t.text]
                if op not in ('eq','ne'): op=('s' if ty[0]=='i' else 'u')+op
                return 'bool',self.result(f'icmp {op} {self.llvm(ty)} {v}, {w}')
            raise Error(t,'operator is not defined for '+ty)
        if t.text=='widen_i32':
            if len(x)!=1:raise Error(t,'widen_i32 expects one i16 or u8 value')
            ty,val=self.expr(x[0])
            if ty=='u8':return 'i32',self.result(f'zext i8 {val} to i32')
            self.need(x[0][1],ty,'i16')
            return 'i32',self.result(f'sext i16 {val} to i32')
        if t.text in ('ptr_aligned_i16','unsafe_view_i16'):
            self.guard(t)
            view=t.text=='unsafe_view_i16'
            if len(x)!=(2 if view else 1):raise Error(t,'expected pointer and u32 length' if view else 'expected one pointer')
            ty,p=self.expr(x[0]);self.need(x[0][1],ty,'ptr')
            raw=self.result(f'ptrtoint ptr {p} to i64')
            lowbit=self.result(f'and i64 {raw}, 1')
            if not view:return 'bool',self.result(f'icmp eq i64 {lowbit}, 0')
            ty,n=self.expr(x[1]);self.need(x[1][1],ty,'u32')
            unaligned=self.result(f'icmp ne i64 {lowbit}, 0')
            nonempty=self.result(f'icmp ne i32 {n}, 0')
            null=self.result(f'icmp eq ptr {p}, null')
            null_read=self.result(f'and i1 {nonempty}, {null}')
            oversized=self.result(f'icmp ugt i32 {n}, 65536')
            bad=self.result(f'or i1 {unaligned}, {null_read}')
            self.checked(self.result(f'or i1 {bad}, {oversized}'))
            return 'i16[]',self.pack('i16[]',[('ptr',p),('u32',n)])
        if t.text in ('widen_u64','narrow_u32'):
            if len(x)!=1:raise Error(t,t.text+' expects exactly one argument')
            ty,val=self.expr(x[0])
            if t.text=='widen_u64':
                self.need(x[0][1],ty,'u32')
                return 'u64',self.result(f'zext i32 {val} to i64')
            self.need(x[0][1],ty,'u64')
            self.checked(self.result(f'icmp ugt i64 {val}, 4294967295'))
            return 'u32',self.result(f'trunc i64 {val} to i32')
        if t.text=='narrow_u8':
            if len(x)!=1:raise Error(t,'narrow_u8 expects one u32 value')
            ty,val=self.expr(x[0]);self.need(x[0][1],ty,'u32')
            self.checked(self.result(f'icmp ugt i32 {val}, 255'))
            return 'u8',self.result(f'trunc i32 {val} to i8')
        if t.text=='widen_u32':
            if len(x)!=1:raise Error(t,'widen_u32 expects one u8 value')
            ty,val=self.expr(x[0]);self.need(x[0][1],ty,'u8')
            return 'u32',self.result(f'zext i8 {val} to i32')
        if t.text=='buffer_ok':
            if len(x)!=1 or x[0][0]!='name':raise Error(t,'buffer_ok expects one named owned buffer')
            owner=self.owned(x[0][1])
            return 'bool',self.result(f'icmp ne ptr {owner.pointer}, null')
        if t.text in ('ok','err'):
            if len(x)!=1:raise Error(t,'outcome constructor expects one i32')
            ty,val=self.expr(x[0]);self.need(x[0][1],ty,'i32')
            return OUTCOME,self.pack(OUTCOME,[('bool','1' if t.text=='ok' else '0'),('i32',val)])
        if t.text=='len':
            if len(x)!=1:raise Error(t,'len expects one array, slice, owned buffer or borrowed view')
            _,_,length=self.view(x[0],with_owned=True);return 'u32',length
        if t.text=='slice':
            if len(x)!=3:raise Error(t,'slice expects array or slice, start, count')
            if x[0][0]!='name':raise Error(x[0][1],'slice source must be a named binding')
            ty,p,length=self.view(x[0])
            st,start=self.expr(x[1]);self.need(x[1][1],st,'u32')
            ct,count=self.expr(x[2]);self.need(x[2][1],ct,'u32')
            outside=self.result(f'icmp ugt i32 {start}, {length}')
            remaining=self.result(f'sub i32 {length}, {start}')
            oversized=self.result(f'icmp ugt i32 {count}, {remaining}')
            self.checked(self.result(f'or i1 {outside}, {oversized}'))
            addr=self.result(f'getelementptr {self.llvm(ty)}, ptr {p}, i32 {start}')
            return ty+'[]',self.pack(ty+'[]',[('ptr',addr),('u32',count)])
        if t.text in self.structs:
            fields=self.structs[t.text]
            if len(fields)!=len(x):raise Error(t,f'{t.text} expects {len(fields)} fields')
            items=[self.expr(e) for e in x]
            for e,(_,expected),(actual,_) in zip(x,fields,items):self.need(e[1],actual,expected)
            return t.text,self.pack(t.text,items)
        if t.text=='null_ptr':
            self.guard(t)
            if x: raise Error(t,'null_ptr expects no arguments')
            return 'ptr','null'
        if t.text=='argv_at':
            self.guard(t)
            if len(x)!=2: raise Error(t,'argv_at expects an argv pointer and i32 index')
            p,argv=self.expr(x[0]); self.need(x[0][1],p,'ptr')
            i,index=self.expr(x[1]); self.need(x[1][1],i,'i32')
            address=self.result(f'getelementptr ptr, ptr {argv}, i32 {index}')
            return 'ptr',self.result(f'load ptr, ptr {address}')
        if t.text=='cstr':
            self.guard(t)
            if len(x)!=1:raise Error(t,'cstr expects one string literal')
            return 'ptr',self.text_constant(t,x[0])
        if t.text=='$net.write_text':
            if len(x)!=3:raise Error(t,'write_text expects a socket token, string literal and deadline')
            handle_type,handle=self.expr(x[0]);self.need(x[0][1],handle_type,'i32')
            pointer=self.text_constant(t,x[1])
            deadline_type,deadline=self.expr(x[2]);self.need(x[2][1],deadline_type,'u64')
            return 'i32',self.result(f'call i32 @moraine_net_write_text(i32 {handle}, ptr {pointer}, i64 {deadline})')
        if t.text.startswith('$io.'):
            name=t.text[4:]
            symbol,index,newline,boolean=HOST_TEXT[name]
            if len(x)!=(2 if index is None else 1):
                raise Error(t,f'{name} expects '+('an i32 and a string literal' if index is None else 'a string literal'))
            if index is None:
                ty,index=self.expr(x[0]);self.need(x[0][1],ty,'i32')
            pointer=self.text_constant(t,x[-1],newline)
            value=self.result(f'call i32 @{symbol}(i32 {index}, ptr {pointer})')
            if boolean:return 'bool',self.result(f'icmp ne i32 {value}, 0')
            return 'i32',value
        ret,call=self.function_call(t,x)
        if ret=='unit':self.emit(call); return ret,''
        return ret,self.result(call)

    def text_constant(self,t,arg,newline=False):
        if arg[0]!='lit' or not arg[1].text.startswith('"'):
            raise Error(arg[1],'expected a string literal')
        try: data=json.loads(arg[1].text).encode('utf-8')
        except (ValueError,UnicodeError):raise Error(arg[1],'invalid UTF-8 string literal') from None
        if bytes([0]) in data:raise Error(t,'text cannot contain an embedded NUL; write binary bytes instead')
        if newline:data+=bytes([10])
        data+=bytes([0]); name='@.str.'+str(len(self.globals))
        literal=''.join(chr(92)+f'{b:02X}' for b in data)
        self.globals.append(f'{name} = private unnamed_addr constant [{len(data)} x i8] c"{literal}", align 1')
        return name

    def function_call(self,t,x,deferred=False):
        if t.text not in self.funcs: raise Error(t,'unknown function '+t.text)
        _,params,ret,_,mode=self.funcs[t.text]
        if mode=='extern':self.guard(t)
        if len(params)!=len(x):raise Error(t,f'expected {len(params)} arguments, found {len(x)}')
        if deferred and any(want in BORROWS for _,want in params):
            raise Error(t,'defer cannot retain borrowed arguments')
        args=[];acquired=[]
        try:
            for (_,want),a in zip(params,x):
                if want in BORROWS:
                    owner,v=self.acquire(a,want);acquired.append(id(owner))
                else:
                    ty,v=self.expr(a); self.need(a[1],ty,want)
                args.append(f'{self.llvm(want)} {v}')
        finally:
            for key in reversed(acquired):
                self.loans[key].pop()
                if not self.loans[key]:del self.loans[key]
        call=f'call {self.llvm(ret)} @{t.text}('+', '.join(args)+')'
        return ret,call

def test_cases(values):
    if not isinstance(values,list) or len(values)>32:raise ValueError('tests must be an array of at most 32 cases')
    seen=set()
    for case in values:
        if not isinstance(case,dict) or not {'name','args','exit','stdout'}<=set(case)<= {'name','args','exit','stdout','stderr'}:
            raise ValueError('test requires name, args, exit, stdout and optional stderr; no commands or hooks')
        name,args,status=case['name'],case['args'],case['exit']
        if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 _-]{0,63}',name) or name in seen:
            raise ValueError('invalid or duplicate test name')
        seen.add(name)
        if not isinstance(args,list) or len(args)>32 or any(not isinstance(x,str) or len(x)>4096 or '\0' in x for x in args):
            raise ValueError('test args must be a bounded array of strings without NUL')
        if type(status) is not int or not 0<=status<=255:raise ValueError('expected test exit must be in 0..255')
        if any(not isinstance(case.get(k,''),str) for k in ('stdout','stderr')):raise ValueError('test output must be UTF-8 strings')
        yield name,args,status,case['stdout'].encode('utf-8'),case.get('stderr','').encode('utf-8')


def capture_test(executable,args,root):
    proc=subprocess.Popen([str(executable),*args],cwd=root,stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
    deadline=time.monotonic()+5;out=[bytearray(),bytearray()]
    try:
        with selectors.DefaultSelector() as watch:
            watch.register(proc.stdout,selectors.EVENT_READ,0)
            watch.register(proc.stderr,selectors.EVENT_READ,1)
            while watch.get_map():
                remaining=deadline-time.monotonic()
                if remaining<=0:raise ValueError('timed out after 5 seconds')
                for key,_ in watch.select(remaining):
                    chunk=os.read(key.fd,4096)
                    if not chunk:watch.unregister(key.fileobj);continue
                    buf=out[key.data];buf.extend(chunk)
                    if len(buf)>65536:raise ValueError('output exceeds 64 KiB per stream')
        try:code=proc.wait(timeout=max(0,deadline-time.monotonic()))
        except subprocess.TimeoutExpired:raise ValueError('timed out after 5 seconds') from None
        return code,bytes(out[0]),bytes(out[1])
    except BaseException:
        try:os.killpg(proc.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        proc.wait()
        raise
    finally:
        proc.stdout.close();proc.stderr.close()


def run_project_tests(executable,cases,root):
    failures=0
    for name,args,code,stdout,stderr in cases:
        try:
            actual=capture_test(executable,args,root)
            expected=code,stdout,stderr
            if actual!=expected:
                notes=[f'{field}: expected {repr(want)[:300]}, got {repr(got)[:300]}' for field,want,got in zip(('exit','stdout','stderr'),expected,actual) if want!=got]
                raise ValueError('; '.join(notes))
            print('PASS '+name)
        except (OSError,ValueError) as err:
            failures+=1
            print(f'FAIL {name}: {err}')
    print(f'{len(cases)-failures}/{len(cases)} project tests passed')
    return int(bool(failures))


def host_triple():
    arch={'arm64':'aarch64','amd64':'x86_64'}.get(platform.machine(),platform.machine())
    if sys.platform.startswith('linux'):return arch+'-unknown-linux-gnu'
    return subprocess.check_output(['clang','-print-target-triple'],text=True).strip()


def regular_output(path):
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError('project output must be a regular non-symlink file')

def init_project(path,name,template):
    path=path.absolute()
    if name is None:name=path.name.lower()
    if not re.fullmatch(r'[a-z][a-z0-9_-]{0,62}',name):
        raise ValueError('invalid project name; use --name with letters, digits, hyphen or underscore')
    if not path.exists():path.mkdir(mode=0o755)
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    created=[]
    try:
        if os.listdir(fd):raise ValueError('project init requires a new or empty directory; nothing was overwritten')
        library=template=='library'
        entry='lib.mor' if library else 'main.mor'
        config={'version':1,'name':name,'package_version':'0.1.0','entry':entry}
        program='pub fn answer() -> i32 {\n    return 42;\n}\n' if library else 'export fn main() -> i32 {\n    return 0;\n}\n'
        if template=='starter':
            program=('import io "std:io";\n'
                     'export fn moraine_main(argc: i32) -> i32 {\n'
                     '    if argc != 1 {\n        return 2;\n    }\n'
                     '    if io.println("Moraine SDK ready") != 0 {\n        return 3;\n    }\n'
                     '    return 0;\n}\n')
            config['tests']=[{'name':'starter-output','args':[],'exit':0,'stdout':'Moraine SDK ready\n'}]
        for filename,content in (
            ('moraine.json',json.dumps(config,indent=2)+'\n'),(entry,program),
            ('README.md',f'# {name}\n\nRun `moraine project check --project .`.\n'),
        ):
            target=os.open(filename,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o644,dir_fd=fd)
            created.append(filename)
            with os.fdopen(target,'w',encoding='utf-8',newline='\n') as f:f.write(content)
    except BaseException:
        for filename in created:
            os.unlink(filename,dir_fd=fd)
        raise
    finally:os.close(fd)
    print(path)
    return 0


def project(argv):
    ap=argparse.ArgumentParser(prog='moraine project',description='Build an offline package project without network access or hooks.')
    ap.add_argument('action',choices=['init','lock','check','build','run','test'])
    ap.add_argument('--debug',action='store_true')
    ap.add_argument('--project',type=Path,default=Path('.'))
    ap.add_argument('--locked',action='store_true')
    ap.add_argument('--name')
    ap.add_argument('--template',choices=('app','library','starter'))
    ap.add_argument('--profile',choices=('hosted','user'),default='hosted')
    ap.add_argument('--target')
    split=argv.index('--') if '--' in argv else len(argv)
    args=ap.parse_args(argv[:split])
    passthrough=argv[split+1:]
    if (passthrough and args.action!='run') or (args.action in ('run','test') and args.target):
        ap.error('program arguments after -- are only for run; run/test always target this host')
    if (args.debug or args.target) and args.action in ('init','lock'):ap.error('init/lock do not accept --debug or --target')
    if args.debug and args.action=='check':ap.error('--debug only applies to building an artifact')
    if args.profile=='user' and (args.action not in ('check','build') or args.target or args.debug):
        ap.error('user profile supports check/build without --target or --debug')
    if args.locked and args.action in ('init','lock'):ap.error('--locked is for check/build/run/test')
    if args.action!='init' and (args.name or args.template):ap.error('--name and --template are init options')
    try:
        if args.action=='init':return init_project(args.project,args.name,args.template or 'app')
        root=args.project.resolve(strict=True)
        manifest=root/'moraine.json'
        from moraine_packages import read_json, resolve_project
        try:config=read_json(manifest)
        except ValueError as err:
            if str(err).startswith('duplicate JSON key:'):
                raise ValueError(str(err).replace('duplicate JSON key:', 'duplicate manifest key:', 1)) from None
            raise
        allowed={'version','name','entry','tests','package_version','dependencies'}
        if not isinstance(config,dict) or not {'version','name','entry'}<=set(config)<=allowed or type(config['version']) is not int or config['version']!=1:
            raise ValueError('expected version=1, name, entry, optional tests and local packages; no dependencies or scripts outside the declared vendor format')
        cases=list(test_cases(config.get('tests',[])))
        if args.action=='test' and not cases:raise ValueError('project has no test cases')
        name,entry=config['name'],config['entry']
        if not isinstance(name,str) or not re.fullmatch('[a-z][a-z0-9_-]{0,62}',name):raise ValueError('invalid manifest name')
        if not isinstance(entry,str) or not re.fullmatch(r'(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.mor',entry):
            raise ValueError('manifest entry must be a confined relative .mor path')
        source=root
        for piece in entry.split('/'):
            source=source/piece
            if source.is_symlink():raise ValueError('manifest entry may not contain a symbolic link')
        graph=resolve_project(manifest,config,args.locked)
        target=['--target',args.target] if args.target else []
        profile_args=['--profile','user'] if args.profile=='user' else []
        if args.action in ('check','lock'):
            result=main(['check',str(source),*target,*profile_args],package_graph=graph)
            if result:return result
            if args.action=='lock':
                graph.write_lock()
                print(root/'moraine.lock')
            return 0
        build=root/'.moraine'
        build.mkdir(mode=0o700,exist_ok=True)
        if build.is_symlink() or not build.is_dir():raise ValueError('project build directory must be a real directory')
        name+= '.morapp' if args.profile=='user' else ('-debug' if args.debug else '')
        output=build/name
        regular_output(output)
        symbols=Path(str(output)+'.debug')
        if args.debug:regular_output(symbols)
        with tempfile.TemporaryDirectory(prefix='.build-',dir=build) as temporary:
            stage=Path(temporary)/name
            if args.profile=='user':
                from moraine_bare import main as bare_main
                result=bare_main(['app-build',str(source),'-o',str(stage)],package_graph=graph)
            else:
                result=main(['build',str(source),'-o',str(stage),*target,*(['--debug'] if args.debug else [])],package_graph=graph)
            if result:return result
            staged_symbols=Path(str(stage)+'.debug')
            if staged_symbols.exists():os.replace(staged_symbols,symbols)
            os.replace(stage,output)
        if args.action=='build':
            print(output);return 0
        if args.action=='test':return run_project_tests(output,cases,root)
        status=subprocess.call([str(output),*passthrough])
        return 128-status if status<0 else status
    except (OSError,ValueError,UnicodeError) as err:
        print('moraine project: '+str(err),file=sys.stderr);return 1


PROFILES=('hosted','core','kernel','user')
USER_ABI={'user_call':(['u32','u32'],'u32'),'user_supervisor_read':([],'u32'),'user_cli':([],'unit')}

def check_profile(compiler,profile,abi=None):
    if profile is None:return
    if profile!='hosted' and compiler.heap:
        raise Error(compiler.heap_token,f'profile {profile} forbids heap allocation; use fixed storage')
    if profile=='kernel' and abi is None:
        from moraine_bare import KERNEL_ABI
        abi=KERNEL_ABI
    if profile=='user':abi=USER_ABI
    if profile=='core':abi={}
    for name,(token,params,ret,_,mode) in compiler.funcs.items():
        if mode!='extern':continue
        if profile=='hosted':
            if name.startswith(('platform_','user_')):
                raise Error(token,'hosted profile cannot use a kernel or user-app ABI symbol: '+name)
        elif abi.get(name)!=([t for _,t in params],ret):
            namespace={'core':'core','kernel':'freestanding','user':'ring3'}[profile]
            raise Error(token,f'unsupported {namespace} external ABI: '+name)

def sdk(argv):
    ap=argparse.ArgumentParser(prog='moraine sdk',description='Check or build explicit v1 target entries, without hooks or dependencies.')
    ap.add_argument('action',choices=('check','build'))
    ap.add_argument('manifest',type=Path)
    ap.add_argument('--profile',choices=PROFILES)
    ap.add_argument('-o','--output',type=Path)
    args=ap.parse_args(argv)
    if args.action=='build' and (not args.profile or not args.output):ap.error('build requires --profile and --output')
    if args.action=='check' and args.output:ap.error('check does not accept --output')
    try:
        manifest=args.manifest.absolute()
        fd=os.open(manifest,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):raise ValueError('manifest must be a regular file')
            blob=f.read(16385)
        if len(blob)>16384:raise ValueError('manifest exceeds 16 KiB')
        def unique(pairs):
            result={}
            for key,value in pairs:
                if key in result:raise ValueError('duplicate manifest key: '+key)
                result[key]=value
            return result
        config=json.loads(blob.decode('utf-8'),object_pairs_hook=unique)
        if not isinstance(config,dict) or set(config)!={'version','targets'} or type(config['version']) is not int or config['version']!=1:
            raise ValueError('expected SDK manifest version 1 and targets only')
        entries=config['targets']
        if not isinstance(entries,dict) or not entries or not set(entries)<=set(PROFILES):
            raise ValueError('targets must contain hosted, core, kernel or user entries')
        targets={}
        for profile,entry in entries.items():
            if not isinstance(entry,str) or not re.fullmatch(r'(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.mor',entry):
                raise ValueError(f'{profile} entry must be a confined relative .mor path')
            path=manifest.parent.resolve()
            for part in entry.split('/'):
                path/=part
                if path.is_symlink():raise ValueError(f'{profile} entry may not contain a symbolic link')
            if not path.is_file():raise ValueError(f'{profile} entry does not exist')
            targets[profile]=path
        if args.profile and args.profile not in targets:raise ValueError('profile not declared in manifest: '+args.profile)
        if args.action=='check':
            for profile in ([args.profile] if args.profile else sorted(targets)):
                result=main(['check',str(targets[profile]),'--profile',profile])
                if result:return result
                print(f'{profile}: ok')
            return 0
        regular_output(args.output)
        if args.output.resolve() in {manifest.resolve(),*targets.values()}:raise ValueError('output cannot overwrite the manifest or entries')
        entry=str(targets[args.profile]);out=str(args.output)
        if args.profile=='user':return main(['bare','app-build',entry,'-o',out])
        if args.profile=='kernel':return main(['bare','build','kernel-x86',entry,'-o',out])
        return main(['obj' if args.profile=='core' else 'build',entry,'-o',out,'--profile',args.profile])
    except (ValueError,OSError,UnicodeError) as err:
        print('moraine sdk: '+str(err),file=sys.stderr);return 1


def main(argv=None,package_graph=None):
    argv=sys.argv[1:] if argv is None else argv
    if argv and argv[0]=='release':
        from moraine_release import main as release
        return release(argv[1:])
    if argv and argv[0]=='doctor':
        from moraine_doctor import main as doctor
        return doctor(argv[1:])
    if argv and argv[0]=='fmt':
        from moraine_fmt import main as formatter
        return formatter(argv[1:])
    if argv and argv[0]=='sdk':return sdk(argv[1:])
    if argv and argv[0]=='project':return project(argv[1:])
    if argv and argv[0]=='bare':
        from moraine_bare import main as bare_main
        return bare_main(argv[1:])
    if argv and argv[0]=='lsp':
        if len(argv)!=1:
            print('Usage: moraine lsp',file=sys.stderr);return 2
        from moraine_lsp import serve
        return serve()
    ap=argparse.ArgumentParser(description=__doc__,epilog='Also: moraine project {check,build,run,test} moraine bare {build,check,boot,console}, and moraine lsp (stdio).')
    ap.add_argument('--version',action='version',version='Moraine '+VERSION)
    ap.add_argument('command',choices=['check','ir','build','obj','shared','header'])
    ap.add_argument('--debug',action='store_true',help='emit source-linked DWARF line tables')
    ap.add_argument('source',type=Path); ap.add_argument('-o', '--output',type=Path)
    ap.add_argument('--profile',choices=PROFILES); ap.add_argument('--target'); ap.add_argument('--link',action='append',default=[],type=Path,help='additional object/library for build or shared')
    args=ap.parse_args(argv)
    graph=Modules(args.source,profile=args.profile,package_graph=package_graph)
    try:
        if args.profile in ('core','kernel','user') and args.command in ('build','shared'):
            ap.error('use sdk build for this non-hosted profile, or emit an object')
        if args.profile in ('kernel','user') and args.target not in (None,'i386-unknown-none-elf'):
            ap.error('kernel/user profiles require i386-unknown-none-elf')
        target=args.target or ('i386-unknown-none-elf' if args.profile in ('kernel','user') else host_triple())
        if not re.fullmatch(r'[A-Za-z0-9_.-]+',target):ap.error('invalid target triple')
        if args.link and args.command not in ('build','shared'):ap.error('--link only works with build or shared')
        if args.debug and args.command in ('check','header'):ap.error('--debug only applies to ir, obj, build or shared')
        parsed=graph.parse(args.source)
        compiler=Compiler(parsed,target,DebugInfo(args.source.resolve(),graph.sources) if args.debug else None)
        module=compiler.compile()
        check_profile(compiler,args.profile)
        if graph.hosted and args.command=='shared':ap.error('std:io/std:fs/std:net are supported only by hosted executables, not shared libraries')
        if graph.hosted and args.command in ('check','build'):
            entry=compiler.funcs.get('moraine_main')
            if not entry or entry[4]!='export' or entry[2]!='i32' or [ty for _,ty in entry[1]]!=['i32']:
                ap.error('using std:io, std:fs or std:net requires export fn moraine_main(argc: i32) -> i32')
            if 'main' in compiler.funcs:ap.error('std:io/std:fs/std:net supply the native main; use moraine_main')
        if args.command=='check':return 0
        if args.output and args.output.resolve() in {args.source.resolve(), *(p.resolve() for p in args.link)}:ap.error('output cannot overwrite source or link input')
        if args.command in ('ir','header'):
            generated=compiler.header() if args.command=='header' else module
            if args.output:args.output.write_text(generated,encoding='utf-8')
            else:sys.stdout.write(generated)
            return 0
        darwin='-apple-' in target
        if args.command=='shared' and not (darwin or '-linux' in target):ap.error('shared supports Apple or Linux target triples')
        suffix={'obj':'.o','shared':'.dylib' if darwin else '.so'}.get(args.command,'')
        output=args.output or args.source.with_suffix(suffix)
        if output.resolve() in {args.source.resolve(), *(p.resolve() for p in args.link)}:ap.error('output cannot overwrite source or link input')
        llvm_library=os.environ.get('MORAINE_LLVM_LIBRARY')
        if llvm_library and (not sys.platform.startswith('linux') or (args.command!='obj' and target!=host_triple())):
            ap.error('MORAINE_LLVM_LIBRARY links only for the local Linux host (cross-target obj is allowed)')
        symbols=Path(str(output)+'.debug')
        debug_sidecar=args.debug and darwin and args.command!='obj'
        if debug_sidecar:
            regular_output(symbols)
            if symbols.resolve() in {args.source.resolve(),*(p.resolve() for p in args.link)}:
                ap.error('debug output cannot overwrite source or link input')
            if not shutil.which('dsymutil'):ap.error('dsymutil is required for linked macOS debug symbols')
        with tempfile.TemporaryDirectory(prefix='moraine-') as d:
            llvm=Path(d)/'module.ll'; llvm.write_text(module,encoding='utf-8')
            debug_flags=['-g','-O0','-fno-omit-frame-pointer'] if args.debug else []
            if llvm_library:
                from moraine_llvm import emit_object
                obj=output if args.command=='obj' else Path(d)/'module.o'
                emit_object(llvm_library,llvm,obj,target,pic=(args.command!='obj'),debug=args.debug)
                if args.command=='obj':return 0
                native=[os.environ.get('CC','cc')]
            else:
                native=['clang','-target',target]
                if args.command=='obj':
                    return subprocess.call([*native,*debug_flags,'-ffreestanding','-c',str(llvm),'-o',str(output.resolve())])
                obj=llvm
                if debug_sidecar:
                    obj=Path(d)/'module.o'
                    subprocess.run([*native,*debug_flags,*(['-fPIC'] if args.command=='shared' else []),'-c',str(llvm),'-o',str(obj)],check=True)
            flags=[]; trailing=[str(STDLIB/'host.c')] if graph.hosted else []
            if args.command=='shared':
                exports=[name for name,(_,_,_,_,mode) in compiler.funcs.items() if mode=='export']
                if not exports:ap.error('shared requires at least one export fn')
                flags=['-fPIC','-nostdlib']
                if darwin:
                    export_file=Path(d)/'exports.txt'
                    export_file.write_text(''.join('_'+name+'\n' for name in exports),encoding='utf-8')
                    trailing=['-lSystem']
                    flags+=['-Xlinker','-exported_symbols_list','-Xlinker',str(export_file)]
                    flags+=['-dynamiclib','-Xlinker','-install_name','-Xlinker','@rpath/'+output.name,'-Xlinker','-undefined','-Xlinker','error']
                else:
                    export_file=Path(d)/'exports.map'
                    export_file.write_text('{ global: '+'; '.join(exports)+'; local: *; };\n',encoding='utf-8')
                    flags+=['-Xlinker','--version-script','-Xlinker',str(export_file)]
                    flags+=['-shared','-Xlinker','-soname','-Xlinker',output.name,'-Xlinker','--no-undefined']
            if graph.hosted and debug_sidecar:
                host_obj=Path(d)/'host.o'
                subprocess.run([*native,*debug_flags,'-c',str(STDLIB/'host.c'),'-o',str(host_obj)],check=True)
                trailing=[str(host_obj)]
            result=subprocess.call([*native,*debug_flags,*flags,str(obj),*[str(x.resolve()) for x in args.link],*trailing,'-o',str(output.resolve())])
            if result==0 and debug_sidecar:
                subprocess.run(['dsymutil','--flat',str(output.resolve()),'-o',str(symbols.resolve())],check=True)
            return result
    except Error as err:
        origin=err.token.origin or args.source.resolve()
        source=graph.sources.get(origin,'')
        start=source.rfind('\n',0,err.token.pos)+1; line=source.count('\n',0,err.token.pos)+1
        col=err.token.pos-start
        text=source[start:].split('\n',1)[0]
        span=min(max(1,len(err.token.text)),max(1,len(text)-col))
        print(f'{origin}:{line}:{col+1}: error: {err.message}\n{text}\n'+''.join('\t' if c=='\t' else ' ' for c in text[:col])+'^'+'~'*(span-1),file=sys.stderr)
        return 1
    except RecursionError:
        print(f'{args.source}: error: syntax is nested too deeply',file=sys.stderr)
        return 1
    except (OSError,ValueError,RuntimeError,UnicodeError,subprocess.CalledProcessError) as err:
        print(f'moraine: {err}',file=sys.stderr); return 1

if __name__=='__main__':
    sys.exit(main())
