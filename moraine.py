#!/usr/bin/env python3
"""Moraine: typed systems language compiled directly to LLVM IR."""
import argparse
import decimal
import itertools
import struct
import json
import os
import platform
import selectors
import shutil
import shlex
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

LEX = re.compile(r'\s+|//[^\n]*|"(?:[^"\\\n]|\\.)*"|[0-9]+\.[0-9]+(?:[eE][+-]?[0-9]+)?(?:f32|f64)?|[0-9]+(?:[iu](?:8|16|32|64))?|[A-Za-z_][A-Za-z_0-9]*|->|==|!=|<=|>=|&&|\|\||[(){}\[\].:,;=+*/%<>!-]')
INTEGERS = {s+str(n): n for s in 'iu' for n in (8,16,32,64)}
FLOATS = {'f32': 32, 'f64': 64}
NUMBERS = frozenset(INTEGERS)|frozenset(FLOATS)
TYPES = {t:'i'+str(n) for t,n in INTEGERS.items()} | {'bool':'i1','ptr':'ptr','unit':'void','f32':'float','f64':'double'}
VECTOR_TYPES = tuple(INTEGERS)
TEXT_VECTOR = 'vec_string_utf8'
VECTOR_OWNERS = frozenset('vec_'+item for item in VECTOR_TYPES)|{TEXT_VECTOR}
OWNER_KINDS = VECTOR_OWNERS | frozenset(('alloc_u8','string_utf8','map_u32_u32','map_utf8_u32'))
BORROWS = tuple(f'borrow{" mut" if mut else ""}[{item}]' for item in VECTOR_TYPES for mut in (False,True))
def borrow_type(item,mutable):return f'borrow{" mut" if mutable else ""}[{item}]'
def record_borrow(typ):return typ[7:] if typ not in BORROWS and typ.startswith('borrow ') and not container_view(typ) else None
def container_view(typ):return typ.startswith(('borrow:', 'borrow mut:'))
def borrowed_type(typ):return container_view(typ) or typ in BORROWS or record_borrow(typ) is not None
OUTCOME = 'outcome'
# These leaf descriptors all own one allocation, and share stack unpack,
# exact element type and deterministic free semantics. Maps/fixed allocations
# remain outside the affine result family until separately verified.
CONTAINER_RESULTS = frozenset(prefix+'_'+item for prefix in ('box','priority') for item in VECTOR_TYPES)
RESULT_OWNER_KINDS = VECTOR_OWNERS|CONTAINER_RESULTS|{'string_utf8'}
def constructor_type(name):
    parts=name.split('$result$',1)
    if len(parts)!=2 or parts[0] not in ('ok','err'):return None
    typ='outcome<'+parts[1].replace('$',',')+'>'
    return typ if outcome_types(typ) else None
def outcome_types(typ):
    if typ==OUTCOME:return ('i32','i32')
    if not isinstance(typ,str):return None
    nominal=r'[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)?'
    match=re.fullmatch(r'outcome<('+nominal+'),('+nominal+r')>',typ)
    return match.groups() if match else None
GENERIC_DOMAINS = {'integer': tuple(sorted(INTEGERS)), 'float': tuple(sorted(FLOATS)), 'number': tuple(sorted(NUMBERS))}

def scalar_payload(typ, generic=()):
    return typ in NUMBERS or typ=='bool' or typ in generic

def record_value(typ):
    return typ in INTEGERS or typ=='bool'

def nominal_candidate(typ,generic=()):
    # A syntactic candidate, not a validated declaration.
    return not scalar_payload(typ,generic) and all(piece not in RESERVED for piece in typ.split('.'))

def possible_owned_outcome(typ,generic=()):
    parts=outcome_types(typ)
    return bool(parts and (parts[1]=='u8' or nominal_candidate(parts[1],generic)) and
                (parts[0] in RESULT_OWNER_KINDS or nominal_candidate(parts[0],generic)))

STDLIB = Path(__file__).resolve().parent/'stdlib'
STD_MODULES = {'std:vector':STDLIB/'vector.mor','std:ws':STDLIB/'ws.mor','std:core':STDLIB/'core.mor','std:io':STDLIB/'io.mor','std:stats':STDLIB/'stats.mor','std:text':STDLIB/'text.mor','std:fs':STDLIB/'fs.mor','std:net':STDLIB/'net.mor','std:http':STDLIB/'http.mor','std:httpclient':STDLIB/'httpclient.mor','std:utf8':STDLIB/'utf8.mor','std:json':STDLIB/'json.mor','std:jsonwrite':STDLIB/'jsonwrite.mor','std:cli':STDLIB/'cli.mor','std:path':STDLIB/'path.mor','std:time':STDLIB/'time.mor','std:sqlite':STDLIB/'sqlite.mor','std:mysql':STDLIB/'mysql.mor','std:desktop':STDLIB/'desktop.mor','std:desktoptext':STDLIB/'desktoptext.mor','std:bytes':STDLIB/'bytes.mor','std:checksum':STDLIB/'checksum.mor','std:hash':STDLIB/'hash.mor'}
# Literal-only hosted calls never expose a C pointer as a Moraine value.
HOST_TEXT = {
    'print': ('moraine_os_text', '1', False, False),
    'println': ('moraine_os_text', '1', True, False),
    'eprintln': ('moraine_os_text', '2', True, False),
    'write_text': ('moraine_os_text', None, False, False),
    'arg_is': ('moraine_os_arg_equal', None, False, True),
}
CHANNELS={'task_cancel':1,'task_cancelled':0,'channel_cancel':1,'channel_timeout':2,'channel_wait':1,'channel_open':1,'channel_send':2,'channel_receive':1,'channel_close':1,'channel_drop':1}
BUILTINS = set(CHANNELS) | {'to_f32','to_f64','to_i32','to_u32','cstr','argv_at','null_ptr','slice','len','widen_u32','widen_u64','narrow_u32','narrow_u8','widen_i32','unsafe_view_i16','ptr_aligned_i16','buffer_ok','vec_u8','vec_i32','vec_u32','map_u32_u32','map_utf8_u32','map_put','map_get','map_remove','map_clear','map_next','map_key','set_insert','string_utf8','str_append','str_append_slice','str_scalars','str_clear','vec_contains','vec_remove_at','map_contains','box_get','box_set','box_take','heap_push','heap_take','heap_peek','vec_push','vec_pop','vec_take','textvec_push_move','textvec_pop_move','textvec_at_len','textvec_copy_at','textvec_replace_move','textvec_payload_capacity','vec_reserve','vec_clear','vec_capacity','parallel2','parallel_map','parallel_until','parallel_pipe','task_schedule','task_start','task_submit','task_first','task_second','ok','err'}
BUILTINS |= VECTOR_OWNERS | CONTAINER_RESULTS
RESERVED = {'fn','extern','export','let','var','if','else','while','break','continue','return','unsafe','true','false','struct','enum','import','pub','defer','using','move','alloc_u8','borrow','mut','match','try',OUTCOME} | set(TYPES) | BUILTINS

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
    vector: bool = False
    item: str = 'u8'
    text: bool = False
    mapping: bool = False
    textmap: bool = False
    special: str = ""
    view_mode: str = ''

@dataclass
class OwnedRecord:
    members: dict
    state: str = 'live'
    kind: str = ''

@dataclass
class BorrowRecord:
    members: dict
    kind: str

@dataclass
class OwnedOutcome:
    value: str
    kind: str
    state: str = 'live'

@dataclass
class Borrow:
    pointer: str
    length: str
    mutable: bool
    item: str = 'u8'

class Error(Exception):
    def __init__(self, token, message):
        self.token, self.message = token, message

