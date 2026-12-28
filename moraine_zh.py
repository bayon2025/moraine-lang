"""Experimental deterministic Chinese frontend. Emits ordinary Moraine with source spans."""
from __future__ import annotations
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import selectors
import signal
import time
import stat
import subprocess
import sys
import tempfile

TYPES={"字节":"u8","有符号字节":"i8","短整数":"i16","无符号短整数":"u16","无符号长整数":"u64","整数":"i32","长整数":"i64","无符号整数":"u32","布尔":"bool","单精度":"f32","双精度":"f64"}
VECTORS={"字节向量":"vec_u8","整数向量":"vec_i32","无符号整数向量":"vec_u32"}
OWNERS={"文本":"string_utf8",**VECTORS}
# Explicit front-end allowlist, separate from the ordinary compiler's capability audit.
PURE_STD=frozenset("std:"+n for n in ("core","stats","path","text","bytes","checksum","hash","utf8","json","jsonwrite"))
HOSTED_STD=frozenset("std:"+n for n in ("sqlite","mysql","net","http","httpclient","time","desktop","desktoptext"))
VECTOR_NATIVE={"vec_"+t for t in ("u8","i8","u16","i16","u32","i32","u64","i64","string_utf8")}
def result_owner(parts):
    ty="".join(x[0] for x in parts)
    match=re.fullmatch(r"outcome<([^,]+),(?:u8|zh_[0-9a-f]+\.[A-Za-z_][A-Za-z0-9_]*)>",ty)
    if not match:return None
    good=match[1]
    return good if good in OWNERS.values() or good in VECTOR_NATIVE or re.fullmatch(r"zh_[0-9a-f]+\.[A-Za-z_][A-Za-z0-9_]*",good) else None
WORDS=set(TYPES)|set(VECTORS)|{"文本","导入","借用","函数","模块","公开","可变","字节串","切片","设","常量","令","若","否则","当","返回","输出","真","假","参数数量","参数匹配","参数文本有效","结果","匹配","成功","失败","字节数","追加文本","追加参数文本","移动","元素数","追加元素","取末元素","向量","转入文本","取出文本","情形","尝试","且","或","跳出","继续"}
PUNCT=str.maketrans("（）［］，：＝＋－＊／％＜＞！；","()[],:=+-*/%<>!;")
NUMBER=re.compile(r'[0-9]+\.[0-9]+(?:[eE][+-]?[0-9]+)?(?:f32|f64)?|[0-9]+(?:[iu](?:8|16|32|64))?')
OPS=("&&","||","==","!=","<=",">=","+=","-=","*=","/=","%=","(",")",",",":",".","=","+","-","*","/","%","<",">","!")
PREC={"或":1,"||":1,"且":2,"&&":2,"==":3,"!=":3,"<":4,">":4,"<=":4,">=":4,"+":5,"-":5,"*":6,"/":6,"%":6}
@dataclass(frozen=True)
class Tok:
    text:str
    row:int
    col:int
    end:int
class ZhError(Exception):
    def __init__(self,t,message):
        self.token=t;self.message=message
        super().__init__(message)

def letter(c):
    return c=="_" or "a"<=c<="z" or "A"<=c<="Z" or "\u3400"<=c<="\u4dbf" or "\u4e00"<=c<="\u9fff"
def digit(c):return "0"<=c<="9"
def ident(s):return bool(s) and letter(s[0]) and all(letter(c) or digit(c) for c in s)
def encoded(s):return "zh_"+s.encode("utf-8").hex()