class Parser:
    def __init__(self, source, origin=None):
        self.tokens=[]; self.i=0; self.generic={}; self.generic_instances=0;self.generic_work=0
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
    def vector_element(self,t):
        if t.text!='string_utf8' and t.text not in VECTOR_TYPES and self.generic.get(t.text)!='integer':
            raise Error(t,'vector element must be a fixed-width integer or integer-domain type parameter')
        return t.text
    def vector_kind(self,t):
        self.need('<');item=self.take();self.need('>')
        return 'vec_'+self.vector_element(item)
    def container_kind(self,t):
        self.need('<');item=self.take();self.need('>')
        if item.text not in INTEGERS and self.generic.get(item.text)!='integer':
            raise Error(item,'expected fixed-width integer or integer-domain type parameter')
        return t.text+'_'+item.text
    def typ(self, unit=False):
        if self.accept('borrow'):
            mutable=bool(self.accept('mut'))
            if self.accept('['):
                item=self.take();self.need(']')
                if item.text not in VECTOR_TYPES and self.generic.get(item.text)!='integer':raise Error(item,'borrow elements must be fixed-width integers or integer-domain type parameter')
                return borrow_type(item.text,mutable)
            if self.peek().text in ('box','priority') and self.tokens[self.i+1].text=='<':
                return ('borrow mut:' if mutable else 'borrow:')+self.container_kind(self.take())
            if mutable:raise Error(self.peek(),'mutable owned record borrowing is not supported')
            name=self.name().text
            if self.accept('.'):name+='.'+self.name().text
            return 'borrow '+name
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
        if t.text in ('box','priority') and self.peek().text=='<':return self.container_kind(t)
        if t.text=='vec' and self.peek().text=='<':return self.vector_kind(t)
        if t.text=='option' and self.accept('<'):
            item=self.take();self.need('>')
            if not scalar_payload(item.text,self.generic):
                raise Error(item,'option requires a scalar payload')
            return 'outcome<'+item.text+',u8>'
        if t.text==OUTCOME and self.accept('<'):
            return self.result_type(t,self.take())
        if not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*',t.text) or (t.text=='unit' and not unit): raise Error(t,'expected a value type' if not unit else 'unknown type')
        return t.text+'.'+self.name().text if self.accept('.') else t.text
    def result_type(self,t,good):
        spelling=good.text
        if self.peek().text=='<':
            if good.text=='vec':spelling=self.vector_kind(good)
            elif good.text in ('box','priority'):spelling=self.container_kind(good)
        if self.accept('.'): spelling+='.'+self.name().text
        self.need(',');bad=self.take();error=bad.text
        if self.accept('.'):error+='.'+self.name().text
        self.need('>')
        typ=f'outcome<{spelling},{error}>'
        if not (possible_owned_outcome(typ,self.generic) or
                scalar_payload(spelling,self.generic) and
                (scalar_payload(error,self.generic) or nominal_candidate(error,self.generic))):
            raise Error(t,'typed outcome payloads must be scalar integer/float/bool types or a supported owned payload and u8 or non-owning enum error')
        return typ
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
    def file(self,resolve_trait=None,*,syntax_only=False):
        self.public_traits={}
        self.trait_locations={}
        out=[]; structs=[]; imports=[]; enums=[]; owned_records=[]; declarations=set(); generic_count=0; traits={}
        while self.peek().text:
            if self.accept('import'):
                alias=self.name(); source=self.take()
                if not source.text.startswith('"'):raise Error(source,'expected a quoted module path')
                self.need(';'); imports.append((alias,source)); continue
            # Closed numeric traits lower to direct calls in each specialization.
            exported_trait=self.peek().text=='pub' and self.tokens[self.i+1].text=='trait'
            if exported_trait:self.take()
            if self.accept('trait'):
                trait=self.name()
                if trait.text in declarations or trait.text in GENERIC_DOMAINS:
                    raise Error(trait,'duplicate trait or reserved domain')
                declarations.add(trait.text)
                self.need('{')
                methods={};locations={}
                while self.accept('fn'):
                    method=self.name()
                    if method.text in methods:raise Error(method,'duplicate trait method')
                    self.need('(');self.name();self.need(':');self.need('Self');self.need(')')
                    self.need('->');result=self.take()
                    if result.text not in NUMBERS and result.text not in ('bool','Self'):
                        raise Error(result,'trait result must be numeric, bool or Self')
                    self.need(';')
                    methods[method.text]=result.text
                    locations[method.text]=method
                if not methods:raise Error(trait,'trait requires at least one method')
                impls={}
                while self.accept('impl'):
                    concrete=self.take()
                    if concrete.text not in NUMBERS or concrete.text in impls:
                        raise Error(concrete,'expected a unique numeric trait implementation')
                    targets={}
                    if self.accept('='):
                        if len(methods)!=1:raise Error(concrete,'multiple trait methods require named implementations')
                        targets[next(iter(methods))]=self.name();self.need(';')
                    else:
                        self.need('{')
                        while not self.accept('}'):
                            member=self.name()
                            if member.text not in methods:raise Error(member,'unknown trait method '+member.text)
                            if member.text in targets:raise Error(member,'duplicate method implementation')
                            self.need('=');targets[member.text]=self.name();self.need(';')
                        missing=methods.keys()-targets.keys()
                        if missing:raise Error(concrete,'missing trait methods: '+', '.join(sorted(missing)))
                    impls[concrete.text]=targets
                self.need('}')
                if not impls:raise Error(trait,'trait requires implementations')
                traits[trait.text]=(methods,impls)
                if exported_trait:
                    self.public_traits[trait.text]=traits[trait.text]
                    self.trait_locations[trait.text]=(trait,locations)
                continue
            public_owned=self.peek().text=='pub' and self.tokens[self.i+1].text=='owned'
            if public_owned:self.take()
            if self.accept('owned'):
                self.need('struct');ident=self.name()
                if ident.text in declarations:raise Error(ident,'duplicate declaration')
                declarations.add(ident.text);self.need('{');fields=[]
                while not self.accept('}'):
                    field=self.name();self.need(':');kind=self.take()
                    spelling=self.vector_kind(kind) if kind.text=='vec' and self.peek().text=='<' else kind.text
                    if self.accept('.'): spelling+='.'+self.name().text
                    if spelling not in OWNER_KINDS and not record_value(spelling) and not nominal_candidate(spelling):raise Error(kind,'owned struct fields require a supported leaf owner or named owned struct')
                    if any(f.text==field.text for f,_ in fields):raise Error(field,'duplicate owned struct field')
                    fields.append((field,spelling))
                    if len(fields)>16:raise Error(field,'owned struct supports at most 16 fields')
                    if not self.accept(','):
                        self.need('}');break
                if not fields:raise Error(ident,'owned struct requires at least one field')
                owned_records.append((ident,fields,public_owned));continue
            public_enum=self.peek().text=='pub' and self.tokens[self.i+1].text=='enum'
            if public_enum:self.take()
            if self.accept('enum'):
                ident=self.name()
                if ident.text in declarations:raise Error(ident,'duplicate declaration')
                declarations.add(ident.text);self.need('{');variants=[]
                while not self.accept('}'):
                    variant=self.name()
                    if any(v.text==variant.text for v,_ in variants):raise Error(variant,'duplicate enum variant')
                    payload=None
                    if self.accept('('):
                        child=self.take()
                        if child.text not in INTEGERS and child.text!='bool':raise Error(child,'enum payload must be one fixed-width integer or bool')
                        payload=child.text;self.need(')')
                    variants.append((variant,payload))
                    if len(variants)>256:raise Error(variant,'enum supports at most 256 variants')
                    if not self.accept(','):
                        self.need('}');break
                if not variants:raise Error(ident,'enum must have at least one variant')
                enums.append((ident,variants,public_enum));continue
            if self.accept('struct'):
                ident=self.name()
                if ident.text in declarations:raise Error(ident,'duplicate function or struct name')
                declarations.add(ident.text); self.need('{'); fields=[]
                while not self.accept('}'):
                    fields.append(self.param())
                    if not self.accept(','):
                        self.need('}'); break
                structs.append((ident,fields)); continue
            mode=(self.accept('extern') or self.accept('export') or self.accept('pub'))
            if mode and mode.text=='extern': self.need('"C"')
            self.need('fn')
            n=self.name()
            if n.text in declarations:raise Error(n,'duplicate function or struct name')
            declarations.add(n.text)
            generic={}
            if self.accept('<'):
                if mode and mode.text in ('export','extern'):raise Error(n,'generic functions cannot cross the C ABI')
                while True:
                    param=self.name()
                    if not re.fullmatch(r'[A-Z][A-Za-z0-9]{0,31}',param.text):
                        raise Error(param,'generic type parameter must begin with capital ASCII letter')
                    if param.text in generic:raise Error(param,'duplicate generic type parameter')
                    domain='integer'
                    if self.accept(':'):
                        domain_token=self.take();domain=domain_token.text
                        if self.accept('.'):
                            member=self.name()
                            domain+='.'+member.text
                            if syntax_only:
                                # Preserve generic syntax without reading other files during formatting.
                                domain='integer'
                            elif domain not in traits:
                                if not resolve_trait:raise Error(member,'imported traits require module resolution')
                                traits[domain]=resolve_trait(imports,domain_token,member)
                        if domain not in GENERIC_DOMAINS and domain not in traits:raise Error(domain_token,'generic type domain must be integer, float, number or a declared trait')
                    generic[param.text]=domain
                    if len(generic)>2:raise Error(param,'at most two generic type parameters are supported')
                    if self.accept('>'):break
                    self.need(',')
                generic_count+=1
                if generic_count>32:raise Error(n,'too many generic declarations in module')
            self.generic=generic
            first=self.i
            args=self.args(self.param)
            self.need('->'); ret=self.typ(True)
            if mode and mode.text=='extern':
                self.need(';'); body=None
            else: body=self.block()
            if generic:
                used=set()
                for ty in [ret]+[ty for _,ty in args]:
                    payloads=outcome_types(ty)
                    if payloads and ty!=OUTCOME and all(scalar_payload(x,generic) for x in payloads):
                        used.update(x for x in payloads if x in generic)
                    elif payloads and payloads[0].startswith(('vec_','box_','priority_')) and payloads[1]=='u8':
                        item=payloads[0].split('_',1)[1]
                        if generic.get(item)!='integer':raise Error(n,'generic container result requires an integer-domain type parameter')
                        used.add(item)
                    elif re.fullmatch(r'borrow(?: mut)?\[([A-Za-z_][A-Za-z_0-9]*)\]',ty):
                        elem=ty.split('[',1)[1][:-1]
                        if elem in generic:used.add(elem)
                    elif container_view(ty):
                        item=ty.split('_',1)[1]
                        if item in generic:used.add(item)
                    elif ty in generic:used.add(ty)
                    elif ty not in NUMBERS and ty not in ('bool','unit'):
                        raise Error(n,'generic signatures support only type parameters and scalar integer/float/bool types')
                if set(generic)!=used:
                    raise Error(n,'generic function must use every type parameter in its signature: '+', '.join(k for k in generic if k not in used))
                domains=[tuple(traits[d][1]) if d in traits else GENERIC_DOMAINS[d] for d in generic.values()]
                count=1
                for domain in domains:count*=len(domain)
                self.generic_instances+=count;self.generic_work+=count*(self.i-first)
                if self.generic_instances>512:raise Error(n,'generic specialization limit exceeded (512 instances)')
                if self.generic_work>250000:raise Error(n,'generic expansion work limit exceeded (250000 specialized tokens per module)')
                for concrete in itertools.product(*domains):
                    mapping=dict(zip(generic,concrete))
                    def substitute_type(ty):
                        if container_view(ty):return ty.split(':')[0]+':'+substitute_type(ty.split(':')[1])
                        if ty.startswith(('vec_','box_','priority_')):
                            prefix,item=ty.split('_',1)
                            return prefix+'_'+mapping.get(item,item)
                        b=re.fullmatch(r'(borrow(?: mut)?\[)([A-Za-z_][A-Za-z_0-9]*)(\])',ty)
                        if b:return b[1]+mapping.get(b[2],b[2])+b[3]
                        return mapping.get(ty,ty)
                    def substitute(value):
                        if isinstance(value,Token):
                            text=value.text
                            base,sep,member=text.partition('.')
                            if sep and generic.get(base) in traits:
                                methods,impls=traits[generic[base]]
                                if member not in methods:raise Error(value,'unknown trait method '+member)
                                text=impls[mapping[base]][member].text
                                if '.' in generic[base]:text=generic[base].split('.')[0]+'.'+text
                            if '$g$' in text:
                                base,types=text.split('$g$',1)
                                text=base+'$g$'+'$'.join(mapping.get(x,x) for x in types.split('$'))
                            if '$result$' in text:text='$'.join(substitute_type(x) for x in text.split('$'))
                            elif text.startswith(('$vec$','$priority$','$box$')):
                                _,prefix,item=text.split('$')
                                text=prefix+'_'+mapping[item]
                            return Token(text,value.pos,value.origin)
                        if isinstance(value,tuple):return tuple(substitute(v) for v in value)
                        if isinstance(value,list):return [substitute(v) for v in value]
                        if isinstance(value,str):
                            types=outcome_types(value)
                            if types and value!=OUTCOME:return 'outcome<'+','.join(substitute_type(t) for t in types)+'>'
                            return substitute_type(value)
                        return value
                    name=Token(n.text+'$g$'+'$'.join(concrete),n.pos,n.origin)
                    out.append((name,substitute(args),substitute(ret),substitute(body),mode.text if mode else ''))
            else:out.append((n,args,ret,body,mode.text if mode else ''))
            self.generic={}
        if traits:
            signatures={n.text:([ty for _,ty in args],ret) for n,args,ret,body,mode in out if body is not None}
            public={n.text for n,_,_,_,mode in out if mode=='pub'}
            for trait_name,(methods,impls) in traits.items():
                if '.' in trait_name:continue  # already verified by the defining module
                for ty,targets in impls.items():
                    for member,target in targets.items():
                        if trait_name in self.public_traits and target.text not in public:
                            raise Error(target,'public trait requires public implementation functions')
                        result=methods[member]
                        expected=([ty],ty if result=='Self' else result)
                        if signatures.get(target.text)!=expected:
                            raise Error(target,'trait implementation signature mismatch for '+ty+'.'+member)
        return out,structs,imports,enums,owned_records
    def block(self):
        self.need('{'); body=[]
        while not self.accept('}'): body.append(self.stmt())
        return body
    def initializer(self):
        if self.peek().text=='try':
            t=self.take();return ('try',t,self.expr())
        return self.expr()
    def stmt(self):
        t=self.peek()
        if t.text in ('let','var'):
            self.take(); n=self.name(); self.need(':'); typ=self.typ(); self.need('='); e=self.initializer(); self.need(';')
            return t,(n,typ,e)
        if self.accept('using'):
            n=self.name();annotation=None
            if self.accept(':'):
                annotation=self.typ()
            self.need('=')
            if self.peek().text=='try':payload=(False,self.initializer())
            elif self.accept('move'):payload=(True,self.name())
            else:
                marker=self.take() if self.peek().text in OWNER_KINDS-{'alloc_u8'} else None
                if self.peek().text in ('priority','box') and [v.text for v in self.tokens[self.i+1:self.i+4]]==[':',':','<'] and [v.text for v in self.tokens[self.i+5:self.i+8]]==['>','(',')']:
                    ctor=self.take();self.need(':');self.need(':')
                    kind=self.container_kind(ctor)
                    item=kind.split('_',1)[1]
                    marker=Token('$'+ctor.text+'$'+item if item in self.generic else kind,ctor.pos,ctor.origin)
                elif self.peek().text=='vec' and [token.text for token in self.tokens[self.i+1:self.i+8]][:3]==[':',':','<'] and [token.text for token in self.tokens[self.i+5:self.i+8]]==['>','(',')']:
                    tvec=self.take();self.need(':');self.need(':');kind=self.vector_kind(tvec);marker=Token('$vec$'+kind[4:] if kind[4:] in self.generic else kind,tvec.pos,tvec.origin)
                if marker:
                    self.need('(');self.need(')');payload=(False,('vec',marker,None))
                elif self.accept('alloc_u8'):
                    self.need('(');size=self.expr();payload=(False,('allocation',size[1],size));self.need(')')
                else:
                    call=self.expr()
                    if call[0]!='call':raise Error(call[1],'expected owned struct constructor or owner-returning call')
                    payload=(False,call)
            if annotation and not possible_owned_outcome(annotation,self.generic) and (payload[0] or payload[1][0]!='try') and not (annotation.startswith('vec_') and not payload[0] and payload[1][0]=='vec'):
                raise Error(n,'explicit using type currently supports owned outcomes or try success only')
            self.need(';');return t,(n,payload if annotation is None else (False,('typed-owner',n,(annotation,payload))))
        if t.text=='free' and re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*',self.tokens[self.i+1].text):
            self.take();name=self.name();self.need(';');return t,name
        if self.accept('defer'):
            e=self.expr(); self.need(';'); return t,e
        if t.text in ('break','continue'):
            self.take();self.need(';');return t,None
        if self.accept('return'):
            e=None if self.peek().text==';' else self.expr()
            self.need(';'); return t,e
        if self.accept('match'):
            value=self.expr();self.need('{')
            if self.peek().text=='ok':
                self.need('ok');self.need('(');ok=self.name();self.need(')');yes=self.block()
                self.need('err');self.need('(');err=self.name();self.need(')');no=self.block()
                self.need('}');return t,(value,ok,yes,err,no)
            arms=[]
            while not self.accept('}'):
                pattern=self.expr()
                if pattern[0]!='enum':raise Error(pattern[1],'enum match requires a qualified variant pattern')
                _,binders=pattern[2]
                if binders is not None and (len(binders)!=1 or binders[0][0]!='name' or binders[0][1].text in RESERVED):
                    raise Error(pattern[1],'enum match payload pattern requires one binding name')
                arms.append((pattern,self.block()))
                if len(arms)>256:raise Error(pattern[1],'too many enum match arms')
            return Token('enum-match',t.pos,t.origin),(value,arms)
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
            if e[0] not in ('index','field'):raise Error(e[1],'expected an indexed owned buffer assignment or owned scalar field')
            value=self.expr();self.need(';')
            return Token(e[0]+'=',e[1].pos,e[1].origin),(e,value)
        self.need(';')
        return Token('expr',t.pos,t.origin),e
    def call_name(self,token):
        if self.accept(':'):
            self.need(':');self.need('<')
            typ=self.take()
            if token.text in ('ok','err'):
                result=self.result_type(token,typ)
                if self.peek().text!='(':raise Error(token,'typed outcome constructor requires a call')
                return Token(token.text+'$result$'+'$'.join(outcome_types(result)),token.pos,token.origin)
            types=[typ]
            while self.accept(','):
                types.append(self.take())
                if len(types)>2:raise Error(types[-1],'at most two generic type arguments are supported')
            for item in types:
                if item.text not in NUMBERS and item.text not in self.generic:
                    raise Error(item,'generic type argument must be a fixed-width integer or f32/f64 or an in-scope type parameter')
            self.need('>')
            if self.peek().text!='(':raise Error(token,'explicit generic arguments require a function call')
            return Token(token.text+'$g$'+'$'.join(item.text for item in types),token.pos,token.origin)
        return token
    PRECEDENCE={'||':1,'&&':2,'==':3,'!=':3,'<':4,'>':4,'<=':4,'>=':4,'+':5,'-':5,'*':6,'/':6,'%':6}
    def expr(self, min_prec=1):
        t=self.take()
        if t.text=='try':raise Error(t,'try is allowed only as the complete initializer of let, var or using')
        if t.text=='move':
            e=('move',t,self.name())
        elif t.text=='borrow':
            mutable=bool(self.accept('mut'))
            name=self.name()
            while self.accept('.'):
                field=self.name();name=Token(name.text+'.'+field.text,name.pos,name.origin)
            e=('borrow',t,(name,mutable))
        elif t.text in ('-','!'):
            e=('unary',t,self.expr(7))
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
            following=[v.text for v in self.tokens[self.i:self.i+5]]
            direct=len(following)>=3 and following[:2]==[':',':'] and following[2]!='<'
            imported=len(following)>=5 and following[0]=='.' and following[2:4]==[':',':'] and following[4]!='<'
            if t.text in ('some','none') and following[:3]==[':',':','<']:
                self.need(':');self.need(':');self.need('<');item=self.take();self.need('>')
                if not scalar_payload(item.text,self.generic):
                    raise Error(item,'option requires a scalar payload')
                args=self.args(self.expr)
                present=t.text=='some'
                if len(args)!=int(present):raise Error(t,'some expects one value and none expects no value')
                if not present:args=[('lit',Token('1u8',t.pos,t.origin),None)]
                name=('ok' if present else 'err')+'$result$'+item.text+'$u8'
                e=('call',Token(name,t.pos,t.origin),args)
            elif direct or imported:
                if imported:
                    self.need('.');member=self.name();t=Token(t.text+'.'+member.text,t.pos,t.origin)
                self.need(':');self.need(':');variant=self.name()
                payload=self.args(self.expr) if self.peek().text=='(' else None
                e=('enum',variant,(t,payload))
            else:
                if self.peek().text==':' and self.tokens[self.i+1].text==':':t=self.call_name(t)
                e=('call',t,self.args(self.expr)) if self.peek().text=='(' else ('name',t,None)
        else: raise Error(t,'expected an expression')
        while self.peek().text in ('[','.'):
            if self.accept('['):
                index=self.expr();self.need(']')
                e=('index',index[1],(e,index))
            else:
                self.need('.');field=self.name()
                if self.peek().text in ('(',':') and e[0]=='name':
                    target=self.call_name(Token(e[1].text+'.'+field.text,e[1].pos,field.origin))
                    e=('call',target,self.args(self.expr))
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
        self.enum_exports={}
        self.trait_exports={}
        self.enum_records=[]
        self.owned_records=[]
        self.pending=[]
        self.sources={}
        self.total=0
        self.generic_instances=0;self.generic_work=0
        self.hosted=False
        self.http_formatter=None
        self.profile=profile

    def import_path(self,owner,t):
        try:value=json.loads(t.text)
        except ValueError:raise Error(t,'invalid module path') from None
        if value in STD_MODULES:
            if value in ('std:ws','std:io','std:fs','std:net','std:http','std:cli','std:time','std:sqlite','std:httpclient','std:mysql','std:desktop','std:desktoptext'):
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
        if sys.platform=='win32':
            # Windows lacks the POSIX directory-fd API. Only the explicit,
            # standalone core entry may be read, never an imported path.
            if self.profile!='core' or bundled or len(self.pending)!=1 or path!=self.pending[0]:
                raise OSError('Windows preview accepts only a standalone core entry')
            if not stat.S_ISREG(path.lstat().st_mode):
                raise OSError('core entry must be a regular file')
            with path.open('rb') as source:
                return source.read(1048577)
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
        parser=Parser(text,path)
        def resolve_trait(imports,alias,member):
            where=next((source for key,source in imports if key.text==alias.text),None)
            if where is None:raise Error(alias,'import the trait module before its use')
            dest=self.import_path(path,where)
            self.load(dest,where)
            definition=self.trait_exports[dest].get(member.text)
            if definition is None:raise Error(member,'module trait is private or missing')
            return definition
        funcs,structs,imports,enums,owned_records=parser.file(resolve_trait)
        # Bind only an explicit, statically typed entry function. Dependencies
        # cannot install a formatter or opt another project into their policy.
        if edge is None:
            for name,params,result,body,mode in funcs:
                if name.text=="moraine_http_response":
                    if mode or body is None or [t for _,t in params]!=["i32","borrow[u8]"] or result!="outcome<string_utf8,u8>":
                        raise Error(name,"moraine_http_response requires fn (i32,borrow [u8])->outcome<string_utf8,u8>")
                    self.http_formatter=name.text
        self.generic_instances+=parser.generic_instances;self.generic_work+=parser.generic_work
        if self.generic_instances>512:raise Error(edge or Token('',0,path),'generic specialization limit exceeded (512 instances)')
        if self.generic_work>1000000:raise Error(edge or Token('',0,path),'generic expansion work limit exceeded (1000000 specialized tokens per graph)')

        names={};public={}
        prefix=''
        # Assign imported namespaces after dependencies load to avoid sibling collisions.
        aliases={};type_aliases={};children=set()
        for alias,where in imports:
            dest=self.import_path(path,where)
            if alias.text in aliases:raise Error(alias,'duplicate module alias')
            if dest in children:raise Error(where,'module already imported in this file')
            children.add(dest);aliases[alias.text]=self.load(dest,where)[2];type_aliases[alias.text]=self.enum_exports[dest]
        if edge is not None:prefix=f'm{len(self.modules)+1}.'
        local_enum_types={n.text:prefix+n.text for n,_,_ in enums}
        public_enums={n.text:local_enum_types[n.text] for n,_,pub in enums if pub}
        names.update(local_enum_types)
        local_owned_types={n.text:prefix+n.text for n,_,_ in owned_records}
        public_owned={n.text:local_owned_types[n.text] for n,_,pub in owned_records if pub}
        names.update(local_owned_types)
        for n,_ in structs:
            if n.text in names:raise Error(n,'duplicate function or struct name')
            names[n.text]=prefix+n.text
        available_owned=set(local_owned_types.values())|{n.text for n,_ in self.owned_records}
        available_errors={local_enum_types[n.text] for n,variants,_ in enums}
        available_errors.update(n.text for n,variants in self.enum_records)
        def public_nominal(t,local,available):
            if t in local:return local[t] in available
            if '.' not in t:return False
            alias,member=t.split('.',1)
            return type_aliases.get(alias,{}).get(member) in available
        def public_signature(t):
            if container_view(t):return True
            record=record_borrow(t)
            if record:return public_nominal(record,public_owned,available_owned)
            payload=outcome_types(t)
            if payload and t!=OUTCOME:
                good,bad=payload
                return ((scalar_payload(good) or good in RESULT_OWNER_KINDS or public_nominal(good,public_owned,available_owned))
                        and (scalar_payload(bad) or public_nominal(bad,public_enums,available_errors)))
            return (t in TYPES or bool(payload) or '[' in t or
                    t in public_enums or t in public_owned or
                    ('.' in t and t.split('.',1)[1] in type_aliases.get(t.split('.',1)[0],{})))
        for n,args,ret,_,mode in funcs:
            if n.text in names:raise Error(n,'duplicate function or struct name')
            if edge is not None and mode=='export':raise Error(n,'only the entry file can export a C symbol')
            names[n.text]=n.text if mode in ('export','extern') else prefix+n.text
            if mode=='pub':
                if any(not public_signature(t) for t in [ret]+[x for _,x in args]):
                    raise Error(n,'pub function signatures cannot expose private struct types or private enum types (including owned outcome payloads)')
                public[n.text]=names[n.text]
        if path == STD_MODULES['std:io']:
            public.update({name:'$io.'+name for name in HOST_TEXT})
        if path == STD_MODULES['std:http'] and self.http_formatter:
            public["format_response"]=self.http_formatter
        if path == STD_MODULES['std:net']:
            public['write_text']='$net.write_text'
        def rename(n,v):return Token(v,n.pos,n.origin)
        def typ(t,where):
            record=record_borrow(t)
            if record:
                resolved=typ(record,where)
                if resolved not in available_owned:raise Error(where,'borrow requires a named owned struct: '+record)
                return 'borrow '+resolved
            payload=outcome_types(t)
            if payload and t!=OUTCOME:
                good,bad=payload
                owned=possible_owned_outcome(t)
                if owned and good not in RESULT_OWNER_KINDS:
                    resolved=typ(good,where)
                    if resolved not in available_owned:
                        raise Error(where,'typed outcome payload must be scalar or a supported owned struct: '+good)
                    good=resolved
                elif not owned and not scalar_payload(good):
                    raise Error(where,'typed outcome success must be scalar or supported owned payload')
                if not scalar_payload(bad):
                    resolved=typ(bad,where)
                    if resolved not in available_errors:
                        raise Error(where,'typed outcome error must be a non-owning enum: '+bad)
                    bad=resolved
                elif owned and bad!='u8':raise Error(where,'owned outcome error must be u8 or a non-owning enum')
                return f'outcome<{good},{bad}>'
            if '.' in t:
                alias,member=t.split('.',1)
                if member not in type_aliases.get(alias,{}):raise Error(where,'module type is private or missing: '+t)
                return type_aliases[alias][member]
            return names.get(t,t)
        def generic_diagnostic(where,member,table):
            base,sep,requested=member.partition('$g$')
            candidates=[k.split('$g$',1)[1].split('$') for k in table if k.startswith(base+'$g$')]
            display=where.text.split('$g$',1)[0]
            if not candidates:
                if sep and base in table:raise Error(where,'function is not generic: '+display)
                return
            arity=len(candidates[0])
            if not sep:raise Error(where,f'generic call requires explicit ::<type> arguments ({arity}) for '+display)
            actual=requested.split('$')
            if len(actual)!=arity:raise Error(where,f'generic argument count mismatch for {display}: expected {arity}, found {len(actual)}')
            for i,arg in enumerate(actual):
                allowed=sorted({row[i] for row in candidates})
                if arg not in allowed:
                    domain=next((name for name,types in GENERIC_DOMAINS.items() if tuple(allowed)==types),' / '.join(allowed))
                    raise Error(where,f'generic domain mismatch for {display} argument {i+1}: {arg} is not in {domain} ({", ".join(allowed)})')
            raise Error(where,'generic specialization unavailable: '+display)

        def expr(e):
            if e is None:return None
            k,t,x=e
            if k=='typed-owner':
                annotation,(move,payload)=x
                return k,t,(typ(annotation,t),(move,payload if move else expr(payload)))
            if k=='record':
                if t.text not in local_owned_types:raise Error(t,'unknown local owned struct '+t.text)
                return k,rename(t,local_owned_types[t.text]),x
            if k=='enum':
                name,items=x
                if name.text not in local_enum_types and '.' not in name.text:raise Error(name,'unknown enum '+name.text)
                return k,t,(rename(name,typ(name.text,name)),None if items is None else [expr(item) for item in items])
            if k=='call':
                result=constructor_type(t.text)
                if result:
                    resolved=typ(result,t)
                    return k,rename(t,t.text.split('$result$',1)[0]+'$result$'+'$'.join(outcome_types(resolved))),[expr(a) for a in x]
                if t.text in local_owned_types or ('.' in t.text and t.text.split('.',1)[1] in type_aliases.get(t.text.split('.',1)[0],{}) and typ(t.text,t) in {n.text for n,_ in self.owned_records}):
                    return 'record',rename(t,typ(t.text,t)),[expr(a) for a in x]
                if '.' in t.text:
                    alias,member=t.text.split('.',1)
                    if alias not in aliases:raise Error(t,'unknown module alias '+alias)
                    if member not in aliases[alias]:
                        generic_diagnostic(t,member,aliases[alias])
                        raise Error(t,'module function is private or missing: '+(t.text.split('$g$',1)[0]+'::<'+t.text.split('$g$',1)[1].replace('$',', ')+'>' if '$g$' in t.text else t.text))
                    name=aliases[alias][member]
                else:
                    if t.text not in names and t.text not in BUILTINS and '$result$' not in t.text:
                        generic_diagnostic(t,t.text,names)
                        raise Error(t,'unknown function '+(t.text.split('$g$',1)[0]+'::<'+t.text.split('$g$',1)[1].replace('$',', ')+'>' if '$g$' in t.text else t.text))
                    name=names.get(t.text,t.text)
                if name in ('parallel2','parallel_map','parallel_until','parallel_pipe','task_submit','task_start','task_schedule'):
                    count=2 if name=='parallel_pipe' else 1
                    if len(x)<count:raise Error(t,'expected named parallel workers')
                    workers=[]
                    for worker in x[:count]:
                        if worker[0]=='field' and worker[2][0]=='name':
                            alias=worker[2][1].text; member=worker[1].text
                            if alias not in aliases or member not in aliases[alias]:
                                raise Error(worker[1],'parallel worker is missing or private')
                            token=rename(worker[1],aliases[alias][member])
                        elif worker[0]=='name' and worker[1].text in names:
                            token=rename(worker[1],names[worker[1].text])
                        else:raise Error(worker[1],'parallel worker must be a named function')
                        workers.append(('name',token,None))
                    return k,rename(t,name),workers+[expr(a) for a in x[count:]]
                return k,rename(t,name),[expr(a) for a in x]
            if k=='array':return k,t,[expr(a) for a in x]
            if k in ('index','bin'):return k,t,tuple(expr(a) for a in x)
            if k in ('field','unary','allocation','try'):return k,t,expr(x)
            return e
        def block(body):
            result=[]
            for t,x in body:
                if t.text in ('let','var'):
                    n,ty,e=x;x=(n,typ(ty,n),expr(e))
                elif t.text=='=':x=(x[0],expr(x[1]))
                elif t.text in ('index=','field='):x=(expr(x[0]),expr(x[1]))
                elif t.text=='using':
                    n,(move,payload)=x;x=(n,(move,payload if move else expr(payload)))
                elif t.text in ('return','expr','defer'):x=expr(x)
                elif t.text=='while':x=(expr(x[0]),block(x[1]))
                elif t.text=='if':x=(expr(x[0]),block(x[1]),block(x[2]))
                elif t.text=='match':x=(expr(x[0]),x[1],block(x[2]),x[3],block(x[4]))
                elif t.text=='enum-match':x=(expr(x[0]),[(expr(pattern),block(arm)) for pattern,arm in x[1]])
                elif t.text=='unsafe':x=block(x)
                result.append((t,x))
            return result
        functions=[(rename(n,names[n.text]),[(token,typ(ty,token)) for token,ty in args],typ(ret,n),None if body is None else block(body),'' if mode=='pub' else mode) for n,args,ret,body,mode in funcs]
        structures=[(rename(n,names[n.text]),[(f,typ(ty,f)) for f,ty in fields]) for n,fields in structs]
        self.enum_records.extend((rename(n,local_enum_types[n.text]),variants) for n,variants,_ in enums)
        for n,fields,pub in owned_records:
            resolved=[]
            for field,kind in fields:
                if kind in OWNER_KINDS or record_value(kind):child=kind
                else:
                    child=typ(kind,field)
                    if child not in available_owned:raise Error(field,'owned struct fields require a supported leaf owner or named owned struct: '+kind)
                    if pub and not public_nominal(kind,public_owned,available_owned):
                        raise Error(field,'public owned struct cannot expose private owned struct field type '+kind)
                resolved.append((field,child))
            self.owned_records.append((rename(n,local_owned_types[n.text]),resolved))
        self.trait_exports[path]=parser.public_traits
        self.enum_exports[path]={**public_enums,**public_owned}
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
        return funcs,structs,self.enum_records,self.owned_records