def scan(source):
    rows=[]
    for row,raw in enumerate(source.split("\n"),1):
        if raw.endswith("\r"):raw=raw[:-1]
        i=0
        while i<len(raw) and raw[i]==" ":i+=1
        lead=i
        if i<len(raw) and raw[i]=="\t":raise ZhError(Tok("\t",row,i+1,i+2),"缩进只能使用空格（每层4个）")
        items=[];comment=None
        # Only the code prefix is normalized, not comments.
        line=raw.translate(PUNCT)
        while i<len(raw):
            c=line[i]
            if c==" ":i+=1;continue
            if raw[i]=="#" or raw.startswith("//",i):
                comment=Tok("//"+raw[i+(1 if raw[i]=="#" else 2):],row,i+1,len(raw)+1);break
            if raw[i]=='"':
                start=i;i+=1
                while i<len(raw) and raw[i]!='"':
                    if raw[i]=='\\':i+=2
                    else:i+=1
                if i>=len(raw):raise ZhError(Tok(raw[start:],row,start+1,len(raw)+1),"字符串引号或转义未结束")
                i+=1
                try:
                    value=json.loads(raw[start:i])
                    if len(value.encode("utf-8"))>4096:raise ZhError(Tok("",row,start+1,i+1),"文本字面量最多4096个UTF-8字节")
                    normalized=json.dumps(value,ensure_ascii=False)
                except (ValueError,UnicodeError):raise ZhError(Tok("",row,start+1,i+1),"非法文本转义或Unicode标量") from None
                items.append(Tok(normalized,row,start+1,i+1));continue
            if raw[i] in ("'","“","”","‘","’"):
                raise ZhError(Tok(raw[i],row,i+1,i+2),"文本字面量必须使用ASCII双引号")
            start=i
            n=NUMBER.match(line,i)
            if n:
                i=n.end()
                if i<len(line) and letter(line[i]):raise ZhError(Tok(raw[start:i+1],row,start+1,i+2),"数字与标识符之间需要分隔")
            elif letter(c):
                i+=1
                while i<len(line) and (letter(line[i]) or digit(line[i])):i+=1
            else:
                op=next((x for x in OPS if line.startswith(x,i)),None)
                if op is None:raise ZhError(Tok(raw[i],row,i+1,i+2),"不支持的字符或语法")
                i+=len(op)
            items.append(Tok(line[start:i],row,start+1,i+1))
        if items:
            if lead%4:raise ZhError(items[0],"缩进必须为4个空格的倍数")
            rows.append((lead//4,items,comment))
        elif comment:rows.append((None,[],comment))
    return rows

class Line:
    def __init__(self,tokens,aliases=(),is_text=None,in_main=False):
        self.tokens=tokens;self.i=0;self.aliases=aliases;self.binding_kind=is_text or (lambda name:False);self.is_text=lambda name:self.binding_kind(name) if self.binding_kind(name) in ("owner","borrow") else False;self.in_main=in_main
        last=tokens[-1]
        self.eof=Tok("",last.row,last.end,last.end)
    def peek(self):return self.tokens[self.i] if self.i<len(self.tokens) else self.eof
    def take(self):
        t=self.peek()
        if not t.text:raise ZhError(t,"语句意外结束")
        self.i+=1;return t
    def accept(self,s):
        if self.peek().text==s:return self.take()
        return None
    def need(self,s):
        return self.accept(s) or self.fail("应为 "+s)
    def fail(self,m):raise ZhError(self.peek(),m)
    def name(self):
        t=self.take()
        if not ident(t.text) or t.text in WORDS:raise ZhError(t,"需要标识符（关键字与名称以空格分隔）")
        return t
    def scalar(self):
        t=self.take()
        if t.text not in TYPES:raise ZhError(t,"需要明确的基本类型："+"、".join(TYPES))
        return (TYPES[t.text],t)
    def qualified_type(self):
        alias=self.take();self.need(".");member=self.take()
        if alias.text not in self.aliases or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*",member.text):
            raise ZhError(member,"需要已声明软件包的原生公开类型名")
        return (encoded(alias.text)+"."+member.text,alias)
    def vector_type(self):
        t=self.need("向量");self.need("<")
        if self.peek().text=="文本":arg=self.take();kind="string_utf8"
        else:kind,arg=self.scalar()
        self.need(">")
        native="vec_"+kind
        if native not in VECTOR_NATIVE:raise ZhError(arg,"向量元素仅支持固定宽度整数")
        return native,t
    def result_payloads(self):
        owned=False
        if self.peek().text=="向量":yes=self.vector_type();owned=True
        elif self.peek().text in OWNERS:
            owner=self.take();yes=(OWNERS[owner.text],owner);owned=True
        elif self.peek().text in self.aliases:
            yes=self.qualified_type();owned=True
        else:yes=self.scalar()
        comma=self.need(",")
        if self.peek().text in self.aliases:no=self.qualified_type()
        else:
            no=self.scalar()
            if owned and no[0]!="u8":raise ZhError(no[1],"拥有结果错误仅支持字节或公开非拥有枚举")
        return yes,comma,no
    def variant_suffix(self):
        first=self.need(":");second=self.need(":");variant=self.take()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*",variant.text):
            raise ZhError(variant,"需要原生公开枚举变体名")
        return [(":",first),(":",second),(variant.text,variant)]
    def qualified_variant(self):
        ty,alias=self.qualified_type()
        return [(ty,alias)]+self.variant_suffix()
    def typ(self,allow_borrow=False):
        if self.peek().text=="结果":
            t=self.take();lt=self.need("<");yes,comma,no=self.result_payloads();gt=self.need(">")
            return [("outcome",t),("<",lt),yes,(",",comma),no,(">",gt)]
        if self.peek().text=="借用":
            t=self.take()
            if not allow_borrow:raise ZhError(t,"借用只能作为函数形参，不能存储或返回")
            if self.peek().text in self.aliases:return [("borrow",t),self.qualified_type()]
            text=self.need("文本")
            return [("borrow",t),("[u8]",text)]
        return [self.scalar()]
    def literal(self,allow_nul=True):
        t=self.take()
        if not t.text.startswith('"'):raise ZhError(t,"此位置需要明确的文本字面量")
        if not allow_nul and "\x00" in json.loads(t.text):
            raise ZhError(t,"直接输出字面量不能含NUL；请显式绑定为文本再输出")
        return t
    def done(self,header=False):
        if header:self.accept(":")
        if self.peek().text: self.fail("语句末尾有多余内容")
    def expr(self,minp=1,depth=0):
        if depth>=32:self.fail("表达式嵌套超过32层")
        t=self.take()
        if t.text in ("-","!"):out=[("(",t),(t.text,t)]+self.expr(7,depth+1)+[(")",t)]
        elif t.text=="(":
            out=[("(",t)]+self.expr(1,depth+1)+[(")",self.need(")"))]
        elif t.text in ("真","假"):out=[("true" if t.text=="真" else "false",t)]
        elif NUMBER.fullmatch(t.text):out=[(t.text,t)]
        elif t.text in ("成功","失败"):
            lt=self.need("<");yes,comma,no=self.result_payloads();gt=self.need(">")
            self.need("(")
            out=[("ok" if t.text=="成功" else "err",t),("::",t),("<",lt),yes,(",",comma),no,(">",gt),("(",t)]+self.expr(1,depth+1)+[(")",self.need(")"))]
        elif t.text in ("转入文本","取出文本"):
            self.need("(");queue=self.name();comma=self.need(",");text=self.name();end=self.need(")")
            if self.binding_kind(queue.text)!="vec_string_utf8" or self.is_text(text.text)!="owner":raise ZhError(t,"显式转移需要具名文本向量与拥有文本")
            out=[("textvec_push_move" if t.text=="转入文本" else "textvec_pop_move",t),("(",t),(encoded(queue.text),queue),(",",comma),(encoded(text.text),text),(")",end)]
        elif t.text in ("元素数","追加元素","取末元素"):
            self.need("(");name=self.name()
            if self.binding_kind(name.text) not in VECTOR_NATIVE:raise ZhError(name,"需要具名拥有向量")
            out=[("len" if t.text=="元素数" else "vec_take" if t.text=="取末元素" else "vec_push",t),("(",t),(encoded(name.text),name)]
            if t.text=="追加元素":
                comma=self.need(",");out += [(",",comma)]+self.expr(1,depth+1)
            out.append((")",self.need(")")))
        elif t.text=="切片":
            self.need("(");name=self.name();end=self.need(")")
            if self.binding_kind(name.text)!="byte-literal":raise ZhError(name,"切片仅支持具名常量字节串")
            native=encoded(name.text)
            out=[("slice",t),("(",t),(native,name),(",",t),("0u32",t),(",",t),("len",t),("(",t),(native,name),(")",end),(")",end)]
        elif t.text=="追加文本":
            self.need("(");dest=self.name();comma=self.need(",")
            if self.is_text(dest.text)!="owner":raise ZhError(dest,"追加文本需要具名拥有文本")
            prefix=[("str_append",t),("(",t),(encoded(dest.text),dest),(",",comma)]
            if self.peek().text.startswith('"'):
                literal=self.literal()
                out=prefix+[(literal.text,literal),(")",self.need(")"))]
            else:
                borrow=self.need("借用");source=self.name()
                if source.text==dest.text:
                    raise ZhError(source,"追加文本不能借用目标自身")
                native=encoded(source.text)
                args=prefix+[("borrow",borrow),(native,source)]
                if self.binding_kind(source.text)=="vec_u8":
                    count=self.need(",")
                    out=args+[(",",count)]+self.expr(1,depth+1)+[(")",self.need(")"))]
                elif self.is_text(source.text):
                    end=self.need(")")
                    out=args+[(",",comma),("len",t),("(",t),(native,source),(")",end),(")",end)]
                else:raise ZhError(source,"追加文本需要另一个具名文本，或带明确字节数的拥有字节向量")
        elif t.text=="字节数":
            self.need("(");name=self.name();end=self.need(")")
            if not self.is_text or not self.is_text(name.text):raise ZhError(name,"字节数需要具名拥有文本或只读借用文本")
            out=[("len",t),("(",t),(encoded(name.text),name),(")",end)]
        elif t.text=="追加参数文本":
            raise ZhError(t,"追加参数文本仅支持设 结果名: 结果<无符号整数, 字节> = 追加参数文本(索引, 拥有文本)")
        elif t.text=="参数数量":
            if not self.in_main:raise ZhError(t,"参数数量() 仅允许在主函数中调用")
            self.need("(");self.need(")")
            out=[("(",t),("__zh_argc",t),("-",t),("1",t),(")",t)]
        elif t.text=="参数文本有效":
            if not self.in_main:raise ZhError(t,"参数文本有效() 仅允许在主函数中调用")
            self.need("(");index=self.expr(1,depth+1)
            out=[("cli.valid_text_arg",t),("(",t),("__zh_argc",t),(",",t)]+index+[(")",self.need(")"))]
        elif t.text=="参数匹配":
            self.need("(")
            index=self.expr(1,depth+1);comma=self.need(",");literal=self.literal()
            value=json.loads(literal.text)
            if "\x00" in value or len(value.encode("utf-8"))>256:raise ZhError(literal,"参数匹配字面量不能含NUL，最多256 UTF-8字节")
            out=[("io.arg_is",t),("(",t)]+index+[(",",comma),(literal.text,literal),(")",self.need(")"))]
        elif t.text=="移动":
            name=self.name()
            out=[("move",t),(encoded(name.text),name)]
        elif t.text=="借用":
            mutable=self.accept("可变")
            name=self.name()
            kind=self.binding_kind(name.text)
            if mutable:
                if kind not in VECTOR_NATIVE or kind=="vec_string_utf8":
                    raise ZhError(name,"可变借用仅支持具名拥有整数向量")
                out=[("borrow",t),("mut",mutable),(encoded(name.text),name)]
            elif not self.is_text(name.text) and kind not in VECTOR_NATIVE and not (isinstance(kind,str) and (kind.startswith("borrow-record:") or re.fullmatch(r"zh_[0-9a-f]+\.[A-Za-z_][A-Za-z0-9_]*",kind))):
                raise ZhError(name,"借用仅支持已声明的拥有文本或只读借用文本、已知拥有结构")
            else:out=[("borrow",t),(encoded(name.text),name)]
        elif ident(t.text) and t.text not in WORDS:
            if t.text=="主" and self.peek().text=="(":raise ZhError(t,"主函数不能作为普通函数调用")
            out=[(encoded(t.text),t)]
            if self.accept("."):
                if t.text not in self.aliases:raise ZhError(t,"未声明的软件包别名；先显式导入固定版本包")
                member=self.take()
                native_member=bool(re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',member.text))
                if not native_member:
                    if not ident(member.text) or member.text in WORDS or self.peek().text!="(":
                        raise ZhError(member,"中文包成员仅支持明确的公开函数调用")
                out=[(encoded(t.text),t),('.',member),(member.text if native_member else encoded(member.text),member)]
                if self.peek().text==":" and self.i+2<len(self.tokens) and self.tokens[self.i+1].text==":" and self.tokens[self.i+2].text=="<":
                    first=self.need(":");second=self.need(":");lt=self.need("<")
                    out += [(":",first),(":",second),("<",lt),self.scalar()]
                    comma=self.accept(",")
                    if comma:out += [(",",comma),self.scalar()]
                    out.append((">",self.need(">")))
                    if self.peek().text!="(":raise ZhError(member,"泛型调用需要参数列表")
                elif self.peek().text==":":out+=self.variant_suffix()
                elif self.peek().text!="(":raise ZhError(member,"软件包成员必须作为公开函数调用或限定枚举变体")
            if self.accept("("):
                out.append(("(",t))
                if self.peek().text!=")":
                    while True:
                        out.extend(self.expr(1,depth+1))
                        comma=self.accept(",")
                        if not comma:break
                        out.append((",",comma))
                out.append((")",self.need(")")))
        else:raise ZhError(t,"需要表达式；只支持明确的数值、布尔、变量和调用")
        while PREC.get(self.peek().text,0)>=minp:
            op=self.take();right=self.expr(PREC[op.text]+1,depth+1)
            out=[("(",op)]+out+[({"且":"&&","或":"||"}.get(op.text,op.text),op)]+right+[(")",op)]
        return out

class Emitter:
    def __init__(self):
        self.lines=[];self.spans=[]
    def emit(self,depth,parts):
        text="    "*depth
        for value,t in parts:
            if text.strip():text+=" "
            start=len(text)+1;text+=value
            self.spans.append({"generated":[len(self.lines)+1,start,len(text)+1],"source":[t.row,t.col,t.end]})
        self.lines.append(text)
    def source(self):return "\n".join(self.lines)+"\n"

class Frontend:
    def __init__(self,source,dependencies=None):
        self.dependencies=dependencies;self.aliases={};self.imported_packages=set()
        self.rows=scan(source);self.i=0;self.out=Emitter();self.main=False;self.in_main=False;self.output=False;self.functions=set()
        first=next((tokens for depth,tokens,_ in self.rows if tokens),[])
        self.module_mode=bool(first and first[0].text=="模块")
        self.out.module_mode=self.module_mode;self.public_count=0
        self.has_output=any(tokens and tokens[0].text=="输出" for _,tokens,_ in self.rows)
        self.has_arg_text=any(t.text in ("参数文本有效","追加参数文本") for _,tokens,_ in self.rows for t in tokens)
        self.has_args=self.has_arg_text or any(t.text in ("参数数量","参数匹配") for _,tokens,_ in self.rows for t in tokens)
        self.implicit_io=self.has_output or self.has_args
        self.hosted=self.implicit_io or any(
            len(tokens)>=3 and tokens[0].text=="导入" and tokens[2].text.startswith('"')
            and json.loads(tokens[2].text) in HOSTED_STD for _,tokens,_ in self.rows)
        self.frames=[];self.has_text=False;self.temp_id=0;self.loop_depth=0
    def comments(self,depth):
        while self.i<len(self.rows) and self.rows[self.i][0] is None:
            self.out.emit(depth,[(self.rows[self.i][2].text,self.rows[self.i][2])]);self.i+=1
    def current(self):return self.rows[self.i][1][0] if self.i<len(self.rows) and self.rows[self.i][1] else Tok("",1,1,1)
    def binding_kind(self,name):
        for frame in reversed(self.frames):
            if name in frame:return frame[name]
        return False
    def is_text(self,name):
        kind=self.binding_kind(name)
        return kind if kind in ("owner","borrow") else False
    def append_text(self,t,name,literal):
        return [("if",t),("!str_append",t),("(",t),(encoded(name.text),name),(",",t),(literal.text,literal),(")",t),("{",t),("return",t),("75",t),(";",t),("}",t)]
    def append_arg(self,depth,t,line,name,kind,eq):
        call=line.need("追加参数文本")
        if not self.in_main or t.text!="设" or "".join(x[0] for x in kind)!="outcome<u32,u8>":
            raise ZhError(call,"追加参数文本需要主函数中的设及明确结果<无符号整数, 字节>")
        line.need("(");index=line.expr();line.need(",");dest=line.name();line.need(")");line.done()
        if self.is_text(dest.text)!="owner" or dest.text==name.text:
            raise ZhError(dest,"追加参数文本需要另一个已声明的拥有文本，不能修改借用")
        self.temp_id+=1
        prefix="__zh_input_"+str(self.temp_id)
        dst=encoded(dest.text);result=encoded(name.text)
        self.out.emit(depth,[("var",t),(result,name),(":",t)]+kind+[("=",eq),("err::<u32,u8>(6u8);",call)])
        self.out.emit(depth,[("if true {",call)])
        self.out.emit(depth+1,[("let "+prefix+"_index: i32 =",call)]+index+[(";",call)])
        self.out.emit(depth+1,[("using "+prefix+" = alloc_u8(256u32);",call)])
        self.out.emit(depth+1,[("if buffer_ok("+prefix+") {",call)])
        self.out.emit(depth+2,[("match cli.read_text_arg(__zh_argc, "+prefix+"_index, borrow mut "+prefix+") {",call)])
        self.out.emit(depth+3,[("ok("+prefix+"_size) { if str_append("+dst+", borrow "+prefix+", "+prefix+"_size) { "+result+" = ok::<u32,u8>("+prefix+"_size); } else { "+result+" = err::<u32,u8>(8u8); } }",call)])
        self.out.emit(depth+3,[("err("+prefix+"_error) { "+result+" = err::<u32,u8>("+prefix+"_error); }",call)])
        self.out.emit(depth+2,[("}",call)]);self.out.emit(depth+1,[("}",call)]);self.out.emit(depth,[("}",call)])
        self.frames[-1][name.text]=False
    def body(self,depth,header,bindings=None):
        if depth>16:raise ZhError(header,"语句嵌套超过16层")
        self.comments(depth)
        if self.i==len(self.rows) or self.rows[self.i][0]!=depth:raise ZhError(header,"需要下一层缩进的非空语句块")
        self.frames.append(dict(bindings or {}))
        while self.i<len(self.rows):
            self.comments(depth)
            if self.i>=len(self.rows):break
            indent,tokens,comment=self.rows[self.i]
            if indent<depth:break
            if indent>depth:raise ZhError(tokens[0],"意外缩进")
            self.i+=1;line=Line(tokens,self.aliases,self.binding_kind,self.in_main);t=line.take()
            if t.text in ("若","当"):
                condition=line.expr();line.done(True)
                self.out.emit(depth,[("if" if t.text=="若" else "while",t)]+condition+[("{",t)]+([(comment.text,comment)] if comment else []))
                if t.text=="当":
                    self.loop_depth+=1
                    try:self.body(depth+1,t)
                    finally:self.loop_depth-=1
                else:self.body(depth+1,t)
                self.out.emit(depth,[("}",t)])
                if t.text=="若" and self.i<len(self.rows) and self.rows[self.i][0]==depth and self.rows[self.i][1][0].text=="否则":
                    _,other,c=self.rows[self.i];self.i+=1;l=Line(other);et=l.need("否则");l.done(True)
                    self.out.emit(depth,[("else",et),("{",et)]+([(c.text,c)] if c else []))
                    self.body(depth+1,et);self.out.emit(depth,[("}",et)])
                continue
            if t.text=="匹配":
                owned_match=line.peek().text=="移动"
                kind=self.binding_kind(line.tokens[line.i+1].text) if owned_match and line.i+1<len(line.tokens) else False
                if owned_match and (not isinstance(kind,str) or not kind.startswith("result:")):
                    raise ZhError(line.peek(),"匹配移动需要有明确拥有结果类型的名称")
                success_kind=kind.split(":",1)[1] if owned_match else False
                if success_kind=="string_utf8":success_kind="owner"
                value=line.expr();line.done(True)
                self.out.emit(depth,[("match",t)]+value+[("{",t)]+([(comment.text,comment)] if comment else []))
                self.comments(depth+1)
                if self.i<len(self.rows) and self.rows[self.i][0]==depth+1 and self.rows[self.i][1][0].text=="情形":
                    if owned_match:raise ZhError(t,"拥有结果匹配需要成功及失败；错误枚举可在失败分支单独匹配")
                    while self.i<len(self.rows) and self.rows[self.i][0]==depth+1:
                        _,arm,c=self.rows[self.i];self.i+=1
                        branch=Line(arm,self.aliases);head=branch.need("情形");pattern=branch.qualified_variant()
                        bindings={}
                        if branch.accept("("):
                            binder=branch.name();close=branch.need(")")
                            pattern += [("(",head),(encoded(binder.text),binder),(")",close)]
                            bindings[binder.text]=False
                        branch.done(True)
                        self.out.emit(depth+1,pattern+[("{",head)]+([(c.text,c)] if c else []))
                        self.body(depth+2,head,bindings);self.out.emit(depth+1,[("}",head)])
                        self.comments(depth+1)
                    self.out.emit(depth,[("}",t)]);continue
                for key,native in (("成功","ok"),("失败","err")):
                    self.comments(depth+1)
                    if self.i>=len(self.rows) or self.rows[self.i][0]!=depth+1:
                        raise ZhError(t,"匹配必须按顺序包含成功和失败两个分支")
                    _,arm,c=self.rows[self.i];self.i+=1
                    branch=Line(arm);head=branch.need(key);binding=branch.name();branch.done(True)
                    self.out.emit(depth+1,[(native,head),("(",head),(encoded(binding.text),binding),(")",head),("{",head)]+([(c.text,c)] if c else []))
                    self.body(depth+2,head,{binding.text:success_kind if owned_match and key=="成功" else False})
                    self.out.emit(depth+1,[("}",head)])
                self.out.emit(depth,[("}",t)])
                continue
            if t.text in ("设","常量"):
                name=line.name()
                if line.peek().text=="=":
                    raise ZhError(line.peek(),"需要显式类型，例如 "+t.text+" "+name.text+": 整数 = 0；尚不支持省略类型")
                colon=line.need(":")
                if line.peek().text=="字节串":
                    ty=line.take()
                    if t.text!="常量":raise ZhError(ty,"字节串需要常量声明")
                    eq=line.need("=");literal=line.literal();line.done()
                    data=json.loads(literal.text).encode("utf-8")
                    if not 1<=len(data)<=256:raise ZhError(literal,"字节串需要1至256个UTF-8字节")
                    self.frames[-1][name.text]="byte-literal"
                    value="["+",".join(str(b)+"u8" for b in data)+"]"
                    self.out.emit(depth,[("let",t),(encoded(name.text),name),(":",colon),("[u8;"+str(len(data))+"]",ty),("=",eq),(value,literal),(";",t)]+([(comment.text,comment)] if comment else []))
                    continue
                if line.peek().text=="文本":
                    text_type=line.take()
                    if t.text!="设":raise ZhError(text_type,"拥有文本必须使用设")
                    eq=line.need("=");attempt=line.accept("尝试")
                    if attempt:
                        value=line.expr();line.done()
                        parts=[("using",t),(encoded(name.text),name),(":",colon),("string_utf8",text_type),("=",eq),("try",attempt)]+value+[(";",t)]
                    elif line.peek().text=="文本":
                        ctor=line.take();line.need("(");line.need(")");line.done()
                        parts=[("using",t),(encoded(name.text),name),("=",eq),("string_utf8()",ctor),(";",t)]
                    else:
                        if not self.in_main:raise ZhError(text_type,"普通函数请用 文本() 创建，再显式追加文本并处理失败")
                        literal=line.literal();line.done()
                        self.out.emit(depth,[("using",t),(encoded(name.text),name),("=",colon),("string_utf8()",text_type),(";",t)])
                        parts=self.append_text(t,name,literal)
                    self.has_text=True;self.frames[-1][name.text]="owner"
                    if comment:parts.append((comment.text,comment))
                    self.out.emit(depth,parts);continue
                if line.peek().text in VECTORS or line.peek().text=="向量":
                    if line.peek().text=="向量":native,vector=line.vector_type()
                    else:vector=line.take();native=VECTORS[vector.text]
                    if t.text!="设":raise ZhError(t,"拥有向量必须使用设")
                    eq=line.need("=");attempt=line.accept("尝试")
                    if attempt:
                        value=line.expr();line.done()
                        self.frames[-1][name.text]=native;self.has_text=True
                        self.out.emit(depth,[("using",t),(encoded(name.text),name),(":",colon),(native,vector),("=",eq),("try",attempt)]+value+[(";",t)]+([(comment.text,comment)] if comment else []));continue
                    if vector.text=="向量":
                        actual,ctor=line.vector_type()
                        if actual!=native:raise ZhError(ctor,"向量构造类型必须与声明一致")
                    else:ctor=line.need(vector.text)
                    line.need("(");line.need(")");line.done()
                    self.frames[-1][name.text]=native;self.has_text=True
                    self.out.emit(depth,[("using",t),(encoded(name.text),name),("=",colon),(native+"()",ctor),(";",t)]+([(comment.text,comment)] if comment else []))
                    continue
                kind=line.typ();eq=line.need("=")
                if line.peek().text=="追加参数文本":
                    self.append_arg(depth,t,line,name,kind,eq)
                    if comment:self.out.emit(depth,[(comment.text,comment)])
                    continue
                attempt=line.accept("尝试")
                value=line.expr();line.done()
                if attempt:value=[("try",attempt)]+value
                owned_result=result_owner(kind)
                if owned_result and attempt:raise ZhError(attempt,"尝试绑定成功载荷，而不是另一个结果")
                if owned_result:
                    if t.text!="设":raise ZhError(t,"拥有结果必须使用设")
                    self.has_text=True
                self.frames[-1][name.text]="result:"+owned_result if owned_result else False
                parts=[("using" if owned_result else "var" if t.text=="设" else "let",t),(encoded(name.text),name),(":",colon)]+kind+[("=",eq)]+value+[(";",t)]
            elif t.text in ("跳出","继续"):
                if not self.loop_depth:raise ZhError(t,t.text+"必须位于当循环中")
                line.done();parts=[("break" if t.text=="跳出" else "continue",t),(";",t)]
            elif t.text=="返回":
                parts=[("return",t)]+line.expr()+[(";",t)];line.done()
            elif t.text=="输出":
                if not self.in_main:raise ZhError(t,"输出仅允许在返回整数的主函数中")
                self.output=True
                if line.peek().text.startswith('"'):
                    literal=line.literal(allow_nul=False);line.done()
                    self.out.emit(depth,[("if",t),("io.println",t),("(",t),(literal.text,literal),(")",t),("!=",t),("0",t),("{",t),("return",t),("74",t),(";",t),("}",t)])
                    parts=[("if",t),("io.flush(1)",t),("!=",t),("0",t),("{",t),("return",t),("74",t),(";",t),("}",t)]
                else:
                    if ident(line.peek().text) and self.is_text(line.peek().text):
                        name=line.name();line.done();native=encoded(name.text)
                        self.out.emit(depth,[("match",t),("io.write_chunk",t),("(",t),("1",t),(",",t),("borrow",t),(native,name),(",",t),("len",t),("(",t),(native,name),(")",t),(")",t),("{",t),("ok(__zh_written) {}",t),("err(__zh_failed) { return 74; }",t),("}",t)])
                    else:
                        value=line.expr();line.done()
                        self.out.emit(depth,[("if",t),("io.write_i32",t),("(",t),("1",t),(",",t)]+value+[(")",t),("!=",t),("0",t),("{",t),("return",t),("74",t),(";",t),("}",t)])
                    parts=[("if",t),('io.println("")',t),("!=",t),("0",t),("{",t),("return",t),("74",t),(";",t),("}",t),
                           ("if",t),("io.flush(1)",t),("!=",t),("0",t),("{",t),("return",t),("74",t),(";",t),("}",t)]
            else:
                if t.text=="令":name=line.name()
                elif ident(t.text) and t.text not in WORDS:name=t
                else:raise ZhError(t,"不支持的语句；需要设、常量、令、若、当、跳出、继续、返回或输出")
                op=line.take()
                if op.text not in ("=","+=","-=","*=","/=","%="):raise ZhError(op,"需要明确的赋值运算")
                if self.is_text(name.text):
                    if self.is_text(name.text)=="borrow":raise ZhError(name,"只读借用文本不能修改")
                    if op.text!="+=":raise ZhError(op,"文本当前仅支持 += 字面量追加，不支持复制或替换")
                    literal=line.literal();line.done()
                    parts=self.append_text(t,name,literal)
                    if comment:parts.append((comment.text,comment))
                    self.out.emit(depth,parts);continue
                value=line.expr();line.done()
                prefix=[(encoded(name.text),name),("=",op)]
                if op.text!="=":prefix += [(encoded(name.text),name),(op.text[0],op),("(",op)];value += [(")",op)]
                parts=prefix+value+[(";",op)]
            if comment:parts.append((comment.text,comment))
            self.out.emit(depth,parts)
        self.frames.pop()
    def compile(self):
        if self.module_mode and self.implicit_io:
            t=next(t for _,tokens,_ in self.rows for t in tokens if t.text in ("输出","参数数量","参数匹配","参数文本有效","追加参数文本"))
            raise ZhError(t,"中文模块不支持宿主输出或运行参数；由调用方负责")
        if self.implicit_io:
            t=next(t for _,tokens,_ in self.rows for t in tokens if t.text in ("输出","参数数量","参数匹配","参数文本有效","追加参数文本"))
            self.out.emit(0,[("import",t),("io",t),('"std:io"',t),(";",t)])
            if self.has_arg_text:self.out.emit(0,[("import",t),("cli",t),('"std:cli"',t),(";",t)])
        self.comments(0)
        if self.module_mode:
            depth,tokens,comment=self.rows[self.i];self.i+=1
            line=Line(tokens,self.aliases);head=line.need("模块");line.done()
            if depth!=0:raise ZhError(head,"模块声明必须顶格")
            if comment:self.out.emit(0,[(comment.text,comment)])
            self.comments(0)
        while self.i<len(self.rows):
            depth,tokens,comment=self.rows[self.i];self.i+=1
            line=Line(tokens,self.aliases)
            if line.peek().text=="导入":
                head=line.take()
                if depth!=0 or self.functions:raise ZhError(head,"导入必须顶格，位于所有函数之前")
                alias=line.name();literal=line.literal(allow_nul=False);line.done()
                spec=json.loads(literal.text)
                if spec in PURE_STD:
                    pass
                elif spec in HOSTED_STD:
                    if self.module_mode or self.dependencies is None:
                        raise ZhError(literal,"宿主标准库仅支持显式锁定的中文应用项目")
                elif re.fullmatch(r'pkg:[a-z][a-z0-9_-]{0,62}',spec):
                    if self.module_mode:raise ZhError(head,"预览中文模块暂只允许独立纯逻辑；不导入其他软件包")
                    if self.dependencies is None:raise ZhError(head,"软件包导入仅支持显式中文项目模式")
                    if spec[4:] not in self.dependencies:raise ZhError(literal,"项目未声明该固定版本软件包："+spec[4:])
                else:raise ZhError(literal,"仅支持已声明的 pkg:alias 软件包和允许的 std: 标准库，不接受任意路径或URL")
                if alias.text in self.aliases or spec in self.imported_packages:raise ZhError(alias,"不允许重复软件包或本地别名")
                self.aliases[alias.text]=spec;self.imported_packages.add(spec)
                self.out.emit(0,[("import",head),(encoded(alias.text),alias),(literal.text,literal),(";",head)]+([(comment.text,comment)] if comment else []))
                self.comments(0);continue
            public=line.accept("公开")
            if public and not self.module_mode:raise ZhError(public,"公开函数仅支持 模块 源码")
            head=line.need("函数")
            if depth!=0:raise ZhError(head,"函数声明必须顶格")
            name=line.name()
            if self.module_mode and name.text=="主":raise ZhError(name,"模块不能声明主函数")
            if public:
                if name.text.isascii():raise ZhError(name,"中文公开函数名至少包含一个汉字，保留原生ASCII包接口")
                self.public_count+=1
            if name.text in self.functions or name.text in self.aliases:raise ZhError(name,"重复函数或软件包别名 "+name.text)
            self.functions.add(name.text)
            main=name.text=="主";self.in_main=main
            params=[];bindings={};line.need("(")
            if line.peek().text!=")":
                while True:
                    arg=line.name();colon=line.need(":");typ=line.typ(allow_borrow=True)
                    if arg.text in bindings:raise ZhError(arg,"重复参数名称")
                    owner=result_owner(typ)
                    if owner:self.has_text=True
                    bindings[arg.text]="result:"+owner if owner else ("borrow" if typ[1][0]=="[u8]" else "borrow-record:"+typ[1][0]) if typ[0][0]=="borrow" else False
                    params.extend([(encoded(arg.text),arg),(":",colon)]+typ)
                    comma=line.accept(",")
                    if not comma:break
                    params.append((",",comma))
            line.need(")");ret=line.need("返回");kind=line.typ();line.done(True)
            if result_owner(kind):self.has_text=True
            if main and (params or "".join(x[0] for x in kind)!="i32"):raise ZhError(name,"主函数必须无参数且返回整数")
            if main:
                self.main=True
                if self.hosted:params=[("__zh_argc",name),(":",name),("i32",name)]
                fn=[("export",head),("fn",head),("moraine_main" if self.hosted else "main",name)]
            else:fn=([("pub",public)] if public else [])+[("fn",head),(encoded(name.text),name)]
            self.out.emit(0,fn+[("(",name)]+params+[(")",name),("->",ret)]+kind+[("{",head)]+([(comment.text,comment)] if comment else []))
            self.body(1,head,bindings);self.out.emit(0,[("}",head)]);self.comments(0)
        if self.module_mode:
            if not self.public_count:raise ZhError(Tok("",1,1,1),"模块至少需要一个公开函数")
        elif not self.main:raise ZhError(Tok("",1,1,1),"需要函数 主() 返回 整数")
        self.out.capabilities=(["stdout","stderr"] if self.has_output else [])+(["heap"] if self.has_text or self.has_arg_text else [])+(["args"] if self.has_args else [])
        return self.out

def decode_message(message):
    def replace(m):
        try:return bytes.fromhex(m[1]).decode("utf-8")
        except (ValueError,UnicodeError):return m[0]
    message=re.sub(r'\bzh_([0-9a-f]+)\b',replace,message)
    match=re.search(r'expected (\w+), found (\w+)',message)
    reverse={v:k for k,v in TYPES.items()}
    if match and all(t in reverse for t in match.groups()):
        message+="（需要"+reverse[match[1]]+"，实际为"+reverse[match[2]]+"）"
    return message
def diagnostic(path,source,row,col,message):
    rows=source.split("\n")
    line=rows[row-1] if 0<row<=len(rows) else ""
    print(f"{path}:{row}:{col}: error: {decode_message(message)}\n{line}\n"+(" "*max(0,col-1))+"^",file=sys.stderr)
def map_generated(spans,row,col):
    choices=[s for s in spans if s["generated"][0]==row]
    if not choices:return None
    return min(choices,key=lambda s: 0 if s["generated"][1]<=col<s["generated"][2] else abs(s["generated"][1]-col))["source"]

def translate_diagnostic(result,path,source,generated,spans):
    # The shared compiler emits its precise generated line/column. Map back
    # to the original token. Backend/linker diagnostics remain backend errors.
    pattern=re.compile(re.escape(str(generated.resolve()))+r":(\d+):(\d+): error: (.*)")
    for line in result.stderr.splitlines():
        match=pattern.match(line)
        if match:
            row,col=map(int,match.group(1,2))
            mapped=map_generated(spans,row,col)
            if mapped:
                a,b,_=mapped;diagnostic(path,source,a,b,match[3]);return
    sys.stderr.write(result.stderr.replace(str(generated.resolve()),str(path)))

class StopRun(Exception):pass

def run_bounded(binary,cwd,service=False,arguments=()):
    # A normal user stop must unwind the child even if the launcher gets SIGTERM.
    def stop(_signum,_frame):raise StopRun()
    old=signal.signal(signal.SIGTERM,stop)
    try:return _run_bounded(binary,cwd,service,arguments)
    except StopRun:return 143
    finally:signal.signal(signal.SIGTERM,old)

def _run_bounded(binary,cwd,service=False,arguments=()):
    # Only this pure/explicit-output program runs. Drain both pipes so an infinite
    # printer cannot block forever or retain unbounded bytes in memory.
    seconds=30 if service else 5
    deadline=time.monotonic()+seconds
    with subprocess.Popen([str(binary),*arguments],cwd=cwd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
        selector=selectors.DefaultSelector()
        collected={proc.stdout:bytearray(),proc.stderr:bytearray()}
        try:
            for stream in collected:selector.register(stream,selectors.EVENT_READ)
            total=0
            while selector.get_map():
                remain=deadline-time.monotonic()
                if remain<=0:raise subprocess.TimeoutExpired(str(binary),seconds)
                events=selector.select(remain)
                for key,_ in events:
                    block=os.read(key.fileobj.fileno(),4096)
                    if not block:selector.unregister(key.fileobj);continue
                    total+=len(block)
                    if total>65536:
                        proc.kill();proc.wait()
                        print("中文程序输出超过64 KiB，已停止",file=sys.stderr)
                        return 125
                    if service:
                        sink=sys.stdout.buffer if key.fileobj is proc.stdout else sys.stderr.buffer
                        sink.write(block);sink.flush()
                    else:collected[key.fileobj].extend(block)
            status=proc.wait(timeout=max(0.01,deadline-time.monotonic()))
            sys.stdout.buffer.write(collected[proc.stdout]);sys.stdout.buffer.flush()
            sys.stderr.buffer.write(collected[proc.stderr]);sys.stderr.buffer.flush()
            return status if status>=0 else 128-status
        finally:
            selector.close()
            if proc.poll() is None:proc.kill();proc.wait()

def load_project(root):
    from moraine_packages import read_json,valid_config,VERSION
    if root.is_symlink():raise ValueError("项目根目录不能是符号链接")
    root=root.resolve(strict=True)
    config=read_json(root/"moraine.json")
    deps=valid_config(config)
    if any(not VERSION.fullmatch(dep["version"]) for dep in deps.values()):
        raise ValueError("中文实验项目要求依赖使用精确版本，不接受版本范围")
    if "capabilities" not in config or not set(config["capabilities"])<={"stdout","stderr","heap","net.loopback","args","task.parallel","db.local","net.loopback.client","db.mysql.local","ui.desktop","file.read","file.private.read","clock.read"}:
        raise ValueError("中文实验项目必须显式声明 capabilities，只允许 stdout/stderr/heap/net.loopback/args/task.parallel/db.local/net.loopback.client/db.mysql.local/ui.desktop/file.read/file.private.read/clock.read")
    if "file.read" in config["capabilities"] and "file.private.read" not in config["capabilities"]:
        raise ValueError("中文预览只允许明确 file.private.read 与运行时 --private-read 的私有输入")
    return root,config

def validate_locked_dependencies(graph):
    from moraine_packages import VERSION
    for package in graph.packages.values():
        if package is not graph.project and package.content_digest is None:
            raise ValueError("中文实验依赖须通过已验证 .morpkg 安装："+package.config["name"])
        if any(not VERSION.fullmatch(dep["version"]) for dep in package.config.get("dependencies",{}).values()):
            raise ValueError("传递依赖也须声明精确版本")

def locked_snapshot(root,config,mor,destination,draft=False):
    from moraine_packages import resolve_project,safe_read,read_json,canonical,decode_json,MAX_LOCK,MAX_MANIFEST
    graph=resolve_project(root/"moraine.json",config,locked=True)
    if not draft and graph.read_source(graph.project.entry)!=mor.encode("utf-8"):
        raise ValueError("中文源码生成的 .mor 与已锁入口不一致；请明确 lower、审阅生成文件并 project lock")
    validate_locked_dependencies(graph)
    def write(relative,data):
        target=destination/relative
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(data)
    for path in graph.source_hashes:
        write(path.relative_to(root),graph.read_source(path))
    for package in graph.packages.values():
        rel=package.root.relative_to(root)
        write(rel/"moraine.json",canonical(package.config))
        if package.content_digest is not None:
            write(rel/".moraine-package.json",safe_read(root,rel/".moraine-package.json",MAX_MANIFEST))
    if graph.archive_records:
        rel=Path("vendor/.moraine-resolution.json")
        write(rel,safe_read(root,rel,MAX_LOCK))
    lock=safe_read(root,"moraine.lock",MAX_LOCK)
    if canonical(decode_json(lock))!=canonical(graph.lock_data()):
        raise ValueError("项目锁在读取期间变化；拒绝执行")
    write("moraine.lock",lock)
    # Verify the copied exact graph before invoking the ordinary compiler.
    resolve_project(destination/"moraine.json",config,locked=True)
    return destination/config["entry"]

def prepare_locked(root,config,relative,data,out,compiler,source_path,source):
    """Explicitly refresh a locked Chinese application's own entry and lock.
    Never resolve new dependencies or widen capabilities; validate before writing.
    Each replacement is atomic; a hard interruption between them fails locked
    checks rather than running mismatched code. Ordinary I/O failures roll back.
    """
    import fcntl
    from moraine_packages import (resolve_project,safe_read,open_directory,MAX_LOCK,
                                  MAX_MANIFEST,MAX_SOURCE)
    entry=Path(config["entry"])
    if relative!=entry.with_suffix(".zh"):
        raise ValueError("prepare 仅更新与 manifest 入口同目录同名的 .zh/.mor")
    root_fd=open_directory(root,())
    entry_fd=None
    try:
        try:fcntl.flock(root_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise ValueError("已有中文 prepare 在此项目运行") from None
        entry_fd=open_directory(root,entry.parts[:-1])
        old_source=safe_read(root,entry,MAX_SOURCE)
        old_lock=safe_read(root,"moraine.lock",MAX_LOCK)
        old_manifest=safe_read(root,"moraine.json",MAX_MANIFEST)
        # Validate the old lock and all exact archive-installed package contents.
        with tempfile.TemporaryDirectory(prefix="moraine-zh-prepare-") as tmp:
            stage=Path(tmp).resolve()
            generated=out.source().encode("utf-8")
            staged_entry=locked_snapshot(root,config,out.source(),stage,draft=True)
            staged_entry.write_bytes(generated)
            result=subprocess.run([sys.executable,str(compiler),"project","lock","--project",str(stage)],capture_output=True,text=True,timeout=30)
            if result.returncode:
                translate_diagnostic(result,source_path,source,staged_entry,out.spans);return 1
            resolve_project(stage/"moraine.json",config,locked=True)
            new_lock=safe_read(stage,"moraine.lock",MAX_LOCK)
        # Reject any concurrent source, manifest, lock or dependency edit. File
        # writes below use pinned directory descriptors and same-filesystem rename.
        resolve_project(root/"moraine.json",config,locked=True)
        if (safe_read(root,relative,65536)!=data or safe_read(root,entry,MAX_SOURCE)!=old_source
            or safe_read(root,"moraine.lock",MAX_LOCK)!=old_lock
            or safe_read(root,"moraine.json",MAX_MANIFEST)!=old_manifest):
            raise ValueError("prepare 期间项目已变更，请重新执行")
        if generated==old_source and new_lock==old_lock:
            print("中文入口与锁已是最新");return 0
        def mode(fd,name):
            info=os.stat(name,dir_fd=fd,follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
                raise ValueError("prepare 文件必须是普通非链接文件")
            return stat.S_IMODE(info.st_mode)&0o777
        entry_mode=mode(entry_fd,entry.name);lock_mode=mode(root_fd,"moraine.lock")
        with tempfile.TemporaryDirectory(prefix=".moraine-zh-prepare-",dir=root) as work:
            stage_fd=open_directory(Path(work),())
            try:
                def saved(name,content,permissions):
                    fd=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,permissions,dir_fd=stage_fd)
                    with os.fdopen(fd,"wb") as stream:
                        os.fchmod(stream.fileno(),permissions)
                        stream.write(content);stream.flush();os.fsync(stream.fileno())
                saved("new.mor",generated,entry_mode)
                saved("old.mor",old_source,entry_mode)
                saved("new.lock",new_lock,lock_mode)
                # Ensure no intervening editor or package change while staging durable files.
                resolve_project(root/"moraine.json",config,locked=True)
                if (safe_read(root,relative,65536)!=data or safe_read(root,entry,MAX_SOURCE)!=old_source
                    or safe_read(root,"moraine.lock",MAX_LOCK)!=old_lock
                    or safe_read(root,"moraine.json",MAX_MANIFEST)!=old_manifest):
                    raise ValueError("prepare 期间项目已变更，请重新执行")
                os.replace("new.mor",entry.name,src_dir_fd=stage_fd,dst_dir_fd=entry_fd)
                try:
                    os.replace("new.lock","moraine.lock",src_dir_fd=stage_fd,dst_dir_fd=root_fd)
                except OSError:
                    # Do not roll over a fresh editor change.
                    if safe_read(root,entry,MAX_SOURCE)==generated:
                        os.replace("old.mor",entry.name,src_dir_fd=stage_fd,dst_dir_fd=entry_fd)
                    raise
            finally:os.close(stage_fd)
        resolve_project(root/"moraine.json",config,locked=True)
        print("已更新 "+entry.as_posix()+" 和 moraine.lock");return 0
    finally:
        if entry_fd is not None:os.close(entry_fd)
        os.close(root_fd)

def diagnose_overlay(source,path,project_root,target):
    """Check an unsaved Chinese draft without building, running or changing files."""
    from moraine import Compiler,Modules,Error
    from moraine_packages import resolve_project
    from moraine_capabilities import enforce
    from types import SimpleNamespace
    if len(source.encode("utf-8"))>65536:raise ValueError("中文实验源码最多64 KiB")
    if len(source.split("\n"))>2048:raise ValueError("中文实验源码最多2048行")
    if "\x00" in source:raise ValueError("源码不可包含NUL")
    frontend=Frontend(source)
    root,config=load_project(project_root) if project_root is not None and not frontend.module_mode else (path.parent,None)
    if config:frontend.dependencies=config.get("dependencies",{})
    out=frontend.compile()
    mor=out.source()
    if config is not None:
        if not set(out.capabilities)<=set(config["capabilities"]):
            raise ValueError("中文源码需要额外能力："+", ".join(sorted(set(out.capabilities)-set(config["capabilities"]))))
        graph=resolve_project(root/"moraine.json",config,locked=True)
        validate_locked_dependencies(graph)
        entry=graph.project.entry
        audit=graph
    else:
        graph=None;entry=path
        audit=SimpleNamespace(root=root,project=SimpleNamespace(config={"capabilities":out.capabilities}))
    modules=Modules(entry,overlays={entry:mor},project_root=root,package_graph=graph)
    try:
        parsed=modules.parse(entry)
        compiled=Compiler(parsed,target);compiled.compile()
        enforce(modules,parsed,audit)
        if modules.hosted:
            main=compiled.funcs.get("moraine_main")
            if not main or main[4]!="export" or main[2]!="i32" or [t for _,t in main[1]]!=["i32"]:
                raise ValueError("含 hosted 依赖需要主函数显式输出或尚不支持的宿主入口")
    except Error as err:
        origin=err.token.origin
        if origin==entry:
            row=mor.count("\n",0,err.token.pos)+1
            col=err.token.pos-mor.rfind("\n",0,err.token.pos)
            mapped=map_generated(out.spans,row,col)
            if mapped:
                a,b,c=mapped;raise ZhError(Tok("",a,b,c),err.message) from None
        # Never publish dependency diagnostics under a generated or private path.
        where=origin.relative_to(root).as_posix() if origin and root in origin.parents else "编译器/标准库"
        raise ValueError(where+": "+decode_message(err.message)) from None

def main(argv=None):
    parser=argparse.ArgumentParser(prog="moraine zh",description="实验性确定性中文前端；无AI调用。")
    parser.add_argument("command",choices=("check","transpile","map","run","lower","diagnose","prepare"));parser.add_argument("source",type=Path)
    parser.add_argument("--project",type=Path);parser.add_argument("--locked",action="store_true")
    parser.add_argument("--serve",action="store_true",help="明确许可一次有时间上限的本机回环服务运行")
    parser.add_argument("--connect",action="store_true",help="明确许可一次有时间上限的本机HTTP(S)客户端运行")
    parser.add_argument("--desktop",action="store_true",help="明确许可一次有限时间桌面窗口运行")
    parser.add_argument("--private-read",action="store_true",help="明确许可本次项目读取调用者选定的私有文件")
    parser.add_argument("--arg",action="append",default=[],help="显式传入一个参数；最多16个，每个最多256 UTF-8字节")
    args=parser.parse_args(argv)
    source=""
    try:
        root=None;config=None
        if args.arg and (args.command!="run" or args.serve):
            raise ValueError("--arg 仅用于非服务中文 run")
        if len(args.arg)>16 or any(len(value.encode("utf-8"))>256 or "\x00" in value for value in args.arg):
            raise ValueError("参数最多16个、每个256 UTF-8字节，不能含NUL")
        if args.private_read and (args.command!="run" or not args.project or not args.locked):
            raise ValueError("--private-read 仅适用于显式锁定中文项目 run")
        if args.desktop and (args.command!="run" or not args.project or not args.locked or args.serve):
            raise ValueError("--desktop 仅适用于显式锁定中文项目 run，不与 --serve 混用")
        if args.connect and (args.command!="run" or not args.project or not args.locked):
            raise ValueError("--connect 仅适用于显式锁定的中文项目 run")
        if args.serve and args.connect:raise ValueError("--serve 与 --connect 不可同时使用")
        if args.serve and (args.command!="run" or not args.project or not args.locked):
            raise ValueError("--serve 仅适用于显式锁定的中文项目 run")
        if args.project:
            if args.command=="lower" and args.locked:raise ValueError("lower 仅生成可审阅源码，不读取锁")
            if args.command!="lower" and not args.locked:raise ValueError("中文项目检查与运行必须显式 --locked")
            root,config=load_project(args.project)
            private="file.private.read" in config["capabilities"]
            if args.command=="run" and private!=args.private_read:
                raise ValueError("私有文件读取需要明确 file.private.read 与 --private-read")
            desktop="ui.desktop" in config["capabilities"]
            if args.command=="run" and desktop!=args.desktop:
                raise ValueError("桌面窗口需要明确 ui.desktop 与 --desktop")
            client="net.loopback.client" in config["capabilities"]
            if args.command=="run" and client!=args.connect:
                raise ValueError("本机HTTP(S)客户端需要显式 net.loopback.client 权限及 --connect；非客户端项目不得使用 --connect")
            network="net.loopback" in config["capabilities"]
            if args.command=="run" and network!=args.serve:
                raise ValueError("本机回环服务需要显式 net.loopback 权限及 --serve；非网络项目不得使用 --serve")
            from moraine_packages import safe_read
            candidate=Path(os.path.abspath(args.source))
            try:relative=candidate.relative_to(Path(os.path.abspath(args.project)))
            except ValueError:relative=candidate.relative_to(root)
            if relative.suffix!=".zh":raise ValueError("中文项目源码需要项目内 .zh 文件")
            data=safe_read(root,relative,65536)
        else:
            if args.locked or args.command in ("lower","diagnose","prepare"):raise ValueError("项目模式需要 --project")
            fd=os.open(args.source,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW)
            with os.fdopen(fd,"rb") as f:
                if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):raise ValueError("需要普通文件")
                data=f.read(65537)
        if len(data)>65536:raise ValueError("中文实验源码最多64 KiB")
        source=data.decode("utf-8")
        if len(source.split("\n"))>2048:raise ValueError("中文实验源码最多2048行")
        if "\x00" in source:raise ValueError("源码不可包含NUL")
        out=Frontend(source,config.get("dependencies",{}) if config else None).compile()
        if out.module_mode and (args.project or args.command=="run"):
            raise ValueError("中文模块只支持独立 check/transpile/map；包由普通 project lock/package pack 管理，不能直接运行模块")
        if args.arg and "args" not in (config["capabilities"] if config is not None else out.capabilities):
            raise ValueError("--arg 需要中文参数表达式或锁定项目显式 args 权限")
        mor=out.source();compiler=Path(__file__).with_name("moraine.py").resolve()
        if args.command=="lower":
            sys.stdout.write(mor);return 0
        if config is not None and not set(out.capabilities)<=set(config["capabilities"]):
            raise ValueError("中文源码需要额外能力："+", ".join(sorted(set(out.capabilities)-set(config["capabilities"]))))

        if args.command=="prepare":
            return prepare_locked(root,config,relative,data,out,compiler,args.source,source)

        with tempfile.TemporaryDirectory(prefix="moraine-zh-") as tmp:
            temporary=Path(tmp).resolve()
            if root is not None:
                path=locked_snapshot(root,config,mor,temporary,draft=args.command=="diagnose")
                if args.command=="diagnose":
                    # This explicitly requested draft check overlays only the entry in memory.
                    # Dependencies stay locked. No binary, lock, project source or network action.
                    from moraine import Compiler,Modules,Error,host_triple
                    from moraine_packages import resolve_project
                    from moraine_capabilities import enforce
                    from types import SimpleNamespace
                    graph=resolve_project(temporary/"moraine.json",config,locked=True)
                    modules=Modules(path,overlays={path:mor},package_graph=graph)
                    try:
                        parsed=modules.parse(path)
                        compiled=Compiler(parsed,host_triple());compiled.compile()
                        enforce(modules,parsed,graph)
                        if modules.hosted:
                            entry=compiled.funcs.get("moraine_main")
                            if not entry or entry[4]!="export" or entry[2]!="i32" or [t for _,t in entry[1]]!=["i32"]:
                                raise ValueError("含 hosted 依赖需要主函数显式输出或尚不支持的宿主入口")
                    except Error as err:
                        origin=err.token.origin
                        original=modules.sources.get(origin,"")
                        row=original.count("\n",0,err.token.pos)+1
                        col=err.token.pos-original.rfind("\n",0,err.token.pos)
                        shown=path if origin==path else (origin.relative_to(temporary) if origin and temporary in origin.parents else origin)
                        result=SimpleNamespace(stderr=f"{shown}:{row}:{col}: error: {err.message}\n")
                        translate_diagnostic(result,args.source,source,path,out.spans);return 1
                    return 0
                check=subprocess.run([sys.executable,str(compiler),"project","check","--locked","--project",str(temporary)],capture_output=True,text=True,timeout=30)
                if check.returncode:
                    translate_diagnostic(check,args.source,source,path,out.spans);return 1
                if args.command=="transpile":sys.stdout.write(mor);return 0
                if args.command=="map":
                    print(json.dumps({"version":1,"coordinate":"1-based Unicode code points; end exclusive","spans":out.spans},ensure_ascii=False));return 0
                if args.command=="check":return 0
                build=subprocess.run([sys.executable,str(compiler),"project","build","--locked","--project",str(temporary)],capture_output=True,text=True,timeout=60)
                if build.returncode:
                    translate_diagnostic(build,args.source,source,path,out.spans);return 1
                binary=temporary/".moraine"/config["name"]
                if not binary.is_file() or binary.is_symlink():raise ValueError("项目生成的原生程序缺失")
                return run_bounded(binary,temporary,service=args.serve,arguments=args.arg)
            path=temporary/"generated.mor";path.write_text(mor,encoding="utf-8")
            check=subprocess.run([sys.executable,str(compiler),"check",str(path)],capture_output=True,text=True,timeout=30)
            if check.returncode:
                translate_diagnostic(check,args.source,source,path,out.spans);return 1
            # A fixed strict project contract is checked by the same capability
            # auditor. The frontend cannot synthesize arbitrary modules or permissions.
            config={"version":1,"name":"zh-experiment","package_version":"0.1.0","entry":"generated.mor",
                    "capabilities":out.capabilities}
            (path.parent/"moraine.json").write_text(json.dumps(config),encoding="utf-8")
            audit=subprocess.run([sys.executable,str(compiler),"project","check","--project",str(path.parent)],capture_output=True,text=True,timeout=30)
            if audit.returncode:
                translate_diagnostic(audit,args.source,source,path,out.spans);return 1
            if args.command=="transpile":sys.stdout.write(mor);return 0
            if args.command=="map":
                print(json.dumps({"version":1,"coordinate":"1-based Unicode code points; end exclusive","spans":out.spans},ensure_ascii=False));return 0
            if args.command=="check":return 0
            binary=path.with_name("program")
            build=subprocess.run([sys.executable,str(compiler),"build",str(path),"-o",str(binary)],capture_output=True,text=True,timeout=60)
            if build.returncode:
                translate_diagnostic(build,args.source,source,path,out.spans);return 1
            return run_bounded(binary,path.parent,arguments=args.arg)
    except ZhError as err:
        diagnostic(args.source,source,err.token.row,err.token.col,err.message);return 1
    except KeyboardInterrupt:
        return 130
    except subprocess.TimeoutExpired:
        print(f"{args.source}: error: 编译或运行超时",file=sys.stderr);return 124
    except (OSError,ValueError,UnicodeError,RecursionError) as err:
        print(f"{args.source}: error: {err}",file=sys.stderr);return 1