class DebugInfo:
    """DWARF source locations and scalar lexical bindings."""
    def __init__(self,entry,sources,source_map=None):
        self.sources=sources
        self.entry=entry
        self.source_map=source_map
        self.records=[]
        self.files={}
        self.locations={}
        self.types={}
        file=self.file(entry)
        self.unit=self.add(f'distinct !DICompileUnit(language: DW_LANG_C99, file: !{file}, producer: "Moraine {VERSION}", isOptimized: false, runtimeVersion: 0, emissionKind: FullDebug)')
        self.dwarf=self.add('!{i32 2, !"Dwarf Version", i32 4}')
        self.version=self.add('!{i32 2, !"Debug Info Version", i32 3}')

    @staticmethod
    def quote(value):
        return '"'+''.join(chr(x) if 32<=x<127 and x not in (34,92) else f'\\{x:02X}' for x in str(value).encode('utf-8'))+'"'

    def add(self,value):
        self.records.append(value);return len(self.records)-1

    def file(self,path):
        if self.source_map and path==self.entry:path=self.source_map.path
        if path not in self.files:
            self.files[path]=self.add(f'!DIFile(filename: {self.quote(path.name)}, directory: {self.quote(path.parent)})')
        return self.files[path]

    def display_name(self,token):
        name=token.text.rsplit('.',1)[-1]
        if self.source_map and token.origin==self.entry:return self.source_map.display(name)
        return name

    def locate(self,token):
        source=self.sources.get(token.origin,'')
        start=source.rfind('\n',0,token.pos)+1
        line=source.count('\n',0,token.pos)+1
        if self.source_map and token.origin==self.entry:
            return self.source_map.locate(line,token.pos-start+1)
        return line,min(65535,len(source[start:token.pos].encode('utf-8'))+1)

    def scalar(self,typ):
        if not scalar_payload(typ) and typ not in FLOATS:return None
        if typ not in self.types:
            bits=FLOATS.get(typ,INTEGERS.get(typ,8))
            encoding="DW_ATE_float" if typ in FLOATS else "DW_ATE_boolean" if typ=="bool" else ("DW_ATE_signed" if typ.startswith("i") else "DW_ATE_unsigned")
            self.types[typ]=self.add(f'!DIBasicType(name: {self.quote(typ)}, size: {bits}, encoding: {encoding})')
        return self.types[typ]

    def subprogram(self,token,args,ret):
        f=self.file(token.origin)
        line,_=self.locate(token)
        name=self.quote(self.display_name(token))
        linkage=self.quote(token.text)
        refs=[self.scalar(t) for t in [ret,*[t for _,t in args]]]
        types=self.add("!{"+", ".join("null" if x is None else f"!{x}" for x in refs)+"}")
        signature=self.add(f"!DISubroutineType(types: !{types})")
        return self.add(f'distinct !DISubprogram(name: {name}, linkageName: {linkage}, scope: !{f}, file: !{f}, line: {line}, type: !{signature}, scopeLine: {line}, spFlags: DISPFlagDefinition, unit: !{self.unit})')

    def lexical(self,parent,token):
        line,col=self.locate(token)
        return self.add(f"distinct !DILexicalBlock(scope: !{parent}, file: !{self.file(token.origin)}, line: {line}, column: {col})")

    def variable(self,scope,token,typ,arg):
        ty=self.scalar(typ)
        if ty is None:return None
        line,_=self.locate(token)
        parameter=f", arg: {arg}" if arg else ""
        return self.add(f"!DILocalVariable(name: {self.quote(self.display_name(token))}{parameter}, scope: !{scope}, file: !{self.file(token.origin)}, line: {line}, type: !{ty})")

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
        self.float_token=None; self.funcs={}; self.defs=[]; self.globals=[]; self.target=target; self.trap=False; self.heap=False;self.vector=False;self.mapping=False;self.textmapping=False;self.parallel=False; self.heap_token=None; self.debug=debug
        functions,structs,enums,owned_records=parsed
        self.owned_records={n.text:fields for n,fields in owned_records}
        # Bounded acyclic by-value owner layout. Count leaves, not merely
        # declarations, so repeating a nested type cannot explode the ABI.
        owner_shapes={};active=set()
        def shape(name,where):
            if name in active:raise Error(where,'recursive owned struct layout')
            if name in owner_shapes:return owner_shapes[name]
            if len(active)>=8:raise Error(where,'owned struct nesting exceeds 8 levels')
            active.add(name);leaves=0;depth=1;has_owner=False
            for field,kind in self.owned_records[name]:
                if kind in self.owned_records:
                    count,child_depth=shape(kind,field);leaves+=count;depth=max(depth,child_depth+1)
                else:leaves+=1
                has_owner |= not record_value(kind)
                if depth>8:raise Error(field,'owned struct nesting exceeds 8 levels')
                if leaves>64:raise Error(field,'owned struct layout exceeds 64 leaf owners')
            if not has_owner:raise Error(where,'owned struct requires at least one resource field; use a value struct for scalar-only data')
            active.remove(name);owner_shapes[name]=(leaves,depth);return owner_shapes[name]
        for n,_ in owned_records:shape(n.text,n)
        self.enums={n.text:{v.text:(i,payload) for i,(v,payload) in enumerate(variants)} for n,variants in enums}
        self.payload_enums={name for name,variants in self.enums.items() if any(p is not None for _,p in variants.values())}
        self.unit_enums=set(self.enums)-self.payload_enums
        self.structs={}
        for n,fields in structs:
            if n.text in self.structs or not fields or len(fields)>16:
                raise Error(n,'expected a unique struct with 1 to 16 fields')
            if len({f.text for f,_ in fields})!=len(fields): raise Error(n,'duplicate struct field')
            self.structs[n.text]=fields
        # Value records may compose other value records and scalar outcomes, not owners or references.
        sizes={};active=set()
        def record_size(name,where):
            if name in active:raise Error(where,'recursive value struct layout')
            if name in sizes:return sizes[name]
            if len(active)>=16:raise Error(where,'value struct nesting exceeds 16 levels')
            active.add(name);total=0;depth=1
            for field,typ in self.structs[name]:
                payloads=outcome_types(typ)
                if typ in self.structs:
                    slots,child_depth=record_size(typ,field)
                    total+=slots;depth=max(depth,child_depth+1)
                    if depth>16:raise Error(field,'value struct nesting exceeds 16 levels')
                elif typ in NUMBERS or typ=='bool' or typ in self.enums or (payloads and all(scalar_payload(t) for t in payloads)):
                    self.validate_type(field,typ)
                    total+=3 if payloads else 2 if typ in self.payload_enums else 1
                else:raise Error(field,'struct fields must be scalar, enum, scalar outcome or value struct')
                if total>256:raise Error(field,'value struct layout exceeds 256 scalar slots')
            active.remove(name);sizes[name]=(total,depth);return sizes[name]
        for n,_ in structs:record_size(n.text,n)
        for n,args,ret,body,mode in functions:
            if n.text in self.funcs or n.text in self.structs or n.text in self.enums or n.text in self.owned_records: raise Error(n,'duplicate function or struct name')
            for where,typ in [(n,ret),*args]:
                self.validate_type(where,typ,signature=True)
                if mode and typ not in TYPES: raise Error(where,'aggregate values are not supported at the C ABI boundary')
            if any(t in self.owned_records or self.is_owned_outcome(t) for _,t in args) and any(borrowed_type(t) for _,t in args):raise Error(n,'owned struct parameters cannot be mixed with borrowed parameters')
            if ret.endswith('[]'):raise Error(n,'slices cannot be returned')
            if borrowed_type(ret):raise Error(n,'borrowed views cannot be returned')
            seen=set()
            for param,_ in args:
                if param.text in seen: raise Error(param,'duplicate parameter')
                seen.add(param.text)
            if mode and (ret=='bool' or any(t=='bool' for _,t in args)):
                raise Error(n,'C ABI currently supports i32/u32/i64/u64/f32/f64/ptr and unit return only')
            if mode and any(t in ('i8','u8','i16','u16') for t in [ret]+[t for _,t in args]):
                raise Error(n,'C ABI narrow integers are not yet supported')
            if any(t=='ptr' for _,t in args) or ret=='ptr':
                if mode not in ('extern','export'): raise Error(n,'ptr may only occur in unsafe local bindings and C ABI signatures')
            self.funcs[n.text]=(n,args,ret,body,mode)

    def use_float(self,token):
        if self.target.split('-')[0] not in ('x86_64','arm64','aarch64'):
            raise Error(token,'floating point requires a supported 64-bit target')
        if self.float_token is None:self.float_token=token

    def is_owned_outcome(self,typ):
        payload=outcome_types(typ)
        return bool(payload and (payload[0] in RESULT_OWNER_KINDS or payload[0] in self.owned_records) and
                    (payload[1]=='u8' or payload[1] in self.enums))

    def is_scalar_outcome(self,typ):
        payload=outcome_types(typ)
        return bool(payload and scalar_payload(payload[0]) and
                    (scalar_payload(payload[1]) or payload[1] in self.enums))

    def owned_constructor_type(self,name):
        typ=constructor_type(name)
        return typ if self.is_owned_outcome(typ) else None

    def validate_type(self,token,typ,signature=False):
        if container_view(typ):
            if not signature or typ.split(':')[1] not in CONTAINER_RESULTS:raise Error(token,'container views require an integer container parameter')
            return
        if record_borrow(typ):
            if not signature:raise Error(token,'borrowed views cannot be stored')
            if self.target.split('-')[0] not in ('x86_64','arm64','aarch64'):raise Error(token,'owned record borrowing requires a supported 64-bit target')
            self.check_borrow_record(token,record_borrow(typ));return
        if typ in FLOATS or any(t in FLOATS for t in outcome_types(typ) or ()):self.use_float(token)
        if self.is_owned_outcome(typ):
            if not signature:raise Error(token,'owned outcome requires using and explicit move')
            if self.target.split('-')[0] not in ('x86_64','arm64','aarch64'):raise Error(token,'owned outcome requires a supported 64-bit target')
            self.heap=True;self.heap_token=token
            return
        if typ in self.owned_records and signature:return
        if typ in self.owned_records:raise Error(token,'owned struct requires using and cannot be copied, passed or returned')
        if typ not in TYPES and not self.is_scalar_outcome(typ) and typ not in BORROWS and typ not in self.structs and typ not in self.enums and not self.array_info(typ) and not typ.endswith('[]'):
            raise Error(token,'unknown type '+typ)
    @staticmethod
    def array_info(typ):
        m=re.fullmatch(r'([iu](?:8|16|32|64))\[([0-9]+)\]',typ)
        return (m[1],int(m[2])) if m else None
    def llvm(self,typ):
        if typ in TYPES:return TYPES[typ]
        if typ in self.enums:return '{ i32, i64 }' if typ in self.payload_enums else 'i32'
        if container_view(typ):return 'ptr'
        if typ in BORROWS:return '{ ptr, i32 }'
        if record_borrow(typ):return self.borrow_record_layout(record_borrow(typ))
        if typ==OUTCOME:return '{ i1, i32 }'
        if self.is_owned_outcome(typ):
            good,bad=outcome_types(typ)
            return '{ i1, '+self.result_payload_layout(good)+', '+self.llvm(bad)+' }'
        if outcome_types(typ):return '{ i1, '+', '.join(self.llvm(t) for t in outcome_types(typ))+' }'
        if typ in self.owned_records:return '{ '+', '.join(self.result_payload_layout(kind) for _,kind in self.owned_records[typ])+' }'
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
        name=self.owner_token(expr)
        if name is not None:
            _,entry=self.binding_entry(name)
            if isinstance(entry,(OwnedRecord,BorrowRecord,OwnedOutcome)):raise Error(name,'owned aggregate is not a buffer')
            if isinstance(entry,(Owned,Borrow)):
                if isinstance(entry,Owned) and (entry.mapping or entry.special):raise Error(expr[1],'map is not a byte buffer or indexed collection')
                if isinstance(entry,Owned) and entry.item=='string_utf8':raise Error(expr[1],'owning text vector cannot be indexed or borrowed as a buffer')
                if not with_owned:raise Error(expr[1],'owned buffers cannot be borrowed via slice; borrowed views cannot escape their call')
                if isinstance(entry,Owned):self.live_owned(expr[1],entry)
                self.access(expr[1],entry)
                return (entry.item,*self.owner_view(entry)) if isinstance(entry,Owned) else (entry.item,entry.pointer,entry.length)
            ty,slot,_=entry;info=self.array_info(ty)
            if info:return info[0],slot,str(info[1])
        ty,val=self.expr(expr)
        if ty.endswith('[]'):
            return ty[:-2],self.result(f'extractvalue {{ ptr, i32 }} {val}, 0'),self.result(f'extractvalue {{ ptr, i32 }} {val}, 1')
        info=self.array_info(ty)
        if info:return info[0],self.spill(ty,val),str(info[1])
        raise Error(expr[1],'expected a fixed array or slice')
    def header(self):
        return self.render_header(self.funcs.values())

    @staticmethod
    def render_header(functions):
        ctypes={'f32':'float','f64':'double','i32':'int32_t','u32':'uint32_t','i64':'int64_t','u64':'uint64_t','ptr':'void *','unit':'void'}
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
        for name,args,ret,_,mode in functions:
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
        if self.parallel:
            for op,count in CHANNELS.items():
                name='moraine_task_'+op
                if name in self.funcs:raise Error(self.funcs[name][0],'reserved channel runtime symbol')
                signature=', '.join(['i32']*count+(['ptr'] if op in ('channel_receive','channel_wait','channel_timeout') else []))
                heap_declarations.append(f'declare i32 @{name}({signature})')
            for name,signature in [('moraine_task_schedule','ptr, i32, i32, ptr'),('moraine_task_start','ptr, i32, i32, ptr'),('moraine_task_submit','ptr, i32, i32'),('moraine_task_parallel_pipe','ptr, ptr, ptr, i32, ptr, i32, i32'),('moraine_task_parallel2','ptr, i32, i32, ptr'),('moraine_task_parallel_map','ptr, ptr, i32, ptr, i32, i32'),('moraine_task_parallel_until','ptr, ptr, i32, ptr, i32, i32, i32')]:
                if name in self.funcs:raise Error(self.funcs[name][0],'reserved task runtime symbol')
                heap_declarations.append(f'declare i32 @{name}({signature})')
        if self.vector:
            for name,signature in [('moraine_box_get','ptr, ptr, i32'),('moraine_box_set','ptr, ptr, i32'),('moraine_heap_push','ptr, ptr, i32, i32'),('moraine_heap_take','ptr, ptr, i32, i32'),('moraine_vec_remove_at','ptr, i32, i32'),('moraine_vec_contains','ptr, ptr, i32'),('moraine_textvec_contains','ptr, ptr, i32'),('moraine_textvec_remove_at','ptr, i32'),('moraine_vec_push','ptr, i32'),('moraine_vec_reserve','ptr, i32'),('moraine_vec_pop','ptr'),('moraine_vec32_reserve','ptr, i32'),('moraine_vec32_push','ptr, i32'),('moraine_vec32_pop','ptr, ptr'),('moraine_vec_reserve_t','ptr, i32, i32'),('moraine_vec_push_t','ptr, ptr, i32'),('moraine_vec_pop_t','ptr, ptr, i32'),('moraine_textvec_reserve','ptr, i32'),('moraine_textvec_push_move','ptr, ptr'),('moraine_textvec_pop_move','ptr, ptr'),('moraine_textvec_at_len','ptr, i32, ptr'),('moraine_textvec_copy_at','ptr, i32, ptr'),('moraine_textvec_replace_move','ptr, i32, ptr'),('moraine_textvec_clear','ptr'),('moraine_textvec_drop','ptr'),('moraine_str_append','ptr, ptr, i32'),('moraine_str_append_slice','ptr, ptr, i32, i32, i32'),('moraine_str_scalars','ptr, i32')]:
                if name in self.funcs:raise Error(self.funcs[name][0],'reserved vector runtime symbol')
                heap_declarations.append(f'declare i32 @{name}({signature})')
        if self.mapping:
            for name,signature in [('moraine_map_put','ptr, i32, i32'),('moraine_map_get','ptr, i32, ptr'),('moraine_map_remove','ptr, i32, ptr'),('moraine_map_clear','ptr'),('moraine_map_next','ptr, i32'),('moraine_map_key','ptr, i32, ptr'),('moraine_set_insert','ptr, i32')]:
                if name in self.funcs:raise Error(self.funcs[name][0],'reserved map runtime symbol')
                heap_declarations.append(f'declare i32 @{name}({signature})')
        if self.textmapping:
            for name,signature in [('moraine_textmap_put','ptr, ptr, i32, i32'),('moraine_textmap_get','ptr, ptr, i32, ptr'),('moraine_textmap_remove','ptr, ptr, i32, ptr'),('moraine_textmap_clear','ptr'),('moraine_textmap_drop','ptr')]:
                if name in self.funcs:raise Error(self.funcs[name][0],'reserved text map runtime symbol')
                heap_declarations.append(f'declare i32 @{name}({signature})')
        return '\n'.join([f'target triple = "{self.target}"','']+declarations+(['declare void @llvm.dbg.declare(metadata, metadata, metadata)'] if self.debug else [])+self.globals+heap_declarations+(['declare void @llvm.trap()'] if self.trap else [])+['']+self.defs+(self.debug.render() if self.debug else []))+'\n'
    def emit(self,s):
        if self.debug:s+=f', !dbg !{self.debug.location(self.debug_scope,self.debug_token)}'
        self.code.append('  '+s)
    def temp(self):
        self.seq+=1
        return '%r'+str(self.seq)
    def label(self):
        self.seq+=1
        return 'b'+str(self.seq)
    def start(self,label):
        self.current_block=label;self.code.append(label+':')
    def result(self,inst):
        r=self.temp(); self.emit(r+' = '+inst)
        return r
    def function(self,n,args,ret,body,mode):
        self.code=[]; self.alloc=[]; self.seq=0; self.current_block='entry'; self.env=[{}]; self.cleanups=[[]]; self.scope_kinds=["function"]; self.loops=[]; self.loans={}; self.ret=ret; self.unsafe=0; self.repeated_condition=False
        self.debug_token=n
        self.debug_scope=self.debug.subprogram(n,args,ret) if self.debug else None
        for i,(name,t) in enumerate(args):
            if self.is_owned_outcome(t):
                owner=OwnedOutcome('%a'+str(i),t);self.env[-1][name.text]=owner;self.cleanups[-1].append(owner)
            elif t in self.owned_records:
                owner=self.unpack_record(name,t,'%a'+str(i));self.env[-1][name.text]=owner;self.cleanups[-1].append(owner)
            elif record_borrow(t):self.env[-1][name.text]=self.unpack_borrow_record(name,record_borrow(t),'%a'+str(i))
            elif container_view(t):
                special,item=t.split(':')[1].split('_',1)
                # The caller owns the descriptor and its cleanup.
                self.env[-1][name.text]=Owned('%a'+str(i),'0',vector=True,item=item,special=special,view_mode=t.split(":")[0])
            elif t in BORROWS:
                value='%a'+str(i)
                pointer=self.result(f'extractvalue {{ ptr, i32 }} {value}, 0')
                length=self.result(f'extractvalue {{ ptr, i32 }} {value}, 1')
                self.env[-1][name.text]=Borrow(pointer,length,t.startswith('borrow mut'),t.split('[')[1][:-1])
            else:self.binding(name,t,'%a'+str(i),False,parameter=i+1)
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
        if self.debug:
            variable=self.debug.variable(self.debug_scope,n,t,parameter)
            if variable is not None:self.emit(f"call void @llvm.dbg.declare(metadata ptr {slot}, metadata !{variable}, metadata !DIExpression())")
    def binding_entry(self,n):
        name,*fields=n.text.split('.')
        for i in reversed(range(len(self.env))):
            if name not in self.env[i]:continue
            entry=self.env[i][name]
            for field in fields:
                if not isinstance(entry,(OwnedRecord,BorrowRecord)):raise Error(n,'expected owned struct field')
                if isinstance(entry,OwnedRecord):self.live_owned(n,entry)
                if field not in entry.members:raise Error(n,'unknown owned struct field '+field)
                entry=entry.members[field]
            return i,entry
        raise Error(n,'unknown binding '+n.text)

    def owner_token(self,e):
        if e[0]=='name':return e[1]
        if e[0]=='field':
            base=self.owner_token(e[2])
            if base is not None:
                _,owner=self.binding_entry(base)
                if isinstance(owner,(OwnedRecord,BorrowRecord)):return Token(base.text+'.'+e[1].text,base.pos,base.origin)
        return None

    @staticmethod
    def owner_kind(owner):
        if isinstance(owner,OwnedRecord):return owner.kind
        if isinstance(owner,OwnedOutcome):return owner.kind
        if owner.special:return owner.special+"_"+owner.item
        if owner.mapping:return 'map_utf8_u32' if owner.textmap else 'map_u32_u32'
        if owner.text:return 'string_utf8'
        return 'vec_'+owner.item if owner.vector else 'alloc_u8'

    @staticmethod
    def transfer(owner):
        owner.state='moved'
        if isinstance(owner,OwnedRecord):return OwnedRecord(owner.members,kind=owner.kind)
        if isinstance(owner,OwnedOutcome):return OwnedOutcome(owner.value,owner.kind)
        return Owned(owner.pointer,owner.length,vector=owner.vector,item=owner.item,text=owner.text,mapping=owner.mapping,textmap=owner.textmap,special=owner.special)

    def record_owner(self,n,arg):
        _,record,args=arg;fields=self.owned_records[record.text]
        if len(args)!=len(fields):raise Error(record,'owned struct requires one move or value per declared field')
        selected={};seen=set()
        # Evaluate scalar initializers in declaration order before transferring
        # any resource fields. Later validation catches any resource consumed
        # by a scalar initializer. No half-transferred record exists.
        for (field,kind),expression in zip(fields,args):
            if record_value(kind):
                if expression[0]=='move':raise Error(expression[1],'scalar owned struct field expects a value, not move')
                typ,value=self.expr(expression);self.need(expression[1],typ,kind)
                selected[field.text]=(kind,self.spill(kind,value),True)
        for (field,kind),expression in zip(fields,args):
            if record_value(kind):continue
            if expression[0]!='move':raise Error(expression[1],'owned struct requires explicit move for each resource field')
            source=expression[2];owner=self.owned(source,same_scope=True)
            if id(owner) in seen:raise Error(source,'cannot move the same owner twice into an owned struct')
            seen.add(id(owner))
            if self.owner_kind(owner)!=kind:raise Error(source,'owned struct field '+field.text+' expects '+kind+', found '+self.owner_kind(owner))
            selected[field.text]=owner
        return OwnedRecord({field.text:selected[field.text] if record_value(kind) else self.transfer(selected[field.text]) for field,kind in fields},kind=record.text)
    @staticmethod
    def owner_layout(kind):
        return {'alloc_u8':'{ ptr, i32 }',TEXT_VECTOR:'{ ptr, i32, i32, i32 }','map_u32_u32':'{ ptr, i32, i32, i32 }','map_utf8_u32':'{ ptr, i32, i32, i32, i32 }'}.get(kind,'{ ptr, i32, i32 }')

    def result_payload_layout(self,kind):
        return self.llvm(kind) if kind in self.owned_records or record_value(kind) else self.owner_layout(kind)

    def pack_leaf(self,owner,kind):
        layout=self.owner_layout(kind)
        if owner.vector:return self.result(f'load {layout}, ptr {owner.pointer}')
        bits=self.result(f'insertvalue {layout} zeroinitializer, ptr {owner.pointer}, 0')
        return self.result(f'insertvalue {layout} {bits}, i32 {owner.length}, 1')

    def unpack_leaf(self,n,kind,bits):
        child=self.owner_layout(kind)
        if kind=='alloc_u8':
            pointer=self.result(f'extractvalue {child} {bits}, 0')
            length=self.result(f'extractvalue {child} {bits}, 1')
            return Owned(pointer,length)
        owner=self.allocate(n,('vec',Token(kind,n.pos,n.origin),None))
        self.emit(f'store {child} {bits}, ptr {owner.pointer}')
        return owner

    def pack_record(self,owner):
        layout=self.llvm(owner.kind);value='zeroinitializer'
        for i,(name,kind) in enumerate(self.owned_records[owner.kind]):
            member=owner.members[name.text];child=self.result_payload_layout(kind)
            bits=(self.result(f'load {child}, ptr {member[1]}') if record_value(kind) else
                  self.pack_record(member) if kind in self.owned_records else self.pack_leaf(member,kind))
            value=self.result(f'insertvalue {layout} {value}, {child} {bits}, {i}')
        return value

    def unpack_record(self,n,typ,value):
        if self.target.split('-')[0] not in ('x86_64','aarch64','arm64'):
            raise Error(n,'owned heap buffers currently require a 64-bit x86 or ARM target')
        self.heap=True;self.heap_token=n
        members={}
        for i,(name,kind) in enumerate(self.owned_records[typ]):
            child=self.result_payload_layout(kind);bits=self.result(f'extractvalue {self.llvm(typ)} {value}, {i}')
            members[name.text]=(kind,self.spill(kind,bits),True) if record_value(kind) else self.unpack_record(n,kind,bits) if kind in self.owned_records else self.unpack_leaf(n,kind,bits)
        return OwnedRecord(members,kind=typ)

    def live_owned(self,n,entry):
        if entry.state!='live':raise Error(n,'owned buffer was '+entry.state)
    def access(self,token,entry,mutable=False):
        if isinstance(entry,tuple):return
        if isinstance(entry,(OwnedRecord,BorrowRecord)):
            for member in entry.members.values():self.access(token,member,mutable)
            return
        if mutable and isinstance(entry,Owned) and entry.view_mode=='borrow':
            raise Error(token,'cannot modify or consume a read-only container')
        modes=self.loans.get(id(entry),[])
        if modes and (mutable or any(modes)):
            raise Error(token,'conflicting borrow: mutable access must be exclusive')

    def check_borrow_record(self,token,kind):
        if kind not in self.owned_records:raise Error(token,'borrow requires a named owned struct')
        for field,child in self.owned_records[kind]:
            if child in self.owned_records:self.check_borrow_record(token,child)
            elif child in ('map_u32_u32','map_utf8_u32',TEXT_VECTOR):
                raise Error(token,'read-only record borrowing does not yet support map fields or owning text vector fields: '+field.text)

    def borrow_record_layout(self,kind):
        return '{ '+', '.join(self.borrow_record_layout(child) if child in self.owned_records else
                                self.llvm(child) if record_value(child) else '{ ptr, i32 }'
                                for _,child in self.owned_records[kind])+' }'

    def pack_borrow_record(self,owner):
        layout=self.borrow_record_layout(owner.kind);value='zeroinitializer'
        for i,(field,kind) in enumerate(self.owned_records[owner.kind]):
            member=owner.members[field.text]
            if kind in self.owned_records:
                child=self.borrow_record_layout(kind);bits=self.pack_borrow_record(member)
            elif record_value(kind):
                child=self.llvm(kind);bits=self.result(f'load {child}, ptr {member[1]}')
            else:
                child='{ ptr, i32 }'
                pointer,length=self.owner_view(member) if isinstance(member,Owned) else (member.pointer,member.length)
                bits=self.result(f'insertvalue {child} zeroinitializer, ptr {pointer}, 0')
                bits=self.result(f'insertvalue {child} {bits}, i32 {length}, 1')
            value=self.result(f'insertvalue {layout} {value}, {child} {bits}, {i}')
        return value

    def unpack_borrow_record(self,n,kind,value):
        layout=self.borrow_record_layout(kind);members={}
        for i,(field,child) in enumerate(self.owned_records[kind]):
            bits=self.result(f'extractvalue {layout} {value}, {i}')
            if child in self.owned_records:member=self.unpack_borrow_record(n,child,bits)
            elif record_value(child):member=(child,self.spill(child,bits),False)
            else:
                pointer=self.result(f'extractvalue {{ ptr, i32 }} {bits}, 0')
                length=self.result(f'extractvalue {{ ptr, i32 }} {bits}, 1')
                item='u8' if child in ('alloc_u8','string_utf8') else child[4:]
                member=Borrow(pointer,length,False,item)
            members[field.text]=member
        return BorrowRecord(members,kind)

    def acquire_record(self,arg,expected):
        kind,t,payload=arg
        if kind!='borrow':raise Error(t,'expected an explicit borrow argument')
        name,mut=payload
        if mut:raise Error(t,'mutable owned record borrowing is not supported')
        _,owner=self.binding_entry(name)
        if not isinstance(owner,(OwnedRecord,BorrowRecord)):raise Error(name,'borrow requires a named owned struct')
        if owner.kind!=record_borrow(expected):raise Error(name,'borrowed record type mismatch: expected '+expected)
        if isinstance(owner,OwnedRecord):self.live_owned(name,owner)
        self.check_borrow_record(name,owner.kind)
        self.access(name,owner)
        bits=self.pack_borrow_record(owner);leaves=[]
        def visit(current):
            if isinstance(current,(OwnedRecord,BorrowRecord)):
                for member in current.members.values():visit(member)
            elif not isinstance(current,tuple):leaves.append(id(current))
        visit(owner)
        for key in leaves:self.loans.setdefault(key,[]).append(False)
        return leaves,bits

    def acquire(self,arg,expected):
        kind,t,payload=arg
        if kind!='borrow':raise Error(t,'expected an explicit borrow argument')
        name,mut=payload
        if mut!=expected.startswith('borrow mut'):raise Error(t,'borrow argument mode must match parameter')
        _,owner=self.binding_entry(name)
        if isinstance(owner,Owned):self.live_owned(name,owner)
        elif not isinstance(owner,Borrow):raise Error(name,'borrow requires an owned buffer or borrowed parameter')
        elif mut and not owner.mutable:raise Error(name,'cannot mutably reborrow a read-only view')
        if container_view(expected):
            if not isinstance(owner,Owned) or not owner.special or self.owner_kind(owner)!=expected.split(':')[1]:
                raise Error(name,'borrowed container type mismatch')
            self.access(name,owner,mut)
            self.loans.setdefault(id(owner),[]).append(mut)
            return owner,owner.pointer
        if isinstance(owner,Owned) and (owner.mapping or owner.special or owner.item=='string_utf8'):raise Error(name,'owned maps and resource vectors cannot be borrowed as buffers')
        if isinstance(owner,Owned) and owner.text and mut:raise Error(name,'owned UTF-8 text cannot be mutably borrowed as bytes')
        if borrow_type(owner.item,mut)!=expected:raise Error(t,'borrow element type must match parameter: expected '+expected)
        self.access(name,owner,mut)
        pointer,length=self.owner_view(owner) if isinstance(owner,Owned) else (owner.pointer,owner.length)
        value=self.pack(expected,[('ptr',pointer),('i32',length)])
        self.loans.setdefault(id(owner),[]).append(mut)
        return owner,value

    def lookup(self,n):
        _,entry=self.binding_entry(n)
        if isinstance(entry,(Owned,OwnedRecord,OwnedOutcome)):
            self.live_owned(n,entry)
            raise Error(n,'owned buffers cannot be copied, passed or returned')
        if isinstance(entry,(Borrow,BorrowRecord)):raise Error(n,'borrowed views cannot be copied, stored or returned')
        return entry
    def owned(self,n,same_scope=False):
        if same_scope and self.repeated_condition:
            raise Error(n,'move/free cannot consume an owner in a repeated loop condition')
        i,entry=self.binding_entry(n)
        if isinstance(entry,OwnedOutcome):
            self.live_owned(n,entry)
            if not same_scope:raise Error(n,'owned outcome must be matched with move; not a buffer')
        elif isinstance(entry,OwnedRecord):
            self.live_owned(n,entry)
            if not same_scope:raise Error(n,'owned struct is not a buffer; access one field')
            for member in entry.members.values():self.access(n,member,True)
        elif isinstance(entry,Owned):
            if same_scope and entry.view_mode:raise Error(n,'cannot consume a borrowed container')
            self.live_owned(n,entry);self.access(n,entry,same_scope)
        else:raise Error(n,'expected an owned buffer')
        if same_scope and ('.' in n.text or any(kind!='if' for kind in self.scope_kinds[i+1:])):
            raise Error(n,'move/free must occur in the block that declared this owner or across only if/else scopes (not a loop, match or unsafe block)')
        return entry
    def allocate(self,n,arg):
        if self.target.split('-')[0] not in ('x86_64','aarch64','arm64'):
            raise Error(n,'owned heap buffers currently require a 64-bit x86 or ARM target')
        if arg[0]=='vec':
            if arg[1].text=='map_utf8_u32':
                self.heap=True;self.textmapping=True;self.vector=True;self.heap_token=n
                slot=self.temp();self.alloc.append(f'  {slot} = alloca {{ ptr, i32, i32, i32, i32 }}')
                self.emit(f'store {{ ptr, i32, i32, i32, i32 }} zeroinitializer, ptr {slot}')
                return Owned(slot,'0',vector=True,mapping=True,textmap=True)
            if arg[1].text=='map_u32_u32':
                self.heap=True;self.mapping=True;self.heap_token=n
                slot=self.temp();self.alloc.append(f'  {slot} = alloca {{ ptr, i32, i32, i32 }}')
                self.emit(f'store {{ ptr, i32, i32, i32 }} zeroinitializer, ptr {slot}')
                return Owned(slot,'0',vector=True,mapping=True)
            self.heap=True;self.vector=True;self.heap_token=n
            if arg[1].text.startswith(('priority_','box_')):
                special,item=arg[1].text.split('_')
                slot=self.temp();self.alloc.append(f'  {slot} = alloca {{ ptr, i32, i32 }}')
                self.emit(f'store {{ ptr, i32, i32 }} zeroinitializer, ptr {slot}')
                return Owned(slot,'0',vector=True,item=item,special=special)
            layout=self.owner_layout(arg[1].text)
            slot=self.temp();self.alloc.append(f'  {slot} = alloca {layout}')
            self.emit(f'store {layout} zeroinitializer, ptr {slot}')
            return Owned(slot,'0',vector=True,item='u8' if arg[1].text=='string_utf8' else arg[1].text[4:],text=arg[1].text=='string_utf8')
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
    def owner_view(self,entry):
        if not entry.vector:return entry.pointer,entry.length
        layout='{ ptr, i32, i32, i32, i32 }' if entry.textmap else ('{ ptr, i32, i32, i32 }' if entry.mapping or entry.item=='string_utf8' else '{ ptr, i32, i32 }')
        descriptor=self.result(f'load {layout}, ptr {entry.pointer}')
        return (self.result(f'extractvalue {layout} {descriptor}, 0'),
                self.result(f'extractvalue {layout} {descriptor}, 1'))
    def cleanup(self,entry):
        if isinstance(entry,str):self.emit(entry);return
        if isinstance(entry,tuple):return
        if entry.state!='live':return
        if isinstance(entry,OwnedOutcome):
            # Inactive success descriptor is always zero, including all error constructors.
            layout=self.llvm(entry.kind);kind=outcome_types(entry.kind)[0]
            if kind in self.owned_records or kind==TEXT_VECTOR:
                # Error never unpacks or visits a nominal record's members.
                # Reuse normal record unpack/drop only on the active success edge.
                tag=self.result(f'extractvalue {layout} {entry.value}, 0')
                release,again=self.label(),self.label()
                self.emit(f'br i1 {tag}, label %{release}, label %{again}')
                self.start(release)
                bits=self.result(f'extractvalue {layout} {entry.value}, 1')
                self.cleanup(self.unpack_record(self.debug_token,kind,bits) if kind in self.owned_records else self.unpack_leaf(self.debug_token,kind,bits))
                self.emit('br label %'+again);self.start(again)
            else:
                bits=self.result(f'extractvalue {layout} {entry.value}, 1')
                raw=self.result(f'extractvalue {self.owner_layout(kind)} {bits}, 0')
                self.drop_pointer(raw)
            return
        if isinstance(entry,OwnedRecord):
            for member in reversed(list(entry.members.values())):self.cleanup(member)
            return
        if entry.textmap:
            self.emit(f'call i32 @moraine_textmap_drop(ptr {entry.pointer})');return
        if entry.item=='string_utf8':
            self.emit(f'call i32 @moraine_textvec_drop(ptr {entry.pointer})');return
        self.drop_pointer(self.owner_view(entry)[0])
    def drop_pointer(self,raw):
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
    def ownership_snapshot(self):
        # Every binding owns a distinct compiler-state wrapper; moved aliases
        # may share runtime storage but are statically dead. Do not clone or
        # replace wrappers: cleanup stacks still reference these objects.
        return [(name,entry,entry.state) for frame in self.env for name,entry in frame.items()
                if isinstance(entry,(Owned,OwnedRecord,OwnedOutcome))]

    @staticmethod
    def restore_ownership(snapshot):
        for _,entry,state in snapshot:entry.state=state

    def join_ownership(self,token,snapshot,left,left_done,right,right_done):
        for (name,entry,initial),a,b in zip(snapshot,left,right):
            if left_done and right_done:entry.state=initial;continue
            if left_done:entry.state=b;continue
            if right_done:entry.state=a;continue
            if (a=='live')!=(b=='live'):
                raise Error(token,'inconsistent ownership across if branches for '+name+
                            ': every continuing path must either preserve or consume the owner')
            # Either live on both paths, or dead on both. A moved/freed pair
            # is dead but has no single precise consumption reason.
            entry.state=a if a==b else 'consumed'

    def block(self,body,scope=True,payload=None,scope_kind='barrier'):
        previous_scope=self.debug_scope
        if scope:
            self.env.append({}); self.cleanups.append([]); self.scope_kinds.append(scope_kind)
            if self.debug:self.debug_scope=self.debug.lexical(previous_scope, self.debug_token)
        if payload:
            if payload[2] in RESULT_OWNER_KINDS or payload[2] in self.owned_records:
                owner=self.unpack_record(payload[0],payload[2],payload[1]) if payload[2] in self.owned_records else self.unpack_leaf(payload[0],payload[2],payload[1])
                self.env[-1][payload[0].text]=owner;self.cleanups[-1].append(owner)
            else:self.binding(payload[0],payload[2],payload[1],False)
        done=False
        for t,x in body:
            if done: raise Error(t,'unreachable statement')
            previous=self.debug_token;self.debug_token=t
            done=self.stmt(t,x)
            self.debug_token=previous
        if not done:
            for entry in reversed(self.cleanups[-1]):self.cleanup(entry)
        if scope:self.env.pop(); self.cleanups.pop(); self.scope_kinds.pop()
        self.debug_scope=previous_scope
        return done
    def try_result(self,e,owned):
        _,token,value=e
        returned=outcome_types(self.ret)
        if not returned or self.ret==OUTCOME:
            raise Error(token,'try requires a function returning an explicit typed outcome')
        if value[0]=='move':
            if not owned:raise Error(token,'try move requires a using initializer')
            source=self.owned(value[2],same_scope=True)
            if not isinstance(source,OwnedOutcome):raise Error(token,'try move requires an owned outcome')
            typ,bits=source.kind,source.value
            source.state='moved'
        elif owned:
            if value[0]!='call' or value[1].text not in self.funcs:
                raise Error(token,'using try requires move of an owned outcome or a named function returning one')
            typ,call=self.function_call(value[1],value[2],owner_call=True)
            if not self.is_owned_outcome(typ):raise Error(token,'using try requires an owned outcome')
            bits=self.result(call)
        else:typ,bits=self.expr(value)
        source=outcome_types(typ)
        if not source or typ==OUTCOME or (owned and not self.is_owned_outcome(typ)) or (not owned and not self.is_scalar_outcome(typ)):
            raise Error(token,'try requires an explicit typed outcome matching the binding ownership')
        if source[1]!=returned[1]:
            raise Error(token,'try requires the same error type: expected '+returned[1]+', found '+source[1])
        layout=self.llvm(typ);target=self.llvm(self.ret)
        tag=self.result(f'extractvalue {layout} {bits}, 0')
        success,failure=self.label(),self.label()
        self.emit(f'br i1 {tag}, label %{success}, label %{failure}')
        self.start(failure)
        error=self.result(f'extractvalue {layout} {bits}, 2')
        result=self.result(f'insertvalue {target} zeroinitializer, {self.llvm(source[1])} {error}, 2')
        # Failure has no successful payload to release. Consumed sources and
        # transferred call arguments are already dead; all other live lexical
        # resources and defers are cleaned exactly as on a normal return.
        for scope in reversed(self.cleanups):
            for entry in reversed(scope):self.cleanup(entry)
        self.emit(f'ret {target} {result}')
        self.start(success)
        return source[0],self.result(f'extractvalue {layout} {bits}, 1')
    def stmt(self,t,x):
        if t.text in ('let','var'):
            n,typ,e=x; self.validate_type(n,typ)
            if typ.endswith('[]'):raise Error(n,'slices cannot be stored in bindings')
            if borrowed_type(typ):raise Error(n,'borrowed views cannot be stored')
            ty,val=self.try_result(e,False) if e[0]=='try' else self.expr(e); self.need(e[1],ty,typ); self.binding(n,typ,val,t.text=='var')
        elif t.text=='=':
            n,e=x; ty,slot,mut=self.lookup(n)
            if not mut: raise Error(n,'cannot assign to immutable binding')
            if ty=='ptr': self.guard(n)
            actual,v=self.expr(e); self.need(e[1],actual,ty); self.emit(f'store {self.llvm(ty)} {v}, ptr {slot}')
        elif t.text=='field=':
            field,e=x;name=self.owner_token(field)
            if name is None:raise Error(field[1],'assignment requires a scalar field of a live owned struct')
            _,entry=self.binding_entry(name)
            if not isinstance(entry,tuple) or not record_value(entry[0]):raise Error(field[1],'only scalar owned struct fields may be assigned; cannot replace a resource')
            ty,slot,mutable=entry
            if not mutable:raise Error(field[1],'cannot assign through a read-only record borrow')
            actual,v=self.expr(e);self.need(e[1],actual,ty)
            self.binding_entry(name) # RHS must not have consumed the owning root.
            self.emit(f'store {self.llvm(ty)} {v}, ptr {slot}')
        elif t.text=='using':
            n,(move,payload)=x
            if n.text in self.env[-1]:raise Error(n,'duplicate binding')
            annotation=None
            if not move and payload[0]=='typed-owner':
                annotation,(move,payload)=payload[2]
            if move:
                old=self.owned(payload,same_scope=True);owner=self.transfer(old)
            elif payload[0]=='try':
                typ,value=self.try_result(payload,True)
                owner=self.unpack_record(n,typ,value) if typ in self.owned_records else self.unpack_leaf(n,typ,value)
            elif payload[0]=='record':owner=self.record_owner(n,payload)
            elif payload[0]=='call':
                result_type=self.owned_constructor_type(payload[1].text)
                if result_type:
                    owner=OwnedOutcome(self.owned_constructor(payload,result_type),result_type)
                else:
                    typ,call=self.function_call(payload[1],payload[2],owner_call=True)
                    if self.is_owned_outcome(typ):owner=OwnedOutcome(self.result(call),typ)
                    elif typ in self.owned_records:owner=self.unpack_record(n,typ,self.result(call))
                    else:raise Error(payload[1],'using requires an owned struct or owned outcome return')
            else:owner=self.allocate(n,payload[2] if payload[0]=='allocation' else payload)
            if annotation and self.owner_kind(owner)!=annotation:raise Error(n,'expected '+annotation+' owner')
            self.env[-1][n.text]=owner;self.cleanups[-1].append(owner)
        elif t.text=='free':
            owner=self.owned(x,same_scope=True)
            self.cleanup(owner);owner.state='freed'
        elif t.text=='index=':
            indexed,value=x
            base,index=indexed[2]
            name=self.owner_token(base)
            if name is None:raise Error(base[1],'expected a named writable buffer or mutable fixed array')
            _,target=self.binding_entry(name)
            if isinstance(target,(OwnedRecord,BorrowRecord,OwnedOutcome)):raise Error(name,'owned aggregate is not an indexed collection')
            if isinstance(target,(Owned,Borrow)):
                if isinstance(target,Owned):
                    self.live_owned(base[1],target)
                    if target.special:raise Error(base[1],"container cannot be indexed")
                    if target.mapping:raise Error(base[1],'map cannot be indexed; use map_put/map_get')
                    if target.item=='string_utf8':raise Error(base[1],'owning text vector cannot be indexed; use explicit textvec_pop_move')
                    if target.text:raise Error(base[1],'owned UTF-8 text cannot be modified by byte indexing')
                elif not target.mutable:raise Error(base[1],'cannot write through a read-only borrow')
                self.access(base[1],target,True)
                if isinstance(target,Owned) and target.vector:
                    it,i=self.expr(index);self.need(index[1],it,'u32')
                    ty,val=self.expr(value);self.need(value[1],ty,target.item)
                    slot,length=self.owner_view(target)
                    self.checked(self.result(f'icmp uge i32 {i}, {length}'))
                    addr=self.result(f'getelementptr {self.llvm(target.item)}, ptr {slot}, i32 {i}')
                    self.emit(f'store {self.llvm(target.item)} {val}, ptr {addr}')
                    return False
                item,slot,length=target.item,target.pointer,target.length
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
        elif t.text in ('break','continue'):
            if not self.loops:raise Error(t,t.text+' requires an enclosing while loop')
            check,end,depth=self.loops[-1]
            # Exit only lexical scopes belonging to the innermost loop.
            # Cleanup emits IR without changing the static state of sibling paths.
            for scope in reversed(self.cleanups[depth:]):
                for entry in reversed(scope):self.cleanup(entry)
            self.emit('br label %'+(end if t.text=='break' else check))
            return True
        elif t.text=='return':
            returning=None
            if x and x[0]=='move':
                name=x[2];_,returning=self.binding_entry(name)
                if isinstance(returning,OwnedOutcome):
                    self.owned(name,same_scope=True);ty=returning.kind;v=returning.value;returning.state='moved'
                else:
                    if not isinstance(returning,OwnedRecord):raise Error(name,'return move requires an owned struct or owned outcome')
                    self.live_owned(name,returning)
                    for member in returning.members.values():self.access(name,member,True)
                    ty=returning.kind;v=self.pack_record(returning);returning.state='moved'
            elif x and x[0]=='call' and self.owned_constructor_type(x[1].text):
                ty=self.owned_constructor_type(x[1].text);v=self.owned_constructor(x,ty)
            else:ty,v=self.expr(x) if x else ('unit','')
            self.need(t,ty,self.ret)
            for scope in reversed(self.cleanups):
                for entry in reversed(scope):self.cleanup(entry)
            self.emit(f'ret {self.llvm(ty)}'+(' '+v if ty!='unit' else ''))
            # This path terminates; restore compile-time state for sibling branches.
            if returning:returning.state='live'
            return True
        elif t.text=='match':
            value,ok,yes,err,no=x
            if value[0]=='move':
                owner=self.owned(value[2],same_scope=True)
                if not isinstance(owner,OwnedOutcome):raise Error(value[1],'match move requires an owned outcome')
                ty,result=owner.kind,owner.value;owner.state='moved'
            else:ty,result=self.expr(value)
            payload_types=outcome_types(ty)
            if not payload_types:raise Error(value[1],'expected outcome or typed outcome')
            layout=self.llvm(ty)
            tag=self.result(f'extractvalue {layout} {result}, 0')
            good=self.result(f'extractvalue {layout} {result}, 1')
            bad=good if ty==OUTCOME else self.result(f'extractvalue {layout} {result}, 2')
            a,b,end=self.label(),self.label(),self.label()
            self.emit(f'br i1 {tag}, label %{a}, label %{b}')
            self.start(a);da=self.block(yes,payload=(ok,good,payload_types[0]))
            if not da:self.emit('br label %'+end)
            self.start(b);db=self.block(no,payload=(err,bad,payload_types[1]))
            if not db:self.emit('br label %'+end)
            if da and db:return True
            self.start(end)
        elif t.text=='enum-match':
            value,arms=x;ty,enum=self.expr(value)
            if ty not in self.enums:raise Error(value[1],'enum match requires an enum value')
            variants=self.enums[ty];seen=set();cases=[]
            for pattern,body in arms:
                actual,number,payload=self.enum_variant(pattern)
                self.need(pattern[1],actual,ty)
                items=pattern[2][1]
                if payload is None and items is not None:raise Error(pattern[1],'enum variant has no payload to bind')
                if payload is not None and items is None:raise Error(pattern[1],'enum variant requires one payload binding')
                binder=None if items is None else items[0][1]
                if number in seen:raise Error(pattern[1],'duplicate enum match variant '+pattern[1].text)
                seen.add(number);cases.append((number,self.label(),body,payload,binder))
            missing=[name for name,(index,_) in variants.items() if str(index) not in seen]
            if missing:raise Error(t,'non-exhaustive enum match; missing '+', '.join(missing))
            tag=self.result(f'extractvalue {self.llvm(ty)} {enum}, 0') if ty in self.payload_enums else enum
            invalid,end=self.label(),self.label()
            self.emit(f'switch i32 {tag}, label %{invalid} [ '+ ' '.join(f'i32 {n}, label %{label}' for n,label,*_ in cases)+' ]')
            self.start(invalid);self.trap=True;self.emit('call void @llvm.trap()');self.emit('unreachable')
            all_done=True
            for _,label,body,payload,binder in cases:
                self.start(label);binding=None
                if payload is not None:
                    bits=self.result(f'extractvalue {self.llvm(ty)} {enum}, 1')
                    if self.llvm(payload)!='i64':bits=self.result(f'trunc i64 {bits} to {self.llvm(payload)}')
                    binding=(binder,bits,payload)
                done=self.block(body,payload=binding)
                if not done:self.emit('br label %'+end);all_done=False
            if all_done:return True
            self.start(end)
        elif t.text=='unsafe':
            self.unsafe+=1; done=self.block(x); self.unsafe-=1; return done
        elif t.text in ('while','if'):
            if t.text=='while':
                e,body=x; check,yes,end=self.label(),self.label(),self.label()
                self.emit('br label %'+check); self.start(check)
                self.repeated_condition=True
                try:ty,v=self.expr(e)
                finally:self.repeated_condition=False
                self.need(e[1],ty,'bool')
                self.emit(f'br i1 {v}, label %{yes}, label %{end}'); self.start(yes)
                self.loops.append((check,end,len(self.cleanups)))
                try:
                    if not self.block(body): self.emit('br label %'+check)
                finally:self.loops.pop()
                self.start(end)
            else:
                e,a,b=x; yes,no,end=self.label(),self.label(),self.label()
                ty,v=self.expr(e); self.need(e[1],ty,'bool')
                # The condition executes once; snapshot after it. Each
                # alternative compiles from exactly the same ownership state.
                snapshot=self.ownership_snapshot()
                self.emit(f'br i1 {v}, label %{yes}, label %{no}'); self.start(yes)
                da=self.block(a,scope_kind='if')
                left=[entry.state for _,entry,_ in snapshot]
                if not da:self.emit('br label %'+end)
                self.restore_ownership(snapshot)
                self.start(no); db=self.block(b,scope_kind='if')
                right=[entry.state for _,entry,_ in snapshot]
                if not db:self.emit('br label %'+end)
                self.join_ownership(t,snapshot,left,da,right,db)
                if da and db:return True
                self.start(end)
        else:
            if x[0]=='call' and x[1].text in self.funcs and any(ty in self.owned_records for _,ty in self.funcs[x[1].text][1]):
                ty,call=self.function_call(x[1],x[2],owner_call=True)
                if ty=='unit':self.emit(call)
            else:ty,_=self.expr(x)
            if ty!='unit': raise Error(t,'non-unit expression must be used')
        return False
    @staticmethod
    def float_constant(bits,typ):
        # LLVM float hex constants use the exact widened binary64 representation.
        if typ=='f32':
            value=struct.unpack('>f',bits.to_bytes(4,'big'))[0]
            bits=int.from_bytes(struct.pack('>d',value),'big')
        return f'0x{bits:016X}'

    def literal_float(self,t,negative=False):
        self.use_float(t)
        m=re.fullmatch(r'([0-9]+\.[0-9]+)(?:[eE]([+-]?[0-9]+))?(f32|f64)?',t.text)
        if not m or len(t.text)>256:
            raise Error(t,'invalid or oversized floating-point literal')
        exponent=int(m[2] or '0')
        if abs(exponent)>1000:raise Error(t,'floating-point exponent exceeds 1000')
        typ=m[3] or 'f64'
        fraction,exponent_bits=(23,8) if typ=='f32' else (52,11)
        bias=(1<<(exponent_bits-1))-1; emin=1-bias; emax=bias
        value=decimal.Decimal(m[1]+'e'+str(exponent))
        numerator,denominator=value.as_integer_ratio()
        sign=(1<<(fraction+exponent_bits)) if negative else 0
        if numerator==0:return typ,self.float_constant(sign,typ)
        # Exact rational conversion, ties-to-even in the destination precision.
        e=numerator.bit_length()-denominator.bit_length()
        below = numerator < (denominator<<e) if e>=0 else (numerator<<(-e)) < denominator
        if below:e-=1
        scale=fraction-max(e,emin)
        n,d=(numerator<<scale,denominator) if scale>=0 else (numerator,denominator<<(-scale))
        q,r=divmod(n,d)
        if 2*r>d or (2*r==d and q%2):q+=1
        if q>=1<<(fraction+1):q>>=1;e+=1
        if e>emax:raise Error(t,'floating-point literal overflows '+typ)
        if e<emin:
            bits=q # subnormal, or exactly the smallest normal on rounding carry
        else:
            bits=((e+bias)<<fraction)+(q-(1<<fraction))
        return typ,self.float_constant(sign|bits,typ)

    def float_cast(self,t,args):
        if len(args)!=1:raise Error(t,t.text+' expects exactly one numeric argument')
        source,value=self.expr(args[0]); dest=t.text[3:]
        if source not in INTEGERS and source not in FLOATS:raise Error(t,'numeric conversion requires integer or floating point')
        if dest not in FLOATS and source not in FLOATS:raise Error(t,'floating-to-integer conversion requires f32 or f64')
        self.use_float(t)
        if source==dest:return dest,value
        src,dst=self.llvm(source),self.llvm(dest)
        if dest in FLOATS:
            if source in INTEGERS:op='sitofp' if source[0]=='i' else 'uitofp'
            else:op='fpext' if source=='f32' else 'fptrunc'
            return dest,self.result(f'{op} {src} {value} to {dst}')
        # Precheck both ordered bounds before fptosi/fptoui (LLVM out-of-range is poison).
        low=-2147483648 if dest=='i32' else 0
        high=2147483648 if dest=='i32' else 4294967296
        def bound(n):return '0x'+struct.pack('>d',float(n)).hex().upper()
        lower=self.result(f'fcmp oge {src} {value}, {bound(low)}')
        upper=self.result(f'fcmp olt {src} {value}, {bound(high)}')
        valid=self.result(f'and i1 {lower}, {upper}')
        self.checked(self.result(f'xor i1 {valid}, 1'))
        op='fptosi' if dest=='i32' else 'fptoui'
        return dest,self.result(f'{op} {src} {value} to {dst}')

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
    def verify_worker(self,token):
        name=token.text
        if name not in self.funcs:raise Error(token,'parallel worker must name a function')
        _,args,ret,_,mode=self.funcs[name]
        if mode or [ty for _,ty in args]!=['u32'] or ret!='u32':
            raise Error(token,'parallel worker signature must be fn(u32) -> u32')
        active=set();done=set()
        pure={'task_cancelled','len','slice','widen_u32','widen_u64','narrow_u32','narrow_u8','widen_i32',
              'ok','err','task_first','task_second'}
        def visit(callee,where):
            if callee in active:raise Error(where,'parallel worker recursion is not supported')
            if callee in done:return
            if callee not in self.funcs:raise Error(where,'parallel worker calls an unsupported operation')
            n,args,ret,body,mode=self.funcs[callee]
            if mode=='extern':raise Error(where,'parallel worker cannot call external functions')
            def scalar_type(ty):
                return ty in INTEGERS or ty in ('bool','unit') or bool(outcome_types(ty) and all(t in INTEGERS or t=='bool' for t in outcome_types(ty)))
            if any(not scalar_type(ty) for _,ty in args) or not scalar_type(ret):
                raise Error(where,'parallel worker helper must use scalar or scalar outcome types')
            active.add(callee)
            def walk(node):
                if isinstance(node,list):
                    for item in node:walk(item)
                elif isinstance(node,tuple):
                    if len(node)==2 and isinstance(node[0],Token) and node[0].text in ('unsafe','using','free','defer'):
                        raise Error(node[0],'parallel worker cannot use unsafe, owned resources or deferred effects')
                    if len(node)==3 and isinstance(node[1],Token):
                        if node[0]=='borrow':raise Error(node[1],'parallel worker cannot borrow mutable/shared data')
                        if node[0]=='call':
                            target=node[1]
                            if target.text in self.structs:pass
                            elif target.text in pure or '$result$' in target.text:pass
                            elif target.text in self.funcs:visit(target.text,target)
                            else:raise Error(target,'parallel worker calls a non-pure operation')
                    for item in node:walk(item)
            walk(body)
            active.remove(callee);done.add(callee)
        visit(name,token)

    def enum_variant(self,e):
        _,variant,(typ,_)=e
        if typ.text not in self.enums:raise Error(typ,'unknown enum type '+typ.text)
        if variant.text not in self.enums[typ.text]:raise Error(variant,'unknown enum variant '+variant.text)
        index,payload=self.enums[typ.text][variant.text]
        return typ.text,str(index),payload

    def enum_value(self,e):
        ty,index,payload=self.enum_variant(e);items=e[2][1]
        if payload is None and items is not None:raise Error(e[1],'enum variant has no payload')
        if payload is not None and (items is None or len(items)!=1):raise Error(e[1],'enum variant requires one '+payload+' payload')
        if ty not in self.payload_enums:return ty,index
        bits='0'
        if payload is not None:
            actual,value=self.expr(items[0]);self.need(items[0][1],actual,payload)
            bits=value if self.llvm(payload)=='i64' else self.result(f'zext {self.llvm(payload)} {value} to i64')
        # Both fields always initialized; inactive variants have zero payload storage.
        return ty,self.pack(ty,[('u32',index),('u64',bits)])

    def expr(self,e):
        kind,t,x=e
        if kind=='enum':return self.enum_value(e)
        if kind=='record':raise Error(t,'owned struct construction requires using')
        if kind=='move':raise Error(t,'move is only allowed in an owned struct transfer')
        if kind=='borrow':raise Error(t,'borrow is only allowed as a direct argument to a borrowed parameter')
        if kind=='lit':
            if t.text in ('true','false'):return 'bool','1' if t.text=='true' else '0'
            if t.text.startswith('"'):raise Error(t,'string literals belong in std:io text calls or unsafe cstr("…")')
            return self.literal_float(t) if '.' in t.text else self.literal_int(t)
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
            name=self.owner_token(e)
            if name is not None:
                _,entry=self.binding_entry(name)
                if not isinstance(entry,tuple) or not record_value(entry[0]):raise Error(t,'owned resource fields cannot be copied as values')
                ty,slot,_=entry;return ty,self.result(f'load {self.llvm(ty)}, ptr {slot}')
            ty,val=self.expr(x)
            for i,(field,child) in enumerate(self.structs.get(ty,[])):
                if t.text==field.text:return child,self.result(f'extractvalue {self.llvm(ty)} {val}, {i}')
            raise Error(t,'unknown field '+t.text+' on '+ty)
        if kind=='index':
            base,index=x
            name=self.owner_token(base)
            if name is not None:
                _,owner=self.binding_entry(name)
                if isinstance(owner,Owned) and owner.vector:
                    self.live_owned(base[1],owner);self.access(base[1],owner)
                    if owner.special:raise Error(base[1],"container cannot be indexed")
                    if owner.mapping:raise Error(base[1],'map cannot be indexed; use map_get')
                    if owner.item=='string_utf8':raise Error(base[1],'owning text vector cannot be indexed; use explicit textvec_pop_move')
                    it,i=self.expr(index);self.need(index[1],it,'u32')
                    pointer,length=self.owner_view(owner)
                    self.checked(self.result(f'icmp uge i32 {i}, {length}'))
                    addr=self.result(f'getelementptr {self.llvm(owner.item)}, ptr {pointer}, i32 {i}')
                    return owner.item,self.result(f'load {self.llvm(owner.item)}, ptr {addr}')
            ty,p,length=self.view(base,with_owned=True)
            addr=self.index_address(ty,p,length,index)
            return ty,self.result(f'load {self.llvm(ty)}, ptr {addr}')
        if kind=='unary':
            if t.text=='-' and x[0]=='lit' and x[1].text[0].isdigit(): return self.literal_float(x[1],True) if '.' in x[1].text else self.literal_int(x[1],True)
            ty,v=self.expr(x)
            if t.text=='!':
                self.need(t,ty,'bool'); return ty,self.result(f'xor i1 {v}, 1')
            if ty in FLOATS:return ty,self.result(f'fneg {self.llvm(ty)} {v}')
            if ty not in INTEGERS or ty[0]!='i':raise Error(t,'negation needs a signed integer or floating point')
            return ty,self.result(f'sub {self.llvm(ty)} 0, {v}')
        if kind=='bin':
            a,b=x; ty,v=self.expr(a)
            if t.text in ('&&','||'):
                self.need(a[1],ty,'bool')
                left_block=self.current_block
                rhs,end=self.label(),self.label()
                left_true,left_false=(rhs,end) if t.text=='&&' else (end,rhs)
                self.emit(f'br i1 {v}, label %{left_true}, label %{left_false}')
                snapshot=self.ownership_snapshot()
                self.start(rhs)
                other,w=self.expr(b);self.need(b[1],other,'bool')
                # A skipped expression must not consume an affine owner.
                # Ordinary mutation/borrow calls remain allowed; static loans
                # and capabilities are checked even for a constant short-circuit.
                for name,entry,initial in snapshot:
                    if entry.state!=initial:
                        raise Error(t,'conditional right operand cannot consume owner '+name)
                right_block=self.current_block
                self.emit('br label %'+end)
                self.start(end)
                short='0' if t.text=='&&' else '1'
                return 'bool',self.result(f'phi i1 [ {short}, %{left_block} ], [ {w}, %{right_block} ]')
            other,w=self.expr(b); self.need(t,other,ty)
            if ty in self.enums:
                if t.text not in ('==','!='):raise Error(t,'enum values support only equality and inequality')
                op='eq' if t.text=='==' else 'ne'
                if ty not in self.payload_enums:return 'bool',self.result(f'icmp {op} i32 {v}, {w}')
                layout=self.llvm(ty)
                at=self.result(f'extractvalue {layout} {v}, 0');bt=self.result(f'extractvalue {layout} {w}, 0')
                av=self.result(f'extractvalue {layout} {v}, 1');bv=self.result(f'extractvalue {layout} {w}, 1')
                tags=self.result(f'icmp eq i32 {at}, {bt}');bits=self.result(f'icmp eq i64 {av}, {bv}')
                equal=self.result(f'and i1 {tags}, {bits}')
                return 'bool',equal if op=='eq' else self.result(f'xor i1 {equal}, 1')
            if ty in FLOATS:
                ops={'+':'fadd','-':'fsub','*':'fmul','/':'fdiv'}
                if t.text in ops:return ty,self.result(f'{ops[t.text]} {self.llvm(ty)} {v}, {w}')
                codes={'==':'oeq','!=':'une','<':'olt','>':'ogt','<=':'ole','>=':'oge'}
                if t.text in codes:return 'bool',self.result(f'fcmp {codes[t.text]} {self.llvm(ty)} {v}, {w}')
                raise Error(t,'operator is not defined for '+ty)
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
        if t.text in ('to_f32','to_f64','to_i32','to_u32'):return self.float_cast(t,x)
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
        if t.text in CHANNELS:
            if len(x)!=CHANNELS[t.text]:raise Error(t,'invalid channel argument count')
            if self.target.split('-')[0] not in ('x86_64','aarch64','arm64'):
                raise Error(t,'channels require a 64-bit hosted target')
            self.parallel=True
            args=[]
            for arg in x:
                ty,val=self.expr(arg);self.need(arg[1],ty,'u32')
                args.append('i32 '+val)
            receive=t.text in ('channel_receive','channel_wait','channel_timeout')
            if receive:
                output=self.spill('u32','0')
                args.append('ptr '+output)
            status=self.result(f'call i32 @moraine_task_{t.text}({", ".join(args)})')
            if t.text=='task_cancelled':return 'bool',self.result(f'icmp ne i32 {status}, 0')
            if not receive:return ('u32' if t.text=='channel_open' else 'i32'),status
            return self.channel_result(status,output)
        if t.text in ('parallel_map','parallel_until','parallel_pipe'):
            first=''
            if t.text=='parallel_pipe':
                if len(x)!=5 or x[0][0]!='name':raise Error(t,'parallel_pipe expects two workers, input, output and capacity')
                self.verify_worker(x[0][1])
                first=f'ptr @{x[0][1].text}, '
                x=x[1:]
            cancel=t.text=='parallel_until'
            if len(x)!=(5 if cancel else 4) or x[0][0]!='name':
                raise Error(t,t.text+' expects a named worker, shared u32 input, exclusive u32 output and worker count'+(', then a u32 cancellation value' if cancel else ''))
            self.verify_worker(x[0][1])
            if self.target.split('-')[0] not in ('x86_64','aarch64','arm64'):
                raise Error(t,'parallel_map supports 64-bit hosted targets only')
            self.parallel=True;keys=[]
            try:
                source,inputs=self.acquire(x[1],borrow_type('u32',False));keys.append(id(source))
                dest,outputs=self.acquire(x[2],borrow_type('u32',True));keys.append(id(dest))
                ty,workers=self.expr(x[3]);self.need(x[3][1],ty,'u32')
                ip=self.result(f'extractvalue {{ ptr, i32 }} {inputs}, 0')
                count=self.result(f'extractvalue {{ ptr, i32 }} {inputs}, 1')
                op=self.result(f'extractvalue {{ ptr, i32 }} {outputs}, 0')
                length=self.result(f'extractvalue {{ ptr, i32 }} {outputs}, 1')
                extra=''
                if cancel:
                    ty,sentinel=self.expr(x[4]);self.need(x[4][1],ty,'u32')
                    extra=f', i32 {sentinel}'
                status=self.result(f'call i32 @moraine_task_{t.text}({first}ptr @{x[0][1].text}, ptr {ip}, i32 {count}, ptr {op}, i32 {length}, i32 {workers}{extra})')
            finally:
                for key in reversed(keys):
                    self.loans[key].pop()
                    if not self.loans[key]:del self.loans[key]
            ok=self.result(f'icmp eq i32 {status}, 0')
            error=self.result(f'trunc i32 {status} to i8')
            result=self.result(f'select i1 {ok}, i32 {count}, i32 0')
            typ='outcome<u32,u8>';return typ,self.pack(typ,[('bool',ok),('u32',result),('u8',error)])
        if t.text in ('parallel2','task_submit','task_start','task_schedule'):
            if len(x)!=3 or x[0][0]!='name':raise Error(t,t.text+' expects a named worker and two u32 values')
            self.verify_worker(x[0][1])
            if self.target.split('-')[0] not in ('x86_64','aarch64','arm64'):
                raise Error(t,'parallel2 supports 64-bit hosted targets only')
            self.parallel=True
            left,a=self.expr(x[1]);self.need(x[1][1],left,'u32')
            right,b=self.expr(x[2]);self.need(x[2][1],right,'u32')
            if t.text in ('task_start','task_schedule'):
                output=self.spill('u32','0')
                status=self.result(f'call i32 @moraine_{t.text}(ptr @{x[0][1].text}, i32 {a}, i32 {b}, ptr {output})')
                return self.channel_result(status,output)
            if t.text=='task_submit':
                return 'i32',self.result(f'call i32 @moraine_task_submit(ptr @{x[0][1].text}, i32 {a}, i32 {b})')
            output=self.spill('u64','0')
            status=self.result(f'call i32 @moraine_task_parallel2(ptr @{x[0][1].text}, i32 {a}, i32 {b}, ptr {output})')
            ok=self.result(f'icmp eq i32 {status}, 0')
            error=self.result(f'trunc i32 {status} to i8')
            packed=self.result(f'load i64, ptr {output}')
            return 'outcome<u64,u8>',self.pack('outcome<u64,u8>',[('bool',ok),('u64',packed),('u8',error)])
        if t.text in ('task_first','task_second'):
            if len(x)!=1:raise Error(t,'task result accessor expects one u64 pair')
            ty,pair=self.expr(x[0]);self.need(x[0][1],ty,'u64')
            if t.text=='task_second':pair=self.result(f'lshr i64 {pair}, 32')
            return 'u32',self.result(f'trunc i64 {pair} to i32')
        if t.text=='map_contains':
            typ,bits=self.map_call(Token('map_get',t.pos,t.origin),x)
            return 'bool',self.result(f'extractvalue {self.llvm(typ)} {bits}, 0')
        if t.text in ('vec_remove_at','vec_contains'):
            if len(x)!=2 or self.owner_token(x[0]) is None:raise Error(t,'expected vector and argument')
            owner=self.owned(self.owner_token(x[0]))
            if not isinstance(owner,Owned) or not owner.vector or owner.text or owner.mapping or owner.special:raise Error(t,'expected vector')
            self.access(t,owner,t.text=='vec_remove_at')
            text=owner.item=='string_utf8'
            if t.text=='vec_remove_at':
                ty,index=self.expr(x[1]);self.need(x[1][1],ty,'u32')
                args=f'i32 {index}'
            elif text:
                if x[1][0]=='lit' and x[1][1].text.startswith('"'):
                    ptr,n=self.utf8_literal(x[1],4096)
                else:
                    source=self.owner_token(x[1])
                    if source is None:raise Error(t,'expected text literal or named string')
                    item=self.owned(source)
                    if not isinstance(item,Owned) or not item.text:raise Error(t,'expected string_utf8')
                    ptr,n=self.owner_view(item)
                args=f'ptr {ptr}, i32 {n}'
            else:
                ty,value=self.expr(x[1]);self.need(x[1][1],ty,owner.item)
                args='ptr '+self.spill(ty,value)
            if not text:args+=f', i32 {INTEGERS[owner.item]//8}'
            fn='moraine_'+('text' if text else '')+t.text
            status=self.result(f'call i32 @{fn}(ptr {owner.pointer}, {args})')
            return 'bool',self.result(f'icmp ne i32 {status}, 0')
        if t.text in ('map_put','map_get','map_remove','map_clear','map_next','map_key','set_insert'):
            return self.map_call(t,x)
        if t.text in ('str_append','str_append_slice','str_scalars','str_clear'):
            return self.string_call(t,x)
        if t.text in ('textvec_copy_at','textvec_replace_move'):
            if len(x)!=3 or self.owner_token(x[0]) is None or self.owner_token(x[2]) is None:
                raise Error(t,'expected text vector, u32 index and named text owner')
            ty,index=self.expr(x[1]);self.need(x[1][1],ty,'u32')
            queue=self.owned(self.owner_token(x[0]))
            text=self.owned(self.owner_token(x[2]))
            if not isinstance(queue,Owned) or queue.item!='string_utf8' or not isinstance(text,Owned) or not text.text:
                raise Error(t,'expected vec<string_utf8> and string_utf8')
            self.access(t,queue,t.text=='textvec_replace_move');self.access(t,text,True)
            status=self.result(f'call i32 @moraine_{t.text}(ptr {queue.pointer}, i32 {index}, ptr {text.pointer})')
            return 'bool',self.result(f'icmp ne i32 {status}, 0')
        if t.text in ('textvec_push_move','textvec_pop_move','textvec_at_len','textvec_payload_capacity'):
            if len(x)!=(1 if t.text=='textvec_payload_capacity' else 2) or self.owner_token(x[0]) is None:
                raise Error(t,'textvec operation requires a named owning text vector')
            queue=self.owned(self.owner_token(x[0]))
            if not isinstance(queue,Owned) or queue.item!='string_utf8':raise Error(t,'expected vec<string_utf8>')
            transfer=t.text in ('textvec_push_move','textvec_pop_move')
            self.access(t,queue,transfer);slot=queue.pointer
            if t.text=='textvec_payload_capacity':
                bits=self.result(f'load {self.owner_layout(TEXT_VECTOR)}, ptr {slot}')
                return 'u32',self.result(f'extractvalue {self.owner_layout(TEXT_VECTOR)} {bits}, 3')
            if transfer:
                if self.owner_token(x[1]) is None:raise Error(x[1][1],'explicit text transfer requires a live named text owner, not move expression')
                text=self.owned(self.owner_token(x[1]))
                if not isinstance(text,Owned) or not text.text:raise Error(x[1][1],'text transfer requires string_utf8')
                self.access(t,text,True)
                status=self.result(f'call i32 @moraine_{t.text}(ptr {slot}, ptr {text.pointer})')
                return 'bool',self.result(f'icmp ne i32 {status}, 0')
            ty,index=self.expr(x[1]);self.need(x[1][1],ty,'u32')
            output=self.spill('u32','0')
            status=self.result(f'call i32 @moraine_textvec_at_len(ptr {slot}, i32 {index}, ptr {output})')
            tag=self.result(f'icmp ne i32 {status}, 0');value=self.result(f'load i32, ptr {output}')
            error=self.result(f'select i1 {tag}, i8 0, i8 1')
            typ='outcome<u32,u8>';return typ,self.pack(typ,[('bool',tag),('u32',value),('u8',error)])
        if t.text in ('heap_peek','box_get','box_set','box_take','heap_push','heap_take','vec_push','vec_pop','vec_take','vec_reserve','vec_clear','vec_capacity'):
            binary=t.text in ('box_set','heap_push','vec_push','vec_reserve')
            if len(x)!=(2 if binary else 1) or self.owner_token(x[0]) is None:raise Error(t,'expected a named owned vector')
            owner=self.owned(self.owner_token(x[0]))
            if not owner.vector or owner.text or owner.mapping:raise Error(t,'expected vector, not fixed owned buffer or UTF-8 text')
            if t.text=='heap_peek' and owner.special!='priority':raise Error(t,'expected priority queue')
            if t.text.startswith('box_') and owner.special!='box':
                raise Error(t,'expected a unique box')
            if owner.special and not ((owner.special=='priority' and t.text in ('heap_push','heap_take','heap_peek'))
                                      or (owner.special=='box' and t.text.startswith('box_'))):
                raise Error(t,'operation not allowed on '+owner.special)
            self.access(t,owner,t.text not in ('vec_capacity','box_get','heap_peek'))
            slot=owner.pointer
            if t.text=='vec_capacity':
                layout=self.owner_layout(TEXT_VECTOR) if owner.item=='string_utf8' else self.owner_layout('vec_u8')
                descriptor=self.result(f'load {layout}, ptr {slot}')
                return 'u32',self.result(f'extractvalue {layout} {descriptor}, 2')
            if owner.item=='string_utf8':
                if t.text=='vec_clear':self.emit(f'call i32 @moraine_textvec_clear(ptr {slot})');return 'unit',''
                if t.text!='vec_reserve':raise Error(t,'owning text vector requires textvec_push_move or textvec_pop_move')
                ty,size=self.expr(x[1]);self.need(x[1][1],ty,'u32')
                status=self.result(f'call i32 @moraine_textvec_reserve(ptr {slot}, i32 {size})')
                return 'bool',self.result(f'icmp ne i32 {status}, 0')
            if t.text=='vec_clear':
                address=self.result(f'getelementptr {{ ptr, i32, i32 }}, ptr {slot}, i32 0, i32 1')
                self.emit(f'store i32 0, ptr {address}');return 'unit',''
            width=INTEGERS[owner.item]//8
            sign=int(owner.item.startswith('i'))
            if t.text=='box_set':
                ty,val=self.expr(x[1]);self.need(x[1][1],ty,owner.item)
                value=self.spill(owner.item,val)
                status=self.result(f'call i32 @moraine_box_set(ptr {slot}, ptr {value}, i32 {width})')
                return 'bool',self.result(f'icmp ne i32 {status}, 0')
            if t.text=='heap_push':
                ty,val=self.expr(x[1]);self.need(x[1][1],ty,owner.item)
                value=self.spill(owner.item,val)
                status=self.result(f'call i32 @moraine_heap_push(ptr {slot}, ptr {value}, i32 {width}, i32 {sign})')
                return 'bool',self.result(f'icmp ne i32 {status}, 0')
            if t.text in ('vec_pop','vec_take','heap_take','heap_peek','box_get','box_take'):
                if t.text=='vec_pop' and owner.item=='u8':
                    value=self.result(f'call i32 @moraine_vec_pop(ptr {slot})')
                    tag=self.result(f'icmp sge i32 {value}, 0')
                    payload=self.result(f'select i1 {tag}, i32 {value}, i32 1')
                    return OUTCOME,self.pack(OUTCOME,[('bool',tag),('i32',payload)])
                llvm=self.llvm(owner.item);output=self.spill(owner.item,'0')
                if t.text in ('box_get','heap_peek'):
                    status=self.result(f'call i32 @moraine_box_get(ptr {slot}, ptr {output}, i32 {width})')
                elif t.text=='heap_take':
                    status=self.result(f'call i32 @moraine_heap_take(ptr {slot}, ptr {output}, i32 {width}, i32 {sign})')
                elif t.text=='vec_pop' and owner.item in ('i32','u32'):
                    status=self.result(f'call i32 @moraine_vec32_pop(ptr {slot}, ptr {output})')
                else:status=self.result(f'call i32 @moraine_vec_pop_t(ptr {slot}, ptr {output}, i32 {width})')
                tag=self.result(f'icmp ne i32 {status}, 0')
                value=self.result(f'load {llvm}, ptr {output}')
                error=self.result(f'select i1 {tag}, i8 0, i8 1')
                typ=f'outcome<{owner.item},u8>'
                return typ,self.pack(typ,[('bool',tag),(owner.item,value),('u8',error)])
            ty,val=self.expr(x[1])
            if t.text=='vec_push':
                self.need(x[1][1],ty,owner.item)
                if owner.item=='u8':val=self.result(f'zext i8 {val} to i32')
            else:self.need(x[1][1],ty,'u32')
            if owner.item in ('u8','i32','u32'):
                runtime=t.text if owner.item=='u8' else t.text.replace('vec_','vec32_')
                status=self.result(f'call i32 @moraine_{runtime}(ptr {slot}, i32 {val})')
            elif t.text=='vec_push':
                value=self.spill(owner.item,val)
                status=self.result(f'call i32 @moraine_vec_push_t(ptr {slot}, ptr {value}, i32 {width})')
            else:status=self.result(f'call i32 @moraine_vec_reserve_t(ptr {slot}, i32 {val}, i32 {width})')
            return 'bool',self.result(f'icmp ne i32 {status}, 0')
        if t.text=='buffer_ok':
            if len(x)!=1 or self.owner_token(x[0]) is None:raise Error(t,'buffer_ok expects one named owned buffer')
            owner=self.owned(self.owner_token(x[0]))
            return ('bool','true') if owner.vector else ('bool',self.result(f'icmp ne ptr {owner.pointer}, null'))
        if '$result$' in t.text:
            constructor,signature=t.text.split('$result$',1)
            good,bad=signature.split('$')
            if self.owned_constructor_type(t.text):raise Error(t,'owned outcome constructor requires using or return')
            if len(x)!=1:raise Error(t,'typed outcome constructor expects one payload')
            ty,val=self.expr(x[0]); self.need(x[0][1],ty,good if constructor=='ok' else bad)
            result=f'outcome<{good},{bad}>'
            self.validate_type(t,result)
            return result,self.pack(result,[('bool','1' if constructor=='ok' else '0'),
                                          (good,val if constructor=='ok' else 'zeroinitializer'),
                                          (bad,val if constructor=='err' else 'zeroinitializer')])
        if t.text in ('ok','err'):
            if len(x)!=1:raise Error(t,'outcome constructor expects one i32')
            ty,val=self.expr(x[0]);self.need(x[0][1],ty,'i32')
            return OUTCOME,self.pack(OUTCOME,[('bool','1' if t.text=='ok' else '0'),('i32',val)])
        if t.text=='len':
            if len(x)!=1:raise Error(t,'len expects one array, slice, owned buffer or borrowed view')
            name=self.owner_token(x[0])
            if name is not None:
                _,owner=self.binding_entry(name)
                if isinstance(owner,Owned) and (owner.mapping or owner.special or owner.item=='string_utf8'):
                    self.live_owned(x[0][1],owner);self.access(x[0][1],owner)
                    return 'u32',self.owner_view(owner)[1]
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

    def channel_result(self,status,output):
        ok=self.result(f'icmp eq i32 {status}, 0')
        error=self.result(f'trunc i32 {status} to i8')
        value=self.result(f'load i32, ptr {output}')
        typ='outcome<u32,u8>'
        return typ,self.pack(typ,[('bool',ok),('u32',value),('u8',error)])

    def map_call(self,t,x):
        count={'map_put':3,'map_get':2,'map_remove':2,'map_clear':1,'map_next':2,'map_key':2,'set_insert':2}[t.text]
        if not x or self.owner_token(x[0]) is None:raise Error(t,'expected named owned map and key/value arguments')
        owner=self.owned(self.owner_token(x[0]))
        if not owner.mapping:raise Error(t,'expected owned map')
        if owner.textmap and t.text in ('map_next','map_key','set_insert'):
            raise Error(t,'expected map_u32_u32')
        if owner.textmap:return self.textmap_call(t,x,owner)
        if len(x)!=count:raise Error(t,'expected named owned map and u32 key/value arguments')
        self.access(t,owner,t.text not in ('map_get','map_key','map_next'))
        if t.text=='map_clear':
            self.emit(f'call i32 @moraine_map_clear(ptr {owner.pointer})');return 'unit',''
        ty,key=self.expr(x[1]);self.need(x[1][1],ty,'u32')
        if t.text in ('map_next','set_insert'):
            result=self.result(f'call i32 @moraine_{t.text}(ptr {owner.pointer}, i32 {key})')
            if t.text=='map_next':return 'u32',result
            return 'bool',self.result(f'icmp ne i32 {result}, 0')
        if t.text=='map_put':
            ty,val=self.expr(x[2]);self.need(x[2][1],ty,'u32')
            status=self.result(f'call i32 @moraine_map_put(ptr {owner.pointer}, i32 {key}, i32 {val})')
            return 'bool',self.result(f'icmp ne i32 {status}, 0')
        output=self.temp();self.alloc.append(f'  {output} = alloca i32');self.emit(f'store i32 0, ptr {output}')
        status=self.result(f'call i32 @moraine_{t.text}(ptr {owner.pointer}, i32 {key}, ptr {output})')
        tag=self.result(f'icmp ne i32 {status}, 0');value=self.result(f'load i32, ptr {output}')
        error=self.result(f'select i1 {tag}, i8 0, i8 1');typ='outcome<u32,u8>'
        return typ,self.pack(typ,[('bool',tag),('u32',value),('u8',error)])

    def utf8_literal(self,arg,limit):
        try:data=json.loads(arg[1].text).encode('utf-8')
        except (ValueError,UnicodeError):raise Error(arg[1],'invalid UTF-8 string literal') from None
        if len(data)>limit:raise Error(arg[1],f'UTF-8 literal exceeds {limit} bytes')
        n=len(data);data+=bytes([0]);pointer='@.str.'+str(len(self.globals))
        encoded=''.join(chr(92)+f'{byte:02X}' for byte in data)
        self.globals.append(f'{pointer} = private unnamed_addr constant [{len(data)} x i8] c"{encoded}", align 1')
        return pointer,n

    def textmap_call(self,t,x,owner):
        self.access(t,owner,t.text not in ('map_get','map_key','map_next'))
        if t.text=='map_clear':
            if len(x)!=1:raise Error(t,'map_clear expects one map')
            self.emit(f'call i32 @moraine_textmap_clear(ptr {owner.pointer})');return 'unit',''
        put=t.text=='map_put';literal=len(x)>=2 and x[1][0]=='lit' and x[1][1].text.startswith('"')
        expected=(3 if put else 2)+(0 if literal else 1)
        if len(x)!=expected:raise Error(t,'text map expects literal key or borrow plus byte count, and u32 value for put')
        self.loans.setdefault(id(owner),[]).append(t.text!='map_get')
        source=None
        try:
            if literal:pointer,n=self.utf8_literal(x[1],4096)
            else:
                source,view=self.acquire(x[1],borrow_type('u8',False))
                pointer=self.result(f'extractvalue {{ ptr, i32 }} {view}, 0')
                length=self.result(f'extractvalue {{ ptr, i32 }} {view}, 1')
                ty,n=self.expr(x[2]);self.need(x[2][1],ty,'u32')
            if put:
                ty,v=self.expr(x[-1]);self.need(x[-1][1],ty,'u32');last=f'i32 {v}'
            else:
                output=self.temp();self.alloc.append(f'  {output} = alloca i32');self.emit(f'store i32 0, ptr {output}');last=f'ptr {output}'
            call=f'call i32 @moraine_text{t.text}(ptr {owner.pointer}, ptr {pointer}, i32 {n}, {last})'
            if literal:status=self.result(call)
            else:
                valid=self.result(f'icmp ule i32 {n}, {length}')
                yes,no,end=self.label(),self.label(),self.label()
                self.emit(f'br i1 {valid}, label %{yes}, label %{no}');self.start(yes)
                actual=self.result(call);self.emit('br label %'+end);self.start(no);self.emit('br label %'+end);self.start(end)
                status=self.result(f'phi i32 [{actual}, %{yes}], [-1, %{no}]')
            tag=self.result(f'icmp eq i32 {status}, 1')
            if put:return 'bool',tag
            value=self.result(f'load i32, ptr {output}')
            invalid=self.result(f'icmp slt i32 {status}, 0')
            failure=self.result(f'select i1 {invalid}, i8 2, i8 1')
            error=self.result(f'select i1 {tag}, i8 0, i8 {failure}')
            typ='outcome<u32,u8>';return typ,self.pack(typ,[('bool',tag),('u32',value),('u8',error)])
        finally:
            for entry in ([source] if source is not None else [])+[owner]:
                key=id(entry);self.loans[key].pop()
                if not self.loans[key]:del self.loans[key]

    def string_call(self,t,x):
        name=t.text
        if not x or self.owner_token(x[0]) is None:raise Error(t,'expected a named owned UTF-8 text')
        dest=self.owned(self.owner_token(x[0]))
        if not dest.text:raise Error(t,'expected owned UTF-8 text, not a byte or integer vector')
        if name in ('str_scalars','str_clear'):
            if len(x)!=1:raise Error(t,'expected one owned UTF-8 text')
            if name=='str_scalars':
                pointer,length=self.owner_view(dest)
                return 'u32',self.result(f'call i32 @moraine_str_scalars(ptr {pointer}, i32 {length})')
            self.access(t,dest,True)
            address=self.result(f'getelementptr {{ ptr, i32, i32 }}, ptr {dest.pointer}, i32 0, i32 1')
            self.emit(f'store i32 0, ptr {address}')
            return 'unit',''
        self.access(t,dest,True)
        literal=len(x)==2 and x[1][0]=='lit' and x[1][1].text.startswith('"')
        slicing=name=='str_append_slice'
        if (slicing and len(x)!=4) or (not slicing and not literal and len(x)!=3):
            raise Error(t,'str_append expects text and literal or borrow plus byte count; str_append_slice expects text, borrow, scalar start and count')
        self.loans.setdefault(id(dest),[]).append(True)
        source=None
        try:
            if literal:
                pointer,n=self.utf8_literal(x[1],1048576)
                status=self.result(f'call i32 @moraine_str_append(ptr {dest.pointer}, ptr {pointer}, i32 {n})')
            else:
                source,view=self.acquire(x[1],borrow_type('u8',False))
                pointer=self.result(f'extractvalue {{ ptr, i32 }} {view}, 0')
                length=self.result(f'extractvalue {{ ptr, i32 }} {view}, 1')
                ty,start=self.expr(x[2]);self.need(x[2][1],ty,'u32')
                if slicing:
                    ty,count=self.expr(x[3]);self.need(x[3][1],ty,'u32')
                    status=self.result(f'call i32 @moraine_str_append_slice(ptr {dest.pointer}, ptr {pointer}, i32 {length}, i32 {start}, i32 {count})')
                else:
                    # A count larger than the borrowed storage is rejected, never read.
                    valid=self.result(f'icmp ule i32 {start}, {length}')
                    yes,no,end=self.label(),self.label(),self.label()
                    self.emit(f'br i1 {valid}, label %{yes}, label %{no}')
                    self.start(yes);append=self.result(f'call i32 @moraine_str_append(ptr {dest.pointer}, ptr {pointer}, i32 {start})');self.emit('br label %'+end)
                    self.start(no);self.emit('br label %'+end);self.start(end)
                    status=self.result(f'phi i32 [{append}, %{yes}], [0, %{no}]')
            return 'bool',self.result(f'icmp ne i32 {status}, 0')
        finally:
            for entry in ([source] if source is not None else [])+[dest]:
                key=id(entry);self.loans[key].pop()
                if not self.loans[key]:del self.loans[key]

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

    def owned_constructor(self,expression,typ):
        _,t,args=expression
        if len(args)!=1:raise Error(t,'owned outcome constructor expects one payload')
        self.validate_type(t,typ,signature=True)
        kind,bad=outcome_types(typ);child=self.result_payload_layout(kind)
        layout=self.llvm(typ);success=t.text.startswith('ok$')
        if success:
            arg=args[0]
            if arg[0]!='move':raise Error(arg[1],'owned outcome success requires explicit move of '+kind)
            owner=self.owned(arg[2],same_scope=True)
            if self.owner_kind(owner)!=kind:raise Error(arg[1],'owned outcome success requires '+kind+', found '+self.owner_kind(owner))
            bits=self.pack_record(owner) if kind in self.owned_records else self.pack_leaf(owner,kind)
            owner.state='moved'
            value=self.result(f'insertvalue {layout} zeroinitializer, i1 1, 0')
            return self.result(f'insertvalue {layout} {value}, {child} {bits}, 1')
        ty,error=self.expr(args[0]);self.need(args[0][1],ty,bad)
        return self.result(f'insertvalue {layout} zeroinitializer, {self.llvm(bad)} {error}, 2')

    def function_call(self,t,x,deferred=False,owner_call=False):
        if t.text not in self.funcs: raise Error(t,'unknown function '+t.text)
        _,params,ret,_,mode=self.funcs[t.text]
        if mode=='extern':self.guard(t)
        if len(params)!=len(x):raise Error(t,f'expected {len(params)} arguments, found {len(x)}')
        if deferred and any(borrowed_type(want) for _,want in params):
            raise Error(t,'defer cannot retain borrowed arguments')
        owned_signature=ret in self.owned_records or self.is_owned_outcome(ret) or any(want in self.owned_records for _,want in params)
        if deferred and any(self.is_owned_outcome(want) for _,want in params):raise Error(t,'defer cannot consume an owned outcome')
        if owned_signature and (not owner_call or deferred):raise Error(t,'owned struct calls require using or a standalone unit call')
        args=[];acquired=[]
        try:
            for (_,want),a in zip(params,x):
                if self.is_owned_outcome(want):
                    if a[0]!='move':raise Error(a[1],'owned outcome parameter requires explicit move')
                    owner=self.owned(a[2],same_scope=True)
                    if not isinstance(owner,OwnedOutcome) or owner.kind!=want:raise Error(a[1],'expected owned outcome '+want)
                    v=owner.value;owner.state='moved'
                elif want in self.owned_records:
                    if a[0]!='move':raise Error(a[1],'owned struct parameter requires explicit move')
                    owner=self.owned(a[2],same_scope=True)
                    if not isinstance(owner,OwnedRecord) or owner.kind!=want:raise Error(a[1],'owned struct parameter expects '+want)
                    v=self.pack_record(owner)
                    owner.state='moved'
                elif record_borrow(want):
                    keys,v=self.acquire_record(a,want);acquired.extend(keys)
                elif want in BORROWS or container_view(want):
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
        library=template in ('library','c-library')
        entry='lib.mor' if library else 'main.mor'
        config={'version':1,'name':name,'package_version':'0.1.0','entry':entry,'capabilities':['stdout'] if template=='starter' else []}
        program='pub fn answer() -> i32 {\n    return 42;\n}\n' if library else 'export fn main() -> i32 {\n    return 0;\n}\n'
        if template=='c-library':
            prefix=name.replace('-','_')
            program=f'export fn {prefix}_abi_version() -> u32 {{ return 1u32; }}\nexport fn {prefix}_answer() -> i32 {{ return 42; }}\n'
        if template=='starter':
            program=('import io "std:io";\n'
                     'export fn moraine_main(argc: i32) -> i32 {\n'
                     '    if argc != 1 {\n        return 2;\n    }\n'
                     '    if io.println("Moraine SDK ready") != 0 {\n        return 3;\n    }\n'
                     '    return 0;\n}\n')
            config['tests']=[{'name':'starter-output','args':[],'exit':0,'stdout':'Moraine SDK ready\n'}]
        guide=f'# {name}\n\nRun `moraine project check --project .`.\n'
        if template=='c-library':guide+= '\nRun `moraine project lock --project .`, then `moraine project build --library --locked --project .`. The printed .a path has a sibling .h and abi.json.\n'
        for filename,content in (
            ('moraine.json',json.dumps(config,indent=2)+'\n'),(entry,program),
            ('README.md',guide),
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


def build_c_library(root,source,config,package_graph,shared=False):
    """Pure, prefix-namespaced C ABI archive or shared library; no runtime or external symbols."""
    from moraine_packages import canonical,digest,safe_read,VERSION as PACKAGE_VERSION
    from moraine_capabilities import enforce
    if config.get('capabilities')!=[]:
        raise ValueError('C library requires explicit empty capabilities')
    version=config.get('package_version')
    if not isinstance(version,str) or not PACKAGE_VERSION.fullmatch(version):
        raise ValueError('C library requires exact package_version')
    name=config['name'];prefix=name.replace('-','_');target=host_triple()
    if not (target.startswith(('x86_64-','aarch64-','arm64-')) and ('-apple-' in target or '-linux' in target)):
        raise ValueError('C library supports native x86_64/aarch64 macOS or Linux')
    modules=Modules(source,profile='core',package_graph=package_graph)
    parsed=modules.parse(source);compiler=Compiler(parsed,target);ir=compiler.compile()
    enforce(modules,parsed,package_graph);check_profile(compiler,'core')
    exports=[]
    scalar={'i32','u32','i64','u64','f32','f64'}
    for symbol,(_,args,ret,_,mode) in compiler.funcs.items():
        if mode!='export':continue
        if not symbol.startswith(prefix+'_') or symbol==prefix+'_':
            raise ValueError('C library export must use project prefix '+prefix+'_: '+symbol)
        if ret not in scalar|{'unit'} or any(ty not in scalar for _,ty in args):
            raise ValueError('C library exports support only i32/u32/i64/u64/f32/f64 and unit result: '+symbol)
        exports.append({'name':symbol,'parameters':[ty for _,ty in args],'result':ret})
    if not exports:raise ValueError('C library requires at least one export')
    guard='MORAINE_'+prefix.upper()+'_CABI_H'
    header=('#ifndef '+guard+'\n#define '+guard+'\n#define '+guard+'_FORMAT 1\n'+
            '#define '+guard+'_PACKAGE_VERSION "'+version+'"\n'+compiler.header()+'#endif\n').encode()
    build=root/'.moraine';build.mkdir(mode=0o700,exist_ok=True)
    if build.is_symlink() or not build.is_dir():raise ValueError('project build directory must be a real directory')
    with tempfile.TemporaryDirectory(prefix='.cabi-build-',dir=build) as work:
        work=Path(work);module=work/'module.ll';module.write_text(ir,encoding='utf-8')
        obj=work/'module.o';llvm_library=os.environ.get('MORAINE_LLVM_LIBRARY')
        if llvm_library:
            if not sys.platform.startswith('linux'):raise ValueError('MORAINE_LLVM_LIBRARY is supported on Linux only')
            from moraine_llvm import emit_object
            emit_object(llvm_library,module,obj,target,pic=True)
        else:
            result=subprocess.run(['clang','-target',target,'-ffreestanding','-fPIC','-c',str(module),'-o',str(obj)])
            if result.returncode:return result.returncode
        bundle=work/'bundle';bundle.mkdir()
        darwin='-apple-' in target
        suffix=('.dylib' if darwin else '.so') if shared else '.a'
        library=bundle/('lib'+prefix+suffix);header_path=bundle/(prefix+'.h')
        if shared:
            flags=['-dynamiclib','-Wl,-install_name,@rpath/'+library.name] if darwin else ['-shared','-Wl,-soname,'+library.name]
            result=subprocess.run(['clang','-target',target,*flags,str(obj),'-o',str(library)])
        else:
            result=subprocess.run(['ar','rcs',str(library),str(obj)],env={**os.environ,'ZERO_AR_DATE':'1'})
        if result.returncode:return result.returncode
        header_path.write_bytes(header)
        metadata={'format':1,'abi':'moraine-c-scalar-preview','sdk_version':VERSION,'package':name,'package_version':version,
                  'target':target,'source_sha256':package_graph.project.digest,'exports':sorted(exports,key=lambda item:item['name']),
                  'files':{library.name:digest(library.read_bytes()),header_path.name:digest(header)}}
        data=canonical(metadata);(bundle/'abi.json').write_bytes(data)
        destination=build/(prefix+'-cabi-'+digest(data)[:20])
        if destination.exists() or destination.is_symlink():
            if destination.is_symlink() or not destination.is_dir():raise ValueError('C library output collision')
            existing=set()
            with os.scandir(destination) as scan:
                for item in scan:
                    existing.add(item.name)
                    if len(existing)>3:raise ValueError('existing C library bundle contains unexpected files')
            if existing!={library.name,header_path.name,'abi.json'}:raise ValueError('existing C library bundle contains unexpected files')
            for p in bundle.iterdir():
                target_file=destination/p.name
                regular_output(target_file)
                expected=p.read_bytes()
                if safe_read(destination,p.name,len(expected))!=expected:raise ValueError('existing C library bundle differs; refusing overwrite')
        else:
            os.rename(bundle,destination)
        print(destination/library.name)
    return 0


def check_hosted_entry(compiler):
    entry=compiler.funcs.get('moraine_main')
    if not entry or entry[4]!='export' or entry[2]!='i32' or [ty for _,ty in entry[1]]!=['i32']:
        raise ValueError('using hosted standard modules requires export fn moraine_main(argc: i32) -> i32')
    if 'main' in compiler.funcs:raise ValueError('hosted standard modules supply the native main; use moraine_main')

def project(argv):
    ap=argparse.ArgumentParser(prog='moraine project',description='Build an offline package project without network access or hooks.')
    ap.add_argument('action',choices=['init','lock','check','build','run','test','capabilities','audit'])
    ap.add_argument('--debug',action='store_true')
    ap.add_argument('--debug-frontend',help='build with source locations from a locked frontend entry')
    ap.add_argument('--project',type=Path,default=Path('.'),help='project directory; run preserves the caller working directory for program arguments')
    ap.add_argument('--locked',action='store_true')
    ap.add_argument('--c-bundle',type=Path,help='trusted static C ABI bundle for locked host builds')
    ap.add_argument('--abi-sha256',help='required pinned SHA-256 of the bundle abi.json')
    libraries=ap.add_mutually_exclusive_group()
    libraries.add_argument('--shared',action='store_true',help='build a locked scalar ABI dynamic library with header and abi.json')
    libraries.add_argument('--library',action='store_true',help='build a locked pure scalar C ABI static library bundle')
    ap.add_argument('--name')
    ap.add_argument('--template',choices=('app','library','starter','c-library'))
    ap.add_argument('--profile',choices=('hosted','user'),default='hosted')
    ap.add_argument('--target')
    split=argv.index('--') if '--' in argv else len(argv)
    args=ap.parse_args(argv[:split])
    passthrough=argv[split+1:]
    bundle=None
    if args.c_bundle is not None or args.abi_sha256 is not None:
        if not args.c_bundle or not re.fullmatch('[0-9a-f]{64}',args.abi_sha256 or ''):
            ap.error('--c-bundle requires --abi-sha256 and vice versa')
        if args.action!='build' or not args.locked or args.profile!='hosted' or args.library or args.shared or args.target:
            ap.error('--c-bundle requires project build --locked for a native executable')
        bundle=(args.c_bundle,args.abi_sha256)
    if args.action=='audit' and (not args.locked or args.debug or args.target):
        ap.error('audit requires --locked and uses the native host without --debug')
    if args.debug_frontend is not None:
        if args.action!='build' or not args.locked or args.profile!='hosted':
            ap.error('--debug-frontend requires project build --locked')
        args.debug=True
    if (args.library or args.shared) and (args.action!='build' or not args.locked or args.debug or args.target or args.profile!='hosted'):
        ap.error(('--shared' if args.shared else '--library')+' requires project build --locked, native host, without --debug/--target')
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
        allowed={'version','name','entry','tests','package_version','dependencies','capabilities'}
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
        if bundle and not {'ffi','unsafe'}<=set(config.get('capabilities',[])):
            raise ValueError('--c-bundle requires explicit ffi and unsafe capabilities')
        source_map=None
        if bundle and (source.with_suffix('.zh').exists() or source.with_suffix('.zh').is_symlink()):
            from moraine_frontends import load
            load('zh').debug_map(root,graph)
        if args.debug_frontend is not None:
            from moraine_frontends import load
            hook=getattr(load(args.debug_frontend),'debug_map',None)
            if not hook:raise ValueError('frontend does not support debug locations')
            source_map=hook(root,graph)
        if args.library or args.shared:return build_c_library(root,source,config,graph,args.shared)
        if args.action=='audit':
            from moraine_capabilities import report,enforce
            from moraine_frontends import FRONTENDS,load
            frontend='native'
            for key,suffix in FRONTENDS.items():
                candidate=source.with_suffix(suffix)
                if candidate.exists() or candidate.is_symlink():
                    load(key).debug_map(root,graph)
                    frontend=key
                    break
            inspection=Modules(source,profile='hosted',package_graph=graph)
            parsed=inspection.parse(source)
            compiler=Compiler(parsed,host_triple())
            compiler.compile()
            enforce(inspection,parsed,graph)
            check_profile(compiler,'hosted')
            if inspection.hosted:check_hosted_entry(compiler)
            dependencies=[{'path':path.relative_to(root).as_posix(),'name':pkg.config['name'],
                           'graph_sha256':pkg.digest,'archive_verified':bool(pkg.content_digest)}
                          for path,pkg in sorted(graph.packages.items()) if path!=root]
            print(json.dumps({'format':1,'name':name,'entry':entry,'frontend':frontend,
                              'target':host_triple(),'graph_sha256':graph.project.digest,
                              'dependencies':dependencies,'test_cases':len(cases),
                              'capabilities':report(inspection,parsed,graph)},ensure_ascii=False,sort_keys=True))
            return 0
        if args.action=='capabilities':
            from moraine_capabilities import report
            inspection=Modules(source,profile=args.profile,package_graph=graph)
            parsed=inspection.parse(source)
            Compiler(parsed,args.target or ('i386-unknown-none-elf' if args.profile=='user' else host_triple())).compile()
            print(json.dumps(report(inspection,parsed,graph),ensure_ascii=False,sort_keys=True))
            return 0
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
                result=main(['build',str(source),'-o',str(stage),*target,*(['--debug'] if args.debug else [])],package_graph=graph,source_map=source_map,c_bundle=bundle)
            if result:return result
            staged_symbols=Path(str(stage)+'.debug')
            if staged_symbols.exists():os.replace(staged_symbols,symbols)
            os.replace(stage,output)
        if args.action=='build':
            print(output);return 0
        if args.action=='test':return run_project_tests(output,cases,root)
        status=subprocess.call([str(output),*passthrough])
        return 128-status if status<0 else status
    except (OSError,ValueError,UnicodeError,Error) as err:
        print('moraine project: '+str(err),file=sys.stderr);return 1


PROFILES=('hosted','core','kernel','user')
USER_ABI={'user_call':(['u32','u32'],'u32'),'user_supervisor_read':([],'u32'),'user_cli':([],'unit')}

def check_profile(compiler,profile,abi=None):
    if compiler.float_token is not None and profile in ('kernel','user'):
        raise Error(compiler.float_token,f'profile {profile} forbids floating point until FPU context support')
    if compiler.parallel and profile in ('core','kernel','user'):raise ValueError(f'profile {profile} forbids hosted parallel2/parallel_map')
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

def build_matrix(source, destination):
    """Check object architecture before publishing a complete core bundle."""
    import hashlib
    targets = {
        'x86_64-apple-macosx13.0': bytes.fromhex('cffaedfe07000001'),
        'arm64-apple-macosx13.0': bytes.fromhex('cffaedfe0c000001'),
        'x86_64-unknown-linux-gnu': bytes.fromhex('7f454c460201'),
        'x86_64-pc-windows-msvc': bytes.fromhex('6486'),
    }
    if os.path.lexists(destination):
        raise ValueError('matrix requires a new output directory')
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        bundle=Path(tmp)/'objects'
        bundle.mkdir()
        rows=[]
        for target,magic in targets.items():
            obj=bundle/(target+('.obj' if 'windows' in target else '.o'))
            status=main(['obj',str(source),'--profile','core','--target',target,'-o',str(obj)])
            if status:return status
            data=obj.read_bytes()
            valid=len(data)>=64 and data.startswith(magic)
            if 'linux' in target:valid=valid and data[16:20]==bytes.fromhex('01003e00')
            if 'apple' in target:valid=valid and int.from_bytes(data[12:16],'little')==1
            if 'windows' in target:valid=valid and data[16:18]==bytes(2)
            if not valid:raise ValueError('compiler did not produce the requested object: '+target)
            rows.append(dict(target=target,file=obj.name,sha256=hashlib.sha256(data).hexdigest()))
        meta=dict(format=1,sdk=VERSION,profile='core',objects=rows)
        (bundle/'targets.json').write_text(json.dumps(meta,indent=2)+'\n')
        os.rename(bundle,destination)
    print(destination)
    return 0


def sdk(argv):
    ap=argparse.ArgumentParser(prog='moraine sdk',description='Check or build explicit v1 target entries, without hooks or dependencies.')
    ap.add_argument('action',choices=('check','build','matrix'))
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
        if args.action=='matrix':
            if args.profile not in (None,'core') or not args.output or 'core' not in targets:
                raise ValueError('matrix requires a core entry and -o NEW_DIRECTORY')
            return build_matrix(targets['core'],args.output.absolute())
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


def main(argv=None,package_graph=None,source_map=None,c_bundle=None):
    argv=sys.argv[1:] if argv is None else argv
    from moraine_frontends import FRONTENDS, dispatch
    if argv and (argv[0] in FRONTENDS or argv[0]=='frontend'):
        return dispatch(argv)
    if argv and argv[0] in ('upgrade','versions','use','rollback','uninstall'):
        from moraine_sdk import main as manage_sdk
        return manage_sdk(argv)
    if argv and argv[0]=='web':
        from moraine_web import main as web
        return web(argv[1:])
    if argv and argv[0]=='orm':
        from moraine_orm import main as orm
        return orm(argv[1:])
    if argv and argv[0] in ('search','add','update','remove','list','publish'):
        from moraine_deps import main as deps
        return deps(argv)
    if argv and argv[0]=='new':
        from moraine_frontends import new_project
        return new_project(argv[1:])
    if argv and argv[0]=='dev':
        from moraine_dev import main as dev
        return dev(argv[1:])
    if argv and argv[0]=='run':
        from moraine_frontends import run_project
        return run_project(argv[1:],project)
    if argv and argv[0]=='release':
        from moraine_release import main as release
        return release(argv[1:])
    if argv and argv[0]=="cabi":
        from moraine_cabi import main as cabi
        return cabi(argv[1:],host_triple())
    if argv and argv[0]=='skill':
        from moraine_skill import main as skill
        return skill(argv[1:])
    if argv and argv[0]=='doctor':
        from moraine_doctor import main as doctor
        return doctor(argv[1:])
    if argv and argv[0]=='fmt':
        from moraine_fmt import main as formatter
        return formatter(argv[1:])
    if argv and argv[0]=='sdk':return sdk(argv[1:])
    if argv and argv[0]=='registry':
        from moraine_registry import main as registry
        return registry(argv[1:])
    if argv and argv[0]=='package':
        from moraine_archive import main as package
        return package(argv[1:])
    if argv and argv[0]=='project':return project(argv[1:])
    if argv and argv[0]=='quickstart':
        return subprocess.call([sys.executable, "-E","-s","-S","-B","-X","pycache_prefix=/dev/null", str(Path(__file__).resolve().parent / "tools/quickstart.py"), *argv[1:]])
    if argv and argv[0]=='bare':
        from moraine_bare import main as bare_main
        return bare_main(argv[1:])
    if argv and argv[0]=='lsp':
        if len(argv)!=1:
            print('Usage: moraine lsp',file=sys.stderr);return 2
        from moraine_lsp import serve
        return serve()
    ap=argparse.ArgumentParser(description=f"Moraine {VERSION}: typed systems language compiled directly to LLVM IR.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Start an application:
  moraine doctor
  moraine new DIR [--template NAME | --zh]
  moraine quickstart {list,create,export}
  moraine project {check,lock,build,run,test,capabilities,audit}
  moraine run, moraine dev, moraine zh {lower,prepare,run}
  moraine web {demo,admin-demo,office-demo,account-token,routes,openapi,serve}
  moraine orm {demo,generate}
Packages and SDK:
  moraine search/add/list/update/remove/publish
  moraine package, moraine registry, moraine release
  moraine upgrade/versions/use/rollback/uninstall
Other tools: moraine cabi {verify,pack,bind}, moraine frontend list, moraine fmt, moraine lsp, moraine sdk, moraine bare, moraine skill
Run 'moraine COMMAND --help' for command options.""")
    ap.add_argument('--version',action='version',version='Moraine '+VERSION)
    ap.add_argument('command',choices=['check','ir','build','obj','shared','header'])
    ap.add_argument('--debug',action='store_true',help='emit source-linked DWARF with scalar variables')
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
        compiler=Compiler(parsed,target,DebugInfo(args.source.resolve(),graph.sources,source_map) if args.debug else None)
        module=compiler.compile()
        from moraine_capabilities import enforce
        enforce(graph,parsed,package_graph)
        check_profile(compiler,args.profile)
        if graph.hosted and args.command=='shared':ap.error('hosted standard modules are supported only by hosted executables, not shared libraries')
        if graph.hosted and args.command in ('check','build'):
            try:check_hosted_entry(compiler)
            except ValueError as err:ap.error(str(err))
        if compiler.parallel and args.command in ('shared','obj'):ap.error('parallel2/parallel_map currently support hosted executable builds only')
        if (compiler.vector or compiler.mapping) and args.command in ('shared','obj'):ap.error('owned collections currently support hosted executable builds only')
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
            if c_bundle:
                from moraine_cabi import link_input
                args.link.append(link_input(*c_bundle,target,graph.modules,set(STD_MODULES.values()),Path(d)))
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
            if STD_MODULES['std:ws'] in graph.modules:
                trailing.append(str(STDLIB/'ws.c'))
                if not darwin:trailing.append('-lcrypto')
            if compiler.vector:trailing.append(str(STDLIB/'vector.c'))
            if compiler.mapping:trailing.append(str(STDLIB/'map.c'))
            if compiler.textmapping:trailing.append(str(STDLIB/'textmap.c'))
            if compiler.parallel:trailing.extend([str(STDLIB/'task.c'),'-pthread'])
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
            if STD_MODULES['std:sqlite'] in graph.modules:
                if not (darwin or '-linux' in target):ap.error('std:sqlite supports local macOS/Linux hosted executables')
                trailing.extend([str(STDLIB/'sqlite.c'),'-lsqlite3' if darwin else '-Wl,-l:libsqlite3.so.0'])
            if STD_MODULES['std:httpclient'] in graph.modules:
                if not (darwin or '-linux' in target):ap.error('std:httpclient supports local macOS/Linux hosted executables')
                trailing.extend([str(STDLIB/'httpclient.c'),'-lcurl'])
            if STD_MODULES['std:desktop'] in graph.modules:
                if target!=host_triple() or not (darwin or '-linux' in target):
                    ap.error('std:desktop requires a local hosted macOS/Linux SDL2 runtime')
                if darwin:
                    pkg=shutil.which('pkg-config')
                    if not pkg:raise ValueError('std:desktop requires existing SDL2 development headers/library via pkg-config; no automatic installation')
                    run=subprocess.run([pkg,'--cflags','--libs','sdl2'],capture_output=True,text=True,timeout=10)
                    options=shlex.split(run.stdout) if run.returncode==0 and len(run.stdout)<=8192 else []
                    if '-lSDL2' not in options or not any(x.startswith('-I/') for x in options) or any(not (re.fullmatch(r'-[IL]/[^\r\n]+',x) or x in ('-lSDL2','-D_THREAD_SAFE','-D_REENTRANT','-pthread')) for x in options):
                        raise ValueError('std:desktop requires supported existing SDL2 development flags; no automatic installation')
                    trailing.extend([str(STDLIB/'desktop.c'),*options,'-lz'])
                else:
                    import ctypes.util
                    if ctypes.util.find_library('SDL2-2.0')!='libSDL2-2.0.so.0':
                        raise ValueError('std:desktop requires existing SDL2 runtime libSDL2-2.0.so.0; no automatic installation')
                    trailing.extend([str(STDLIB/'desktop.c'),'-Wl,-l:libSDL2-2.0.so.0','-pthread','-lz'])
            if STD_MODULES['std:desktoptext'] in graph.modules:
                if target!=host_triple() or not (darwin or '-linux' in target):
                    ap.error('std:desktoptext requires a local hosted macOS/Linux text backend')
                if darwin:
                    trailing.extend([str(STDLIB/'desktoptext.c'),'-framework','CoreText','-framework','CoreGraphics','-framework','CoreFoundation'])
                else:
                    import ctypes.util
                    textlibs={'pangocairo-1.0':'libpangocairo-1.0.so.0','pangoft2-1.0':'libpangoft2-1.0.so.0','pango-1.0':'libpango-1.0.so.0','cairo':'libcairo.so.2','fontconfig':'libfontconfig.so.1','gobject-2.0':'libgobject-2.0.so.0'}
                    if any(ctypes.util.find_library(k)!=v for k,v in textlibs.items()):
                        raise ValueError('std:desktoptext requires existing Pango/Cairo/Fontconfig runtime; no automatic installation')
                    trailing.extend([str(STDLIB/'desktoptext.c'),*('-Wl,-l:'+v for v in textlibs.values()),'-lm'])
            if STD_MODULES['std:mysql'] in graph.modules:
                if target!=host_triple() or not (darwin or '-linux' in target):
                    ap.error('std:mysql requires a local hosted macOS/Linux MySQL 8.x client')
                config=shutil.which('mysql_config')
                if not config:
                    raise ValueError('std:mysql requires installed Oracle MySQL 8.x client development headers/library and mysql_config; no automatic installation')
                def mysql_config(option):
                    run=subprocess.run([config,option],capture_output=True,text=True,timeout=10)
                    if run.returncode or len(run.stdout)>8192:
                        raise ValueError('std:mysql could not query installed mysql_config')
                    return run.stdout.strip()
                if not re.fullmatch(r'8\.[0-9]+\.[0-9]+',mysql_config('--version')):
                    raise ValueError('std:mysql requires installed Oracle MySQL 8.x client development ABI')
                pkg=shutil.which('pkg-config')
                def mysql_flags(option,fallback):
                    if pkg:
                        run=subprocess.run([pkg,option,'mysqlclient'],capture_output=True,text=True,timeout=10)
                        if run.returncode==0 and len(run.stdout)<=8192:return shlex.split(run.stdout)
                    return shlex.split(mysql_config(fallback))
                includes=mysql_flags('--cflags','--include')
                libs=mysql_flags('--libs','--libs')
                if not includes or any(not re.fullmatch(r'-I/[^\r\n]+',x) for x in includes):
                    raise ValueError('std:mysql unsupported include flags from mysql_config')
                if '-lmysqlclient' not in libs or any(not (re.fullmatch(r'-L/[^\r\n]+|-l[A-Za-z0-9_]+',x) or x=='-pthread') for x in libs):
                    raise ValueError('std:mysql unsupported linker flags from mysql_config')
                trailing.extend([*includes,str(STDLIB/'mysql.c'),str(STDLIB/'mysql_sql.c'),*libs])
            if debug_sidecar:
                # Keep every runtime object alive until dsymutil reads its DWARF.
                cflags=[v for v in trailing if v.startswith(('-I','-D')) or v=='-pthread']
                for i,value in enumerate(trailing):
                    if not value.endswith('.c') or Path(value).parent!=STDLIB:continue
                    runtime_obj=Path(d)/(Path(value).stem+'.o')
                    subprocess.run([*native,*debug_flags,*cflags,'-c',value,'-o',str(runtime_obj)],check=True)
                    trailing[i]=str(runtime_obj)
                trailing=[v for v in trailing if not v.startswith(('-I','-D'))]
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
