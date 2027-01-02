"""Experimental deterministic Chinese frontend. Emits ordinary Moraine with source spans."""
from __future__ import annotations
import argparse
from itertools import islice
import unicodedata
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
PURE_STD=frozenset("std:"+n for n in ("vector","core","stats","path","text","bytes","checksum","hash","utf8","json","jsonwrite"))
HOSTED_STD=frozenset("std:"+n for n in ("ws","fs","cli","sqlite","mysql","net","http","httpclient","time","desktop","desktoptext"))
CONTAINER_TYPES={"优先队列":"priority","独占盒":"box"}
VECTOR_OPS={"查看最小":"heap_peek","写入盒":"box_set","读取盒":"box_get","取出盒":"box_take","元素数":"len","追加元素":"vec_push","取末元素":"vec_take","优先入队":"heap_push","取最小":"heap_take"}
CHANNELS={"取消单个任务":"task_cancel","任务已取消":"task_cancelled","取消任务":"channel_cancel","限时等待":"channel_timeout","等待消息":"channel_wait","创建通道":"channel_open","发送消息":"channel_send","接收消息":"channel_receive",
          "关闭通道":"channel_close","释放通道":"channel_drop"}
PARALLEL={"调度任务":"task_schedule","启动任务":"task_start","提交任务":"task_submit","并行流水线":"parallel_pipe","并行映射":"parallel_map","并行直到":"parallel_until"}
VECTOR_NATIVE={"vec_"+t for t in ("u8","i8","u16","i16","u32","i32","u64","i64","string_utf8")}
# Aliases are scoped to the resolved standard module, never to a local identifier.
DATABASE = {
    "打开":"open", "关闭":"close", "预编译":"prepare", "执行一步":"step",
    "释放语句":"finalize", "绑定整数":"bind_i32", "绑定长整数":"bind_i64",
    "绑定文本":"bind_text", "绑定空值":"bind_null", "读取整数":"read_i32",
    "读取长整数":"read_i64", "读取文本":"read_text", "列类型":"kind",
}
MEMBERS = {
    "std:vector": {"读取":"get","查找":"find","交换":"swap","反转":"reverse"},
    "std:bytes": {"解码Base64":"base64_decode"},
    "std:cli": {"端口参数":"port_arg","读取私有文本":"private_text","环境字节":"env_byte","执行并捕获":"capture","输出字节":"output_byte"},
    "std:fs": {"打开目录":"open_arg","下一项":"next","类型":"kind","是文件":"is_file",
               "是目录":"is_directory","是符号链接":"is_symlink","文件大小":"file_size",
               "打开子目录":"open_child","关闭":"close","新建目录":"mkdir_arg",
               "发送文件":"send_file","接收文件":"receive_file","复制":"copy_arg","移动":"move_arg"},
    "std:sqlite": DATABASE,
    "std:mysql": {**DATABASE, "创建连接池":"pool_open", "连接池大小":"pool_size", "空闲连接数":"pool_idle", "借出连接":"acquire",
                  "归还连接":"release", "关闭连接池":"pool_close", "加密连接":"open_tls",
                  "创建加密连接池":"pool_open_tls", "开始事务":"begin", "提交":"commit", "回滚":"rollback",
                  "绑定无符号长整数":"bind_u64", "读取无符号长整数":"read_u64", "影响行数":"affected"},
    "std:desktop": {"窗口宽度":"width","窗口高度":"height","边框":"outline","打开":"open","关闭":"close","清屏":"clear","矩形":"rect","呈现":"present",
                    "像素":"pixel","等待事件":"poll","控件事件":"poll_ui","鼠标键":"button","按键":"key","横坐标":"x","纵坐标":"y",
                    "滑块":"slider","滑块值":"slider_value","切换焦点":"next_focus","复选框":"checkbox","命中复选框":"check_hit","按钮组":"button_bar","命中按钮":"bar_hit","点击按钮":"bar_click",
                    "文本输入":"text_input","读取文本":"read_text","绘制图片":"blit_png"},
    "std:ws": {"升级":"upgrade"},
    "std:net": {"绑定数据报":"udp_bind","接收数据报":"udp_receive","发送数据报":"udp_send",
                "对方端口":"udp_peer","数据字节":"packet_byte","追加字节":"packet_push",
                "数据长度":"packet_size","关闭会话":"ws_close","接收消息":"ws_message","发送消息":"ws_write",
                "清空数据":"packet_reset","接收二进制帧":"ws_receive","发送二进制帧":"ws_send",
                "接收记录":"receive_record","发送记录":"send_record","监听":"listen", "本机端口":"local_port", "接受连接":"accept",
                "轮换工作进程":"worker_rotate", "下一工作请求":"worker_next",
                "分派请求":"worker_dispatch", "结束工作进程":"worker_finish",
                "等待工作进程":"worker_drain", "记录请求":"worker_log",
                "连接":"connect", "截止时间":"deadline", "超时":"timed_out", "关闭":"close"},
    "std:http": {"状态类别":"status_class","响应成功":"is_success","读取请求":"request_rest", "读取查询请求":"request_rest_query",
                 "请求头长度":"received_size", "匹配路径":"rest_route_is", "路径编号":"rest_path_u32",
                 "请求方法":"rest_method", "查询请求方法":"rest_query_method", "查询参数":"rest_query_value",
                 "响应数据":"respond_json_status", "响应错误":"respond_error", "响应错误数据":"respond_json_error"},
    "std:json": {"验证":"validate", "查找字段":"member_utf8", "读取整数":"integer",
                 "读取长整数":"integer_i64", "读取无符号长整数":"integer_u64", "解码文本":"decode_string",
                 "无效位置":"invalid", "字段缺失":"absent", "字段重复":"duplicate",
                 "数组长度":"array_count", "数组元素":"array_at"},
    "std:jsonwrite": {"编码文本":"quote", "编码整数":"integer", "编码长整数":"integer_i64",
                      "编码无符号长整数":"integer_u64"},
}

CONTAINER_NATIVE={prefix+"_"+v[4:] for prefix in CONTAINER_TYPES.values()
                  for v in VECTOR_NATIVE|{"vec_T"} if v!="vec_string_utf8"}

def result_owner(parts):
    ty="".join(x[0] for x in parts)
    match=re.fullmatch(r"outcome<([^,]+),(?:u8|zh_[0-9a-f]+\.[A-Za-z_][A-Za-z0-9_]*)>",ty)
    if not match:return None
    good=match[1]
    return good if good in OWNERS.values() or good in VECTOR_NATIVE or good in CONTAINER_NATIVE or re.fullmatch(r"zh_[0-9a-f]+\.[A-Za-z_][A-Za-z0-9_]*",good) else None
WORDS=set(TYPES)|set(VECTORS)|{"扩为无符号长整数","文本","导入","借用","函数","模块","公开","可变","字节串","切片","设","常量","令","若","否则","当","返回","输出","真","假","参数数量","参数匹配","参数文本有效","结果","匹配","成功","失败","字节数","追加文本","追加参数文本","移动","元素数","追加元素","取末元素","向量","转入文本","取出文本","情形","尝试","且","或","跳出","继续"}
PUNCT=str.maketrans("（）［］，：＝＋－＊／％＜＞！；","()[],:=+-*/%<>!;")
NUMBER=re.compile(r'[0-9]+\.[0-9]+(?:[eE][+-]?[0-9]+)?(?:f32|f64)?|[0-9]+(?:[iu](?:8|16|32|64))?')
OPS=("{","}","[","]","&&","||","==","!=","<=",">=","+=","-=","*=","/=","%=","(",")",",",":",".","=","+","-","*","/","%","<",">","!")
PREC={"或":1,"||":1,"且":2,"&&":2,"==":3,"!=":3,"<":4,">":4,"<=":4,">=":4,"+":5,"-":5,"*":6,"/":6,"%":6}
@dataclass(frozen=True)
class Tok:
    text:str
    row:int
    col:int
    end:int
class ZhError(Exception):
    def __init__(self,t,message,code=None,replacement=None):
        self.token=t;self.message=message
        self.code=code;self.replacement=replacement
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

def format_line(raw,items,stack):
    # Copy the original spelling, including full-width punctuation and JSON escapes.
    generic={"独占盒","优先队列","可选","有值","无值","结果","向量","列表","字典","集合","成功","失败","解析为","严格解析为","反序列化"}
    prefix={"若","当","返回","输出","且","或","匹配","否则","尝试"}
    pieces=[];prev="";tight=False;was_angle=False
    for i,t in enumerate(items):
        word=t.text
        angle=word=="<" and (prev in generic or prev==":" or (i>=2 and items[i-2].text=="函数"))
        closing=word==">" and bool(stack) and stack[-1].text=="<"
        scope=word==":" and prev==":"
        unary=word=="!" or (word=="-" and (not prev or prev in prefix or
            prev in PREC or prev in {"(",",","[","=","+=","-=","*=","/=","%=","!"}))
        call=word in ("(","[") and ((ident(prev) and prev not in prefix) or prev in (")","]") or
            was_angle)
        if i and not (tight or call or angle or closing or word in {",",":",".",")","]"}):
            pieces.append(" ")
        pieces.append(raw[t.col-1:t.end-1])
        if word in ("(","[","{") or angle:stack.append(t)
        elif word in (")","]","}") or closing:
            if not stack or stack.pop().text!={")":"(","]":"[","}":"{",">":"<"}[word]:
                raise ZhError(t,"括号不匹配")
        tight=unary or scope or angle or word in (".","(","[")
        prev=word;was_angle=closing
    return "".join(pieces)


def format_source(source):
    """Preserve physical rows and block depth. Never load imports or run a project."""
    def fingerprint(rows):
        return [(depth,tuple((t.row,t.text) for t in items),
                 (comment.row,comment.text) if comment else None)
                for depth,items,comment in rows]
    try:
        rows=scan(source)
        lines=source.split("\n")
        output=[""]*len(lines)
        stack=[]
        for depth,items,comment in rows:
            index=(items[0] if items else comment).row-1
            raw=lines[index].removesuffix("\r")
            if not items:
                output[index]=raw
                continue
            line="    "*depth+format_line(raw,items,stack)
            if comment:line+="  "+raw[comment.col-1:]
            output[index]=line
        if stack:raise ZhError(stack[-1],"括号未闭合")
        newline="\r\n" if "\r\n" in source else "\n"
        result=newline.join(output).rstrip("\r\n")
        if result:result+=newline
        if fingerprint(rows)!=fingerprint(scan(result)):
            raise ValueError("格式化改变了词法结果，已保留原文")
        return result
    except ZhError as err:
        raise ValueError(f"{err.token.row}:{err.token.col}: {err.message}") from None


def local_record(records,kind):
    if isinstance(kind,str) and kind.startswith("local:"):
        return records.get(kind[6:])
    return None


class Line:
    generic=None
    native_trait=False
    def __init__(self,tokens,aliases=(),is_text=None,in_main=False):
        self.tokens=tokens;self.i=0;self.aliases=aliases;self.binding_kind=is_text or (lambda name:False);self.is_text=lambda name:self.binding_kind(name) if self.binding_kind(name) in ("owner","borrow") else False;self.in_main=in_main
        self.records={}
        self.byte_argument=None;self.auto_borrow=None;self.object_arg=None;self.literal_arg=None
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
        if t.text==self.generic:return ("T",t)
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
        elif self.peek().text in CONTAINER_TYPES:
            marker=self.take()
            item,arg=self.option_type()[1]
            native=CONTAINER_TYPES[marker.text]+"_"+item
            if native not in CONTAINER_NATIVE:raise ZhError(arg,"容器元素仅支持固定宽度整数")
            yes=(native,marker);owned=True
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
    def option_type(self):
        lt=self.need("<");item=self.scalar();gt=self.need(">")
        return [("<",lt),item,(">",gt)]

    def option_value(self,ctor,kind,depth):
        start=self.need("(")
        if ctor.text=="无值" and self.peek().text!=")":
            raise ZhError(self.peek(),"无值不能携带参数")
        value=self.expr(1,depth+1) if ctor.text=="有值" else []
        end=self.need(")")
        return [("some" if value else "none",ctor),("::",ctor)]+kind+[("(",start)]+value+[(")",end)]

    def typ(self,allow_borrow=False):
        if self.peek().text=="可选":
            return [("option",self.take())]+self.option_type()
        if self.peek().text=="结果":
            t=self.take();lt=self.need("<");yes,comma,no=self.result_payloads();gt=self.need(">")
            return [("outcome",t),("<",lt),yes,(",",comma),no,(">",gt)]
        if self.peek().text=="借用":
            t=self.take()
            if not allow_borrow:raise ZhError(t,"借用只能作为函数形参，不能存储或返回")
            mutable=self.accept("可变")
            if self.peek().text in CONTAINER_TYPES:
                marker=self.take()
                item,arg=self.option_type()[1]
                native=CONTAINER_TYPES[marker.text]
                if native+"_"+item not in CONTAINER_NATIVE:raise ZhError(arg,"容器元素仅支持固定宽度整数")
                return [("borrow mut" if mutable else "borrow",t),(native+"<"+item+">",marker)]
            if mutable:raise ZhError(mutable,"可变借用形参需要独占盒或优先队列")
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
    def text_key(self):
        if self.peek().text.startswith('"'):return self.literal().text
        arg=self.name()
        if not self.is_text(arg.text):raise ZhError(arg,"字典键需要文本")
        name=encoded(arg.text)
        return f"borrow {name},len({name})"

    def expr(self,minp=1,depth=0):
        if depth>=32:self.fail("表达式嵌套超过32层")
        t=self.take()
        if t.text in ("-","!"):out=[("(",t),(t.text,t)]+self.expr(7,depth+1)+[(")",t)]
        elif t.text=="(":
            out=[("(",t)]+self.expr(1,depth+1)+[(")",self.need(")"))]
        elif isinstance(self.binding_kind(t.text),tuple):
            info=self.binding_kind(t.text)
            self.need(".");op=self.take();self.need("(")
            table=info[0]=="字典"
            direct=info[0] in ("集合","数值字典")
            slot=info[2] if direct else info[2]+"_keys" if table else info[3][0][0]
            if op.text=="数量":
                out=[(f"to_i32(to_f64(len({slot})))",t)]
            elif direct:
                key=[(self.text_key(),op)] if info[1]=="文本" else self.expr(1,depth+1)
                if op.text==("包含" if info[0]=="集合" else "包含键"):method="map_contains"
                elif info[0]=="数值字典" and op.text=="读取":method="map_get"
                else:raise ZhError(op,"不支持的集合或字典操作")
                out=[(method+"("+slot+",",op)]+key+[(")",op)]
            elif table and op.text=="包含键":
                key=self.text_key()
                out=[(f"map_contains({slot},{key})",op)]
            elif not table and op.text=="包含" and info[1] not in self.records:
                if self.peek().text.startswith('"'):
                    literal=self.literal()
                    value=[(literal.text,literal)]
                else:value=self.expr(1,depth+1)
                out=[(f"vec_contains({slot},",op)]+value+[(")",op)]
            else:raise ZhError(op,"当前集合不支持此方法")
            self.need(")")
        elif t.text in ("真","假"):out=[("true" if t.text=="真" else "false",t)]
        elif NUMBER.fullmatch(t.text):out=[(t.text,t)]
        elif t.text in ("成功","失败"):
            lt=self.need("<");yes,comma,no=self.result_payloads();gt=self.need(">")
            self.need("(")
            out=[("ok" if t.text=="成功" else "err",t),("::",t),("<",lt),yes,(",",comma),no,(">",gt),("(",t)]+self.expr(1,depth+1)+[(")",self.need(")"))]
        elif t.text in CHANNELS and self.peek().text=="(":
            out=[(CHANNELS[t.text],t),("(",self.take())]
            if t.text!="任务已取消":out+=self.expr(1,depth+1)
            if t.text in ("发送消息","限时等待"):
                out += [(",",self.need(","))]+self.expr(1,depth+1)
            out.append((")",self.need(")")))
        elif t.text in ("提交任务","启动任务","调度任务") and self.peek().text=="(":
            start=self.take();worker=self.name()
            out=[(PARALLEL[t.text],t),("(",start),(encoded(worker.text),worker)]
            for _ in range(2):
                out += [(",",self.need(","))]+self.expr(1,depth+1)
            out.append((")",self.need(")")))
        elif t.text in PARALLEL and self.peek().text=="(":
            start=self.take();worker=self.name()
            out=[(PARALLEL[t.text],t),("(",start),(encoded(worker.text),worker)]
            if t.text=="并行流水线":
                comma=self.need(",");consumer=self.name()
                out.extend([(",",comma),(encoded(consumer.text),consumer)])
            for mutable in (False,True):
                out.extend([(",",self.need(",")),("borrow",self.need("借用"))])
                if mutable:out.append(("mut",self.need("可变")))
                name=self.name()
                if self.binding_kind(name.text)!="vec_u32":
                    raise ZhError(name,"并行映射需要无符号整数向量")
                if mutable and name.text==source.text:
                    raise ZhError(name,"并行输入和输出不能使用同一向量")
                if not mutable:source=name
                out.append((encoded(name.text),name))
            for _ in range(2 if t.text=="并行直到" else 1):
                out += [(",",self.need(","))]+self.expr(1,depth+1)
            out.append((")",self.need(")")))
        elif t.text in ("转入文本","取出文本"):
            self.need("(");queue=self.name();comma=self.need(",");text=self.name();end=self.need(")")
            if self.binding_kind(queue.text)!="vec_string_utf8" or self.is_text(text.text)!="owner":raise ZhError(t,"显式转移需要具名文本向量与拥有文本")
            out=[("textvec_push_move" if t.text=="转入文本" else "textvec_pop_move",t),("(",t),(encoded(queue.text),queue),(",",comma),(encoded(text.text),text),(")",end)]
        elif t.text in VECTOR_OPS and self.peek().text=="(":
            self.need("(");name=self.name()
            kind=self.binding_kind(name.text)
            if isinstance(kind,str) and kind.startswith("box_"):
                if t.text not in ("写入盒","读取盒","取出盒"):raise ZhError(name,"需要独占盒操作")
            elif isinstance(kind,str) and kind.startswith("priority_"):
                if t.text not in ("元素数","优先入队","取最小","查看最小"):raise ZhError(name,"优先队列禁止普通向量操作")
            elif kind not in VECTOR_NATIVE:raise ZhError(name,"需要具名拥有向量")
            out=[(VECTOR_OPS[t.text],t),("(",t),(encoded(name.text),name)]
            if t.text in ("追加元素","优先入队","写入盒"):
                comma=self.need(",");out += [(",",comma)]+self.expr(1,depth+1)
            out.append((")",self.need(")")))
        elif t.text in ("有值","无值") and self.peek().text=="<":
            out=self.option_value(t,self.option_type(),depth)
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
        elif t.text=="扩为无符号长整数" and self.peek().text=="(":
            out=[("widen_u64",t),("(",self.need("("))]+self.expr(1,depth+1)+[(")",self.need(")"))]
        elif t.text=="字节数":
            self.need("(");name=self.name();value=encoded(name.text)
            record=local_record(self.records,self.binding_kind(name.text))
            if record and self.accept("."):
                field=self.name()
                if record["fields"].get(field.text)!="文本":raise ZhError(field,"需要文本字段")
                value+="."+encoded(field.text)
            elif not self.is_text(name.text):raise ZhError(name,"字节数需要具名拥有文本或只读借用文本")
            out=[("len",t),("(",t),(value,name),(")",self.need(")"))]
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
                if kind not in VECTOR_NATIVE | CONTAINER_NATIVE or kind=="vec_string_utf8":
                    raise ZhError(name,"可变借用仅支持整数向量、独占盒或优先队列")
                out=[("borrow",t),("mut",mutable),(encoded(name.text),name)]
            elif local_record(self.records, kind) and self.accept("."):
                field = self.name()
                if local_record(self.records, kind)["fields"].get(field.text) != "文本":
                    raise ZhError(field, "结构字段只支持只读借用文本")
                out = [("borrow",t),(encoded(name.text),name),(".",field),(encoded(field.text),field)]
            elif not self.is_text(name.text) and kind not in VECTOR_NATIVE and kind not in CONTAINER_NATIVE and not (isinstance(kind,str) and (kind.startswith("borrow-record:") or re.fullmatch(r"zh_[0-9a-f]+\.[A-Za-z_][A-Za-z0-9_]*",kind))):
                raise ZhError(name,"借用仅支持已声明的拥有文本或只读借用文本、已知拥有结构")
            else:out=[("borrow",t),(encoded(name.text),name)]
        elif ident(t.text) and t.text not in WORDS:
            if t.text=="主" and self.peek().text=="(":raise ZhError(t,"主函数不能作为普通函数调用")
            out=[(encoded(t.text),t)]
            receiver=False
            package=False
            local=local_record(self.records,self.binding_kind(t.text))
            if t.text==self.generic and self.accept("."):
                method=self.name()
                if self.peek().text!="(":raise ZhError(method,"特征方法需要参数列表")
                out=[("T",t),(".",method),(method.text if self.native_trait else encoded(method.text),method)]
            elif local and self.accept("."):
                member=self.name()
                if self.peek().text=="(":
                    method=local["methods"].get(member.text)
                    if not method:raise ZhError(member,"结构没有此方法："+member.text)
                    out=[(encoded(method),member)]
                    receiver=True
                else:
                    if member.text not in local["fields"]:raise ZhError(member,"结构没有此字段："+member.text)
                    out.extend([(".",member),(encoded(member.text),member)])
            elif self.accept("."):
                qualifier=encoded(t.text)
                if t.text not in self.aliases:
                    record=self.binding_kind(t.text)
                    match=re.fullmatch(r"(?:borrow-record:)?(zh_[0-9a-f]+)\.[A-Za-z_][A-Za-z0-9_]*",record or "")
                    if match:
                        qualifier=match[1]
                        receiver=True
                    else:raise ZhError(t,"需要已导入的包别名或已知的包结构实例")
                package=True
                member=self.take()
                native_member=bool(re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',member.text))
                mapped=MEMBERS.get(self.aliases.get(t.text),{}).get(member.text)
                if receiver and self.peek().text!="(":raise ZhError(member,"实例方法需要括号和参数列表")
                if not native_member and not mapped:
                    if not ident(member.text) or member.text in WORDS or self.peek().text!="(":
                        raise ZhError(member,"中文包成员仅支持明确的公开函数调用")
                out=[(qualifier,t),('.',member),(member.text if native_member else mapped or encoded(member.text),member)]
                if self.peek().text==":" and self.i+2<len(self.tokens) and self.tokens[self.i+1].text==":" and self.tokens[self.i+2].text=="<":
                    first=self.need(":");second=self.need(":");lt=self.need("<")
                    out += [(":",first),(":",second),("<",lt),self.scalar()]
                    comma=self.accept(",")
                    if comma:out += [(",",comma),self.scalar()]
                    out.append((">",self.need(">")))
                    if self.peek().text!="(":raise ZhError(member,"泛型调用需要参数列表")
                elif self.peek().text==":":out+=self.variant_suffix()
                elif self.peek().text!="(":raise ZhError(member,"软件包成员必须作为公开函数调用或限定枚举变体")
            elif self.peek().text==":" and self.i+1<len(self.tokens) and self.tokens[self.i+1].text==":":
                out.extend([(":",self.take()),(":",self.take()),("<",self.need("<")),self.scalar(),(">",self.need(">"))])
                if self.peek().text!="(":raise ZhError(t,"泛型调用需要参数列表")
            if self.accept("("):
                callee=out[2][0] if package else out[0][0]
                index=1 if receiver else 0
                out.append(("(",t))
                if receiver:
                    if package or local["owned"]:out.append(("borrow",t))
                    out.append((encoded(t.text),t))
                    if self.peek().text!=")":out.append((",",t))
                if self.peek().text!=")":
                    while True:
                        if self.object_arg and self.peek().text=="{":
                            token=self.peek()
                            out.append(("borrow "+self.object_arg(),token))
                        elif not package and self.literal_arg and self.peek().text.startswith('"'):
                            out.extend(self.literal_arg(self.literal(False),callee,index))
                        elif package and self.byte_argument and self.peek().text.startswith('"'):
                            out.extend(self.byte_argument(self.literal()))
                        else:
                            arg=self.peek()
                            if (self.auto_borrow and self.i+1<len(self.tokens)
                                    and self.tokens[self.i+1].text in (",",")")
                                    and self.auto_borrow(arg,qualifier if package else None,callee,index)):
                                out.append(("borrow",arg))
                            out.extend(self.expr(1,depth+1))
                        index+=1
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
        self.lines=[];self.spans=[];self.scopes={}
    def emit(self,depth,parts):
        text="    "*depth
        for value,t in parts:
            if text.strip():text+=" "
            start=len(text)+1;text+=value
            self.spans.append({"generated":[len(self.lines)+1,start,len(text)+1],"source":[t.row,t.col,t.end]})
        self.lines.append(text)
    def source(self):return "\n".join(self.lines)+"\n"

WEB_METHODS = {"获取":"GET", "提交":"POST", "修改":"PUT", "补丁":"PATCH", "删除":"DELETE"}


def endpoint_headers(rows):
    seen = set()
    for index, (depth, tokens, _) in enumerate(rows):
        if depth != 0 or tokens[0].text != "接口":
            continue
        line = Line(tokens)
        line.need("接口")
        verb = line.take()
        method = WEB_METHODS.get(verb.text)
        if not method:
            raise ZhError(verb, "接口方法应为" + "、".join(WEB_METHODS))
        literal = line.literal()
        path = json.loads(literal.text)
        name = line.name()
        line.done(True)
        if len(path)>128 or not re.fullmatch(r"/|(?:/[a-zA-Z0-9_-]+)+(?:/:id)?", path):
            raise ZhError(literal, "接口路径无效，仅支持末尾的 /:id 参数")
        if path == "/health" or (method, path) in seen:
            raise ZhError(literal, "接口路径已保留或重复")
        if len(seen) >= 64:
            raise ZhError(verb, "最多支持 64 条路由")
        if name.text in ("主", "业务", "路由") or len(name.text)>64:
            raise ZhError(name, "接口处理函数名无效")
        seen.add((method, path))
        yield index, method, path, name


def endpoint_routes(source):
    return [[verb, path, name.text] for _, verb, path, name in endpoint_headers(scan(source))]


def endpoint_inventory(source):
    """Describe explicit guards only, never infer access from the handler name."""
    rows=scan(source)
    for i,verb,path,name in endpoint_headers(rows):
        guards=[]
        for depth,tokens,_ in rows[i+1:]:
            if depth is None:continue
            if depth!=1 or tokens[0].text!="使用":break
            guards.append("".join(t.text for t in tokens[1:]))
        yield [verb,path,name.text,guards]


def endpoint_lines(source, anchor, comment=None):
    # Keep diagnostics on the original declaration or return statement.
    for depth, tokens, _ in scan(source):
        yield depth, [Tok(t.text, anchor.row, anchor.col, anchor.end) for t in tokens], comment
        comment = None


def request_rule(line, ty):
    rule = line.take()
    if rule.text in ("正数", "非负"):
        if ty.text not in ("整数", "长整数"):
            raise ZhError(rule, "正数和非负校验需要整数或长整数")
        zero = "0i64" if ty.text == "长整数" else "0"
        op = "<=" if rule.text == "正数" else "<"
        return f"{{value}} {op} {zero}"
    if rule.text == "整数范围":
        if ty.text not in ("整数","长整数"):raise ZhError(rule,"整数范围需要整数或长整数")
        def bound():
            sign="-" if line.accept("-") else ""
            value=line.take()
            if not re.fullmatch(r"[0-9]{1,19}",value.text):raise ZhError(value,"整数范围需要十进制常量")
            limit=2**(63 if ty.text=="长整数" else 31)
            n=int(sign+value.text)
            if not -limit<=n<limit:raise ZhError(value,"整数范围超出字段类型")
            return n
        line.need("(");low=bound();line.need(",");high=bound();line.need(")")
        if low>high:raise ZhError(rule,"整数范围下限不能超过上限")
        suffix="i64" if ty.text=="长整数" else ""
        return f"{{value}} < {low}{suffix} 或 {{value}} > {high}{suffix}"
    if rule.text == "字节范围":
        if ty.text != "文本":
            raise ZhError(rule, "字节范围校验需要文本")
        line.need("(")
        low = line.take()
        line.need(",")
        high = line.take()
        line.need(")")
        if not all(re.fullmatch(r"[0-9]{1,4}", t.text) for t in (low, high)) or not 0 <= int(low.text) <= int(high.text) <= 1024:
            raise ZhError(rule, "字节范围需要 0 至 1024 之间的整数，最小值不得超过最大值")
        return f"字节数({{value}}) < {int(low.text)}u32 或 字节数({{value}}) > {int(high.text)}u32"
    raise ZhError(rule, "校验规则应为正数、非负、整数范围或字节范围")


def endpoint_statement(row, method, dynamic, records, used):
    depth, tokens, comment = row
    if depth != 1:
        yield row
        return
    words = [t.text for t in tokens]
    line = Line(tokens)
    # Generated bindings must not shadow names used by the handler.
    def temporary(prefix):
        name = prefix + str(tokens[0].row)
        while name in used:
            name += "_"
        used.add(name)
        return name

    if words[0] == "设" and words[2:5] == ["=", "请求", "."] and len(words)>5 and words[5] in ("解析为","严格解析为"):
        line.i = 1
        item = line.name()
        line.i = 6
        line.need("<")
        ty = line.name()
        line.need(">")
        line.need("(")
        line.need(")")
        line.done()
        record = records.get(ty.text)
        if not record:
            raise ZhError(ty, "请求解析需要本地结构")
        decoder = "严格反序列化" if words[5]=="严格解析为" else "反序列化"
        body = temporary("接口正文")
        path_arg = ", 编号" if method == "PUT" and dynamic and record["model"] else ""
        yield from endpoint_lines(f"""    设 {body} = 尝试 请求.正文文本()
    设 {item.text} = JSON.{decoder}<{ty.text}>({body}{path_arg})""", tokens[5], comment)
        for field, rule in record["rules"].items():
            test = rule.format(value=item.text + "." + field)
            yield from endpoint_lines(f"""    若 {test}
        返回 失败(1u8)""", ty)
        return
    if (len(words) >= 5 and words[0] == "返回" and words[2] == "." and words[4] == "("
            and words[3] in ("创建", "更新", "删除") and words[1] in records and records[words[1]]["model"]):
        model, op = words[1], words[3]
        required = {"创建":"POST", "更新":"PUT", "删除":"DELETE"}[op]
        if method != required or (op != "创建" and not dynamic):
            suffix = " 且路径以 /:id 结尾" if op != "创建" else ""
            raise ZhError(tokens[3], f"{op}响应简写需要 {required}{suffix}")
        line.i = 5
        if op != "创建":
            line.need("编号")
            if op == "更新":
                line.need(",")
        item = line.name() if op != "删除" else tokens[5]
        line.need(")")
        line.done()
        if op == "更新":
            key = next((k for k,v in records[model]["keys"].items() if v == "id"), None)
            if not key:
                raise ZhError(tokens[1], "更新需要映射 id 字段")
            yield from endpoint_lines(f"""    若 {item.text}.{key} != 编号
        返回 失败(1u8)""", item)
        count = temporary("接口行数")
        status = 201 if op == "创建" else 200
        yield from endpoint_lines(f"""    常量 {count} = {model}.{op}(连接, {item.text})
    返回 成功(写入响应(请求, {count}, {status}))""", item, comment)
        return
    yield row


def expand_endpoints(rows, records):
    used = {t.text for _, tokens, _ in rows for t in tokens}
    result = []
    cursor = 0
    for index, method, path, name in endpoint_headers(rows):
        result.extend(rows[cursor:index])
        cursor = index + 1
        dynamic = path.endswith("/:id")
        params = "请求: 借用 网页.Request, 连接: 整数" + (", 编号: 整数" if dynamic else "")
        header = f"函数 {name.text}({params}) 返回 结果<整数, 字节>"
        result.extend(endpoint_lines(header, name, rows[index][2]))
        login=False
        permission=False
        while cursor < len(rows):
            depth,markers,note=rows[cursor]
            if depth is None:
                result.append(rows[cursor])
                cursor+=1
                continue
            if depth!=1 or markers[0].text!="使用":break
            guard=Line(markers)
            guard.need("使用")
            stage=guard.take()
            if stage.text=="登录验证":
                if login:raise ZhError(stage,"登录验证不能重复")
                guard.done()
                login=True
                test,status="请求.已登录()",401
            elif stage.text=="管理员验证":
                if not login:raise ZhError(stage,"管理员验证前需要使用 登录验证")
                if permission:raise ZhError(stage,"不能重复或混用权限验证和管理员验证")
                guard.done();permission=True
                test,status="请求.管理员()",403
            elif stage.text=="权限验证":
                if not login:raise ZhError(stage,"权限验证前需要使用 登录验证")
                if permission:raise ZhError(stage,"权限验证不能重复")
                guard.need("(")
                literal=guard.literal()
                guard.need(")")
                guard.done()
                label=json.loads(literal.text)
                if not ident(label) or len(label.encode())>128:
                    raise ZhError(literal,"权限名需要 1 至 128 个 UTF-8 字节的标识符")
                permission=True
                test,status=f'请求.有权限("{label}")',403
            else:raise ZhError(stage,"接口中间件支持登录验证、管理员验证和权限验证")
            result.extend(endpoint_lines(f"""    若 !{test}
        返回 成功(请求.错误({status}))""",stage,note))
            cursor+=1
        if cursor >= len(rows) or rows[cursor][0] != 1:
            raise ZhError(name, "接口需要缩进一级的函数体")
        _, tokens, comment = rows[cursor]
        if len(tokens) < 3 or tokens[0].text != "返回" or tokens[1].text not in ("分页", "统一分页", "详情") or not ident(tokens[2].text):
            while cursor < len(rows) and rows[cursor][0] != 0:
                result.extend(endpoint_statement(rows[cursor], method, dynamic, records, used))
                cursor += 1
            continue
        line = Line(tokens)
        line.need("返回")
        mode = line.take()
        model = line.name()
        line.done()
        if method != "GET" or dynamic != (mode.text == "详情"):
            raise ZhError(mode, "分页需要静态获取接口，详情需要以 /:id 结尾的获取接口")
        cursor += 1
        following = next((row for row in rows[cursor:] if row[0] is not None), None)
        if following and following[0] != 0:
            raise ZhError(following[1][0], "分页或详情简写必须是接口的唯一语句")
        if mode.text=="统一分页":
            record=records.get(model.text)
            if not record or not record.get("model"):
                raise ZhError(model,"统一分页需要映射到 ORM 的结构")
            key=next((k for k,v in record["keys"].items() if v=="id"),None)
            if key is None:raise ZhError(model,"统一分页需要映射主键")
            helper="接口统一分页"+name.text
            result.extend(endpoint_lines(f"""    常量 页码 = 尝试 请求.分页页码()
    常量 条数 = 尝试 请求.分页条数()
    常量 偏移 = 尝试 请求.分页起点(页码, 条数)
    设 数据 = 事务(连接, {helper}(页码, 条数, 偏移))
    匹配 数据
        成功 分页正文
            返回 成功(请求.响应(200, 分页正文))
        失败 分页错误
            返回 成功(请求.错误(503))""", mode, comment))
            result.extend(endpoint_lines(f"""函数 {helper}(连接: 整数, 页码: 整数, 条数: 整数, 偏移: 整数) 返回 结果<文本, 字节>
    设 总数 = {model.text}.查询().计数()
    设 内容 = {model.text}.查询().排序({key}, 升序).限制(条数).偏移(偏移).获取全部()
    设 正文 = JSON.序列化(内容)
    设 封装 = 尝试 网页.分页数据(总数, 页码, 条数, 正文)
    返回 成功(移动 封装)""", model))
            continue
        arg, query, response = ("编号", "查询", "详情响应") if dynamic else ("偏移", "分页查询", "列表响应")
        helper = "接口读取" + name.text
        if not dynamic:
            result.extend(endpoint_lines("    常量 偏移 = 尝试 请求.分页偏移()", mode))
        result.extend(endpoint_lines(f"""    设 数据 = {helper}(连接, {arg})
    返回 成功(网页.{response}(请求.响应句柄(), 移动 数据))""", mode, comment))
        result.extend(endpoint_lines(f"""函数 {helper}(连接: 整数, {arg}: 整数) 返回 结果<文本, 字节>
    设 内容 = 尝试 {model.text}.{query}(连接, {arg})
    设 正文 = JSON.序列化(内容)
    返回 成功(移动 正文)""", model))
    result.extend(rows[cursor:])
    return result


class Frontend:
    def __init__(self,source,dependencies=None,root=None):
        self.root=root;self.public_types={};self.parameters={};self.page_fields={}
        self.dependencies=dependencies;self.aliases={};self.imported_packages=set()
        self.list_types={};self.list_functions={};self.list_return=None;self.tx_callbacks={};self.tx_wrappers={}
        self.records={};self.receivers={}
        self.line_count=source.count("\n")+1
        self.rows=scan(source);self.i=0;self.out=Emitter();self.main=False;self.in_main=False;self.output=False;self.functions=set();self.signatures={};self.type_params={}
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
        self.frames=[];self.includes={};self.has_text=False;self.temp_id=0;self.loop_depth=0;self.iterating=[]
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
    def byte_argument(self,depth,literal):
        data=json.loads(literal.text).encode("utf-8")
        if not 1<=len(data)<=256:raise ZhError(literal,"包调用的字面量需要1至256个UTF-8字节")
        self.temp_id+=1
        name="__zh_bytes_"+str(self.temp_id)
        array=",".join(str(b)+"u8" for b in data)
        self.out.emit(depth,[(f"let {name}:[u8;{len(data)}]=[{array}];",literal)])
        return [(f"slice({name},0u32,{len(data)}u32)",literal)]

    def public_returns(self,alias,where):
        """Read only public entry signatures. The locked compiler checks the full graph."""
        from moraine import Parser, Error, STD_MODULES
        from moraine_packages import safe_read, decode_json, valid_config, MAX_MANIFEST, MAX_SOURCE
        spec=self.aliases[alias]
        if spec in self.public_types:return self.public_types[spec]
        if spec.startswith("std:"):
            path=STD_MODULES[spec]
            raw=safe_read(path.parent,path.name,MAX_SOURCE)
        else:
            dep=self.dependencies[spec[4:]]
            folder=Path(dep["path"])
            if not self.root:return {}
            try:
                cfg=decode_json(safe_read(self.root,folder/"moraine.json",MAX_MANIFEST))
                valid_config(cfg,dependent=True)
                if cfg["package_version"]!=dep["version"] or cfg["name"]!=folder.name:
                    raise ZhError(where,"安装的包与项目声明不一致")
                raw=safe_read(self.root,folder/cfg["entry"],MAX_SOURCE)
            except FileNotFoundError:
                # Explicitly typed sources can still be lowered before installation.
                self.public_types[spec]={}
                return {}
        try:
            funcs,_,_,enums,records=Parser(raw.decode("utf-8")).file()
        except Error as exc:
            raise ZhError(where,"无法读取公开签名："+exc.message) from None
        names={v:[k] for k,v in TYPES.items()}
        names["string_utf8"]=["文本"]
        for n,members,public in records:
            if public and n.text.endswith("_Page"):
                self.page_fields[alias,n.text]=[(field.text,ty) for field,ty in members]
        for n,_,public in records+enums:
            if public:names[n.text]=[alias,".",n.text]
        result={}
        for n,args,ret,_,mode in funcs:
            if mode!="pub":continue
            self.parameters[encoded(alias),n.text]=[ty for _,ty in args]
            if ret in TYPES.values():result[n.text]=names[ret]
            pair=re.fullmatch(r"outcome<([^,]+),([^,]+)>",ret)
            if pair and pair[1] in names and pair[2] in names:
                result[n.text]=["结果","<",*names[pair[1]],",",*names[pair[2]],">"]
        self.public_types[spec]=result
        return result

    def auto_borrow(self,arg,qualifier,callee,index):
        kind=self.binding_kind(arg.text)
        if not kind:return False
        if qualifier:
            alias=next(a for a in self.aliases if encoded(a)==qualifier)
            self.public_returns(alias,arg)
        params=self.parameters.get((qualifier,callee),())
        if index>=len(params):return False
        expected=params[index]
        if expected in ("borrow[u8]","borrow [u8]"):return kind in ("owner","borrow")
        if not expected.startswith("borrow "):return False
        record=expected[7:]
        if qualifier:record=qualifier+"."+record
        return kind in (record,"borrow-record:"+record)

    def call_type(self,rhs):
        if len(rhs)<3 or rhs[-1].text!=")":return []
        first=rhs[0]
        param=self.type_params.get(first.text)
        if param and len(rhs)>=8 and rhs[6].text=="(" and [t.text for t in rhs[1:4]]==[":",":","<"] and rhs[5].text==">":
            # Only substitute in the declared return type. The native checker
            # still validates the constraint and every actual argument.
            return [rhs[4].text if word==param else word for word in self.call_type([first]+rhs[6:])]
        start=3 if rhs[1].text=="." else 1
        if len(rhs)<=start or rhs[start].text!="(":return []
        level=0
        for token in rhs[start:-1]:
            if token.text=="(":level+=1
            if token.text==")":level-=1
            if level<=0:return []
        if level!=1:return []
        if start==1:return [t.text for t in self.signatures.get(first.text,())]
        alias=first.text
        if isinstance(self.binding_kind(alias),tuple):
            if rhs[2].text=="数量":return ["整数"]
            if rhs[2].text in ("包含","包含键"):return ["布尔"]
            return []
        local=local_record(self.records,self.binding_kind(alias))
        if local:
            method=local["methods"].get(rhs[2].text)
            return [t.text for t in self.signatures.get(method,())]
        if alias not in self.aliases:
            record=self.binding_kind(alias) or ""
            qualifier=record.removeprefix("borrow-record:").split(".")[0]
            alias=next((a for a in self.aliases if encoded(a)==qualifier),None)
            if alias is None:return []
        member=rhs[2].text
        native=MEMBERS.get(self.aliases[alias],{}).get(member,member if member.isascii() else encoded(member))
        return self.public_returns(alias,first).get(native,[])

    def infer_binding(self,line):
        # Keep the explicit declaration path for all ownership and type checks.
        eq=line.peek()
        rhs=line.tokens[line.i+1:]
        if not rhs:raise ZhError(eq,"等号后需要初始值")
        first=rhs[0]
        kind=None
        if len(rhs)==1 and first.text.startswith('"'):kind="文本"
        elif len(rhs)==1 and first.text in ("真","假"):kind="布尔"
        elif len(rhs)==1 or (len(rhs)==2 and first.text=="-"):
            number=rhs[-1].text
            if NUMBER.fullmatch(number):
                suffix=re.search(r"(?:[iu](?:8|16|32|64)|f32|f64)$",number)
                native=suffix[0] if suffix else ("f64" if "." in number else "i32")
                kind=next(k for k,v in TYPES.items() if v==native)
        if len(rhs)==3 and rhs[1].text==".":
            record=local_record(self.records,self.binding_kind(first.text))
            if record:
                kind=record["fields"].get(rhs[2].text)
                if kind=="文本":raise ZhError(rhs[2],"文本字段不可隐式复制，请直接输出")
        attempt=first.text=="尝试"
        inferred=self.call_type(rhs[1:] if attempt else rhs)
        if attempt:
            inferred=inferred[2:inferred.index(",")] if inferred[:1]==["结果"] else []
            if len(rhs)==3 and rhs[1].text=="移动":
                binding=self.binding_kind(rhs[2].text)
                if isinstance(binding,str) and binding.startswith("result:") and binding[7:] in CONTAINER_NATIVE:
                    prefix,item=binding[7:].split("_",1)
                    marker=next(k for k,v in CONTAINER_TYPES.items() if v==prefix)
                    element=self.generic if item=="T" else next(k for k,v in TYPES.items() if v==item)
                    inferred=[marker,"<",element,">"]
            container=len(inferred)==4 and inferred[0] in CONTAINER_TYPES and inferred[1]=="<" and inferred[3]==">"
            if not container and len(inferred)!=1 and not (len(inferred)==3 and inferred[1]=="."):inferred=[]
        if inferred:
            annotation=[Tok(v,first.row,first.col,first.end) for v in inferred]
            line.tokens=line.tokens[:line.i]+[Tok(":",eq.row,eq.col,eq.end)]+annotation+line.tokens[line.i:]
            return
        if not kind:
            if len(rhs)>2 and rhs[1].text==".":
                raise ZhError(rhs[2],"无法推导 "+rhs[2].text+" 的返回类型，请检查公开签名、已安装依赖或显式标注类型")
            raise ZhError(eq,"无法推导此表达式的类型，请显式标注，例如 设 数量: 整数 = 计算()")
        line.tokens=line.tokens[:line.i]+[Tok(":",eq.row,eq.col,eq.end),Tok(kind,first.row,first.col,first.end)]+line.tokens[line.i:]

    def list_layout(self,ty):
        fields=list(self.records[ty.text]["fields"].values()) if ty.text in self.records else [ty.text]
        types=["string_utf8" if f=="文本" else TYPES.get(f) for f in fields]
        if any("vec_"+str(k) not in VECTOR_NATIVE for k in types):
            raise ZhError(ty,"列表元素和结构字段支持定宽整数或文本")
        return types

    def list_signature(self,line):
        line.need("列表");line.need("<");ty=line.take();line.need(">")
        if ty.text not in self.list_types:
            types=self.list_layout(ty)
            if len(types)>15:raise ZhError(ty,"跨函数列表最多支持15个结构字段")
            native="__zh_list_"+encoded(ty.text)
            self.list_types[ty.text]=native
            fields=",".join(f"c{i}:vec_{k}" for i,k in enumerate(types))
            self.out.emit(0,[(f"owned struct {native} {{failed:bool,{fields}}}",ty)])
            # A failed allocation must never expose partially filled columns.
            empty=" ".join(f"using v{i}=vec::<{k}>();" for i,k in enumerate(types))
            args=",".join(f"move v{i}" for i in range(len(types)))
            self.out.emit(0,[(f"fn {native}_error()->{native} {{ {empty} using bad={native}(true,{args}); return move bad; }}",ty)])
        return ty

    def list_binding(self,ty,base):
        columns=[(f"{base}.c{i}",k) for i,k in enumerate(self.list_layout(ty))]
        return ("列表",ty.text,base,tuple(columns))

    def collection_failure(self):
        if self.in_main:return "return 75;"
        if not self.list_return:
            if self.return_type[0][0]=="outcome" and self.return_type[4][0]=="u8":
                return "return err::"+"".join(k for k,_ in self.return_type[1:])+"(75u8);"
            raise ZhError(self.current(),"列表操作需要主函数、列表函数或返回字节错误的结果函数")
        return "using __zh_error="+self.list_types[self.list_return.text]+"_error(); return move __zh_error;"

    @staticmethod
    def copy_column(emit,src,slot,col,native,index,fail):
        ix=index
        emit(f"var {ix}:u32=0u32; while {ix}<len({slot}) {{",src)
        if native=="string_utf8":
            emit(f"using copy=string_utf8(); if !textvec_copy_at({slot},{ix},copy) || !textvec_push_move({col},copy) {{{fail}}}",src)
        else:
            emit(f"if !vec_push({col},{slot}[{ix}]) {{{fail}}}",src)
        emit(f"{ix}={ix}+1u32; }}",src)

    def list_call(self,line,depth,prefix):
        name=line.name();line.need("=");fn=line.name();line.need("(")
        params,ret=self.list_functions[fn.text]
        fail=self.collection_failure()
        def emit(code,token):
            self.out.emit(depth,[(code,token)])
        args=[]
        for i,ty in enumerate(params):
            if i:line.need(",")
            if ty is None:
                args.append(line.expr())
                continue
            src=line.name();info=self.binding_kind(src.text)
            if not isinstance(info,tuple) or info[:2]!=("列表",ty.text):
                raise ZhError(src,"参数需要列表<"+ty.text+">")
            if info[2] in self.includes:raise ZhError(src,"包含关联的只读列表不能作为普通列表参数传递")
            dest=prefix+"_arg"+str(i)
            columns=[]
            for j,(slot,native) in enumerate(info[3]):
                col=dest+"_c"+str(j)
                columns.append("move "+col)
                emit(f"using {col}=vec::<{native}>();",src)
                self.copy_column(emit,src,slot,col,native,col+"_index",fail)
            emit(f"using {dest}={self.list_types[ty.text]}(false,"+",".join(columns)+");",src)
            args.append([("move "+dest,src)])
        line.need(")");line.done()
        parts=[(f"using {prefix}={encoded(fn.text)}(",fn)]
        for i,arg in enumerate(args):
            if i:parts.append((",",fn))
            parts.extend(arg)
        self.out.emit(depth,parts+[(");",fn)])
        emit(f"if {prefix}.failed {{{fail}}}",fn)
        self.frames[-1][name.text]=self.list_binding(ret,prefix)

    def bind_models(self):
        for record in self.records.values():
            if not record.get("model"):continue
            alias,model=record["model"]
            if alias.text not in self.aliases or not self.aliases[alias.text].startswith("pkg:"):
                raise ZhError(alias,"映射需要已导入的模型包")
            self.public_returns(alias.text,alias)
            members=self.page_fields.get((alias.text,model.text+"_Page"))
            if not members:raise ZhError(model,"未找到对象分页类型，请启用 objects 并安装生成的模型包")
            expected={"col_"+record["keys"][field]:"vec_"+("string_utf8" if ty=="文本" else TYPES[ty])
                      for field,ty in record["fields"].items()}
            if dict(members)!=expected:raise ZhError(model,"映射列名或类型与模型不一致，请检查主键和所有字段")
            record["order"]=[key[4:] for key,_ in members]

    def multi_query(self, depth, op, module, model, base, conn, filters, sort, descending, limit, offset, count_target=None, aggregate=None):
        prefix = module+"."+model+"_chain_"
        if aggregate and (module,model+"_chain_aggregate") not in self.parameters:
            raise ZhError(op,"模型包缺少聚合功能，请重新生成并安装 ORM 包")
        if count_target and (module,model+"_chain_count") not in self.parameters:
            raise ZhError(op,"模型包缺少计数功能，请重新生成并安装 ORM 包")
        if (module,model+"_chain_open") not in self.parameters:
            raise ZhError(op,"模型包缺少多条件查询，请重新生成并安装 ORM 包")
        # Evaluate every expression before opening the statement. No early
        # return between open and finish, including when a binding fails.
        def emit(code, token):
            self.out.emit(depth,[(code,token)])
        def local(name, kind, expr, token):
            self.out.emit(depth,[(f"let {base}_{name}:{kind}=",token)]+expr+[(";",token)])
        local("conn","i32",conn,op)
        plan = []
        values = []
        for i,(column,cmp,kind,value,token) in enumerate(filters,1):
            plan.extend([str(column)+"u8",str(cmp)+"u8"])
            if kind=="text":
                arg=value[0][0]
            else:
                local(str(i),kind,value,token)
                arg=f"{base}_{i}"
            values.append((kind,arg,token))
        if any(cmp>10 for _,cmp,_,_,_ in filters) and (module,model+"_chain_groups") not in self.parameters:
            raise ZhError(op,"分组查询需要重新生成并安装支持条件组的 ORM 包")
        size = len(plan)
        if not plan:
            plan.append("0u8")
        emit(f"let {base}_plan:[u8;{len(plan)}]=[{','.join(plan)}];",op)
        view = f"slice({base}_plan,0u32,{size}u32)"
        if aggregate:
            target,column,mode=aggregate
            emit(f"let {base}_stmt:i32=try {prefix}aggregate({base}_conn,{view},{column},{mode});",op)
        elif count_target:
            emit(f"let {base}_stmt:i32=try {prefix}count({base}_conn,{view});",op)
        else:
            local("limit","i32",limit,op)
            local("offset","i32",offset,op)
            emit(f"let {base}_stmt:i32=try {prefix}open({base}_conn,{view},{sort},{descending},{base}_limit);",op)
        emit(f"var {base}_status:i32=0;",op)
        for i,(kind,arg,token) in enumerate(values,1):
            emit(f"if {base}_status==0 {{{base}_status={module}.chain_bind_{kind}({base}_stmt,{i},{arg});}}",token)
        if aggregate:
            summary="true" if mode==6 else "false"
            emit(f"using {encoded(target.text)}=try {module}.chain_aggregate_finish({base}_stmt,{base}_status,{summary});",target)
            self.has_text=True
            return
        if count_target:
            emit(f"var {encoded(count_target.text)}:i64=try {module}.chain_count_finish({base}_stmt,{base}_status);",count_target)
            return
        emit(f"using {base}=try {prefix}finish({base}_stmt,{base}_status,{len(values)+1},{base}_offset);",op)

    def relation(self,line,parent,child,op,include=False):
        """Resolve only generator-declared relationships in a common package."""
        if not child or not child.get("model"):
            raise ZhError(op,"关联需要已映射的子模型")
        pa,pn=parent["model"]
        ca,cn=child["model"]
        if self.aliases[pa.text]!=self.aliases[ca.text] or pa.text!=ca.text:
            raise ZhError(op,"关联的两个模型必须来自同一导入的 ORM 包")
        module=encoded(pa.text)
        prefix=pn.text+"_relation_"+cn.text+"_"
        candidates=[field for field,key in child["keys"].items()
                    if (module,prefix+key) in self.parameters]
        requested=None
        jsonkey=cn.text
        if line.accept(","):
            if include and line.peek().text.startswith('"'):
                jsonkey=json.loads(line.literal().text)
            else:
                requested=line.name()
                if include and line.accept(","):
                    jsonkey=json.loads(line.literal().text)
        if requested:
            if requested.text not in candidates:raise ZhError(requested,"指定字段不是已声明的外键关联")
            candidates=[requested.text]
        if len(candidates)!=1:
            raise ZhError(op,"未声明一对多关联，或存在多个外键，请明确指定关联字段")
        field=candidates[0]
        if not ident(jsonkey) or len(jsonkey)>63:
            raise ZhError(op,"包含键需要有效标识符，最多63个字符")
        native=pn.text+"_include_"+cn.text+"_"+child["keys"][field]
        if include and (module,native) not in self.parameters:
            raise ZhError(op,"模型包缺少包含关联接口，请重新生成 ORM 包")
        return field,module,native,jsonkey

    def eager_include(self,depth,op,base,parent,conn,includes):
        if not includes:return
        # Preserve positional alignment to parent IDs, including empty child arrays.
        primary=next(field for field,key in parent["keys"].items() if key=="id")
        slot=base+".col_"+parent["keys"][primary]
        fail=self.collection_failure()
        def emit(code):self.out.emit(depth,[(code,op)])
        emit(f"if len({slot})>20u32 {{{fail}}}")
        cache=[]
        for i,(module,native,key) in enumerate(includes):
            dest=base+"_include_"+str(i)
            index=dest+"_index"
            emit(f"using {dest}=vec::<string_utf8>(); var {index}:u32=0u32;")
            emit(f"while {index}<len({slot}) {{")
            emit(f"using row=try {module}.{native}({conn},{slot}[{index}]);")
            emit(f"if !textvec_push_move({dest},row) {{{fail}}} {index}={index}+1u32; }}")
            cache.append((key,dest))
        self.includes[base]=cache

    def page_bounds(self,depth,base,page,includes):
        token,number,size=page
        maximum=20 if includes else 128
        def literal(expr):
            if len(expr)==4 and [x[0] for x in expr[:2]]==["(","-"] and expr[3][0]==")":
                value=literal(expr[2:3])
                return -value if value is not None else None
            if len(expr)==1 and re.fullmatch(r"[0-9]{1,10}(?:i32)?",expr[0][0]):
                return int(expr[0][0].removesuffix("i32"))
            return None
        n,k=literal(number),literal(size)
        if n is not None and not 1<=n<=2147483647:
            raise ZhError(number[0][1],"页码应为 1 到 2147483647")
        if k is not None and not 1<=k<=maximum:
            raise ZhError(size[0][1],f"每页条数应为 1 到 {maximum}")
        if n and k and (n-1)*k>2147483647:
            raise ZhError(token,"分页偏移超出整数范围")
        # Evaluate both arguments once, before opening a database statement.
        num,rows,start=base+"_page",base+"_rows",base+"_start"
        for name,expr in ((num,number),(rows,size)):
            self.out.emit(depth,[(f"let {name}:i32=",token)]+expr+[(";",token)])
        fail=self.collection_failure()
        self.out.emit(depth,[(f"if {num}<1 || {rows}<1 || {rows}>{maximum} {{{fail}}}",token)])
        self.out.emit(depth,[(f"if {num}-1>2147483647/{rows} {{{fail}}}",token)])
        self.out.emit(depth,[(f"let {start}:i32=({num}-1)*{rows};",token)])
        return [(rows,token)],[(start,token)]

    def query_chain(self, depth, line, op, ty, record, base, conn, target, relation_filter=None):
        if line.tokens[0].text != "设" or self.return_type[0][0] != "outcome" or self.return_type[4][0] != "u8":
            raise ZhError(op,"链式查询需要设和返回字节错误的结果函数")
        alias, model = record["model"]
        fields, keys = record["fields"], record["keys"]
        suffix = "all"
        sort, descending = 1, "false"
        limit, offset = [("20",op)], [("0",op)]
        filters = [relation_filter] if relation_filter else []
        includes=[]
        seen = set()
        group = None
        page = None
        operators = ("==","<","<=",">",">=")
        while True:
            if not line.peek().text:
                self.comments(depth)
                if self.i >= len(self.rows) or not self.rows[self.i][1] or self.rows[self.i][1][0].text != ".":
                    if group is not None:raise ZhError(op,"条件组缺少 .结束组()")
                    raise ZhError(op,"链式查询请用获取、获取全部、计数或聚合方法结束，续行多缩进一级")
                indent, more, comment = self.rows[self.i]
                closing = len(more)>1 and more[1].text=="结束组"
                if indent != depth+1+int(group is not None and not closing):
                    raise ZhError(more[0],"查询续行缩进一级，条件组内部再缩进一级")
                self.i += 1
                if comment:self.out.emit(depth,[(comment.text,comment)])
                line.tokens = more
                line.i = 0
                last = more[-1]
                line.eof = Tok("",last.row,last.end,last.end)
            line.need(".")
            part = line.take()
            if part.text=="条件组":
                if group is not None:raise ZhError(part,"条件组暂不支持嵌套")
                line.need("(");line.need(")")
                group=len(filters)
                continue
            if part.text=="结束组":
                line.need("(");line.need(")")
                if group is None:raise ZhError(part,"没有对应的条件组")
                if len(filters)-group<2:raise ZhError(part,"条件组需要一个条件和至少一个或者")
                # Tens digit marks first, intermediate and last comparisons.
                for i in range(group,len(filters)):
                    col,cmp,kind,expr,token=filters[i]
                    flag=10 if i==group else 30 if i==len(filters)-1 else 20
                    filters[i]=(col,cmp+flag,kind,expr,token)
                group=None
                continue
            if group is not None:
                required="条件" if len(filters)==group else "或者"
                if part.text!=required:raise ZhError(part,"组内应使用"+required+"，完成后调用结束组")
            elif part.text=="或者":
                raise ZhError(part,"或者需要放在条件组内")
            if part.text not in ("条件","或者","包含") and part.text in seen:
                raise ZhError(part,"查询步骤不能重复："+part.text)
            if ((part.text=="分页" and seen.intersection(("限制","偏移"))) or
                    (part.text in ("限制","偏移") and page is not None)):
                raise ZhError(part,"分页不能与限制或偏移同时使用")
            seen.add(part.text)
            line.need("(")
            aggregates=AGGREGATES
            if part.text=="包含":
                child=line.name()
                _,module,native,key=self.relation(line,record,self.records.get(child.text),part,include=True)
                if key in keys.values() or key in [v[2] for v in includes] or len(includes)>=3:
                    raise ZhError(part,"包含键与字段或其他关联重复，每次最多包含三个关联")
                includes.append((module,native,key))
                line.need(")")
                continue
            if page is not None and part.text in aggregates+("计数",):
                raise ZhError(part,"计数和聚合统计全部匹配记录，请移除分页")
            if includes and part.text in aggregates+("计数",):
                raise ZhError(part,"包含仅适用于获取或获取全部，不支持聚合或计数")
            if part.text in aggregates:
                field=line.name()
                line.need(")")
                line.done()
                if seen.intersection(("排序","限制","偏移")):
                    raise ZhError(part,"聚合统计全部匹配记录，请移除排序、限制和偏移")
                if fields.get(field.text) not in ("整数","长整数"):
                    raise ZhError(field,"聚合需要映射的整数或长整数字段")
                column=record["order"].index(keys[field.text])+1
                self.multi_query(depth,op,encoded(alias.text),model.text,base,conn,filters,
                                 sort,descending,limit,offset,aggregate=(target,column,aggregates.index(part.text)+2))
                return "owner"
            if part.text == "计数":
                line.need(")")
                line.done()
                if seen.intersection(("排序","限制","偏移")):
                    raise ZhError(part,"计数统计全部匹配记录，请移除排序、限制和偏移")
                self.multi_query(depth,op,encoded(alias.text),model.text,base,conn,filters,
                                 sort,descending,limit,offset,count_target=target)
                return False
            if part.text in ("获取","获取全部"):
                line.need(")")
                line.done()
                break
            if part.text in ("条件","或者","排序"):
                field = line.name()
                if field.text not in fields:
                    raise ZhError(field,"查询字段未映射："+field.text)
                key = keys[field.text]
                if part.text == "排序":
                    sort = record["order"].index(key)+1
                    line.need(",")
                    direction = line.take()
                    if direction.text not in ("升序","降序"):
                        raise ZhError(direction,"排序方向需要升序或降序")
                    descending = "true" if direction.text=="降序" else "false"
                else:
                    suffix = "by_"+key
                    cmp = line.take()
                    if cmp.text not in operators:
                        raise ZhError(cmp,"条件需要 ==、<、<=、> 或 >=")
                    if len(filters)>=7:
                        raise ZhError(part,"每次查询最多 7 个条件，另保留一个偏移参数")
                    kind = fields[field.text]
                    if fields[field.text]=="文本":
                        value = line.name()
                        if not self.is_text(value.text):
                            raise ZhError(value,"文本条件需要具名文本")
                        expr = [("borrow "+encoded(value.text),value)]
                    else:
                        expr = line.expr(4)
                    filters.append((record["order"].index(key)+1,operators.index(cmp.text)+1,
                                    "text" if kind=="文本" else TYPES[kind],expr,cmp))
            elif part.text=="分页":
                number=line.expr(4)
                line.need(",")
                page=(part,number,line.expr(4))
            elif part.text in ("限制","偏移"):
                start = line.peek()
                value = line.expr(4)
                if len(value)==1 and re.fullmatch("[0-9]{1,10}",start.text) and part.text=="限制" and not 1<=int(start.text)<=128:
                    raise ZhError(start,"限制条数应为 1 到 128")
                if part.text=="限制":limit=value
                else:offset=value
            else:
                raise ZhError(part,"查询支持条件、排序、分页、限制、偏移、包含、获取、获取全部、计数、求和、平均值、最小值、最大值和统计")
            line.need(")")
        if page is not None:
            limit,offset=self.page_bounds(depth,base,page,includes)
        module = encoded(alias.text)
        if includes:
            # Evaluate the connection once, as includes share this handle.
            self.out.emit(depth,[(f"let {base}_include_conn:i32=",op)]+conn+[(";",op)])
            conn=[(base+"_include_conn",op)]
        if relation_filter or len(filters)>1:
            self.multi_query(depth,op,module,model.text,base,conn,filters,sort,descending,limit,offset)
        else:
            # Preserve single-filter compatibility with existing 0.7 packages.
            fn = model.text+"_chain_"+suffix
            if (module,fn) not in self.parameters:
                raise ZhError(op,"模型包缺少链式查询，请启用 objects 并重新生成安装")
            args = list(conn)
            if filters:
                _,code,_,expr,token = filters[0]
                args += [(f",{code},",token)]+expr
            args += [(f",{sort},{descending},",op)]+limit+[(",",op)]+offset
            self.out.emit(depth,[(f"using {base}=try {module}.{fn}(",op)]+args+[(");",op)])
        if includes:self.eager_include(depth,op,base,record,conn[0][0],includes)
        cols = [(base+".col_"+keys[f],k) for f,k in zip(fields,self.list_layout(ty))]
        return ("列表",ty.text,base,tuple(cols))

    def model_binding(self,depth,line,comment):
        tokens=line.tokens
        if len(tokens)<7 or tokens[0].text not in ("设","常量") or tokens[2].text!="=":return False
        attempt=tokens[3].text=="尝试"
        start=4 if attempt else 3
        record=self.records.get(tokens[start].text)
        if len(tokens)<=start+2 or tokens[start+1].text!=".":return False
        if tokens[start+2].text=="关联查询":
            parent=local_record(self.records,self.binding_kind(tokens[start].text))
            if not parent or not parent.get("model"):raise ZhError(tokens[start],"关联查询需要已映射的父对象")
            target=line.name();line.need("=");line.accept("尝试")
            source=line.name();line.need(".");op=line.need("关联查询");line.need("(")
            ty=line.name();child=self.records.get(ty.text)
            if target.text in self.frames[-1]:raise ZhError(target,"重复的变量名")
            if not any("连接" in frame for frame in self.frames):raise ZhError(op,"关联查询需要当前连接")
            field,_,_,_=self.relation(line,parent,child,op)
            line.need(")")
            primary=next(f for f,k in parent["keys"].items() if k=="id")
            expr=[(encoded(source.text)+"."+encoded(primary),source)]
            index=child["order"].index(child["keys"][field])+1
            self.temp_id+=1
            base="__zh_db_"+str(self.temp_id)
            result=self.query_chain(depth,line,op,ty,child,base,[(encoded("连接"),op)],target,(index,1,"i32",expr,op))
            self.frames[-1][target.text]=result
            if comment:self.out.emit(depth,[(comment.text,comment)])
            return True
        if not record or not record.get("model"):return False
        target=line.name();line.need("=");line.accept("尝试")
        ty=line.name();line.need(".");op=line.take()
        if target.text in self.frames[-1]:raise ZhError(target,"重复的变量名")
        alias,model=record["model"]
        prefix=encoded(alias.text)+"."+model.text+"_"
        line.need("(")
        implicit = op.text=="查询" and line.peek().text==")"
        short_id=None
        if implicit:
            if not any("连接" in frame for frame in self.frames):
                raise ZhError(op,"查询需要当前连接或显式传入连接")
            conn=[(encoded("连接"),op)]
            line.need(")")
            chain=True
        else:
            conn=line.expr()
            chain=False
            if op.text=="查询" and line.accept(")"):
                next_row=self.i
                while next_row<len(self.rows) and self.rows[next_row][0] is None:next_row+=1
                continuation=line.peek().text=="." or (next_row<len(self.rows) and
                    self.rows[next_row][0]==depth+1 and self.rows[next_row][1] and self.rows[next_row][1][0].text==".")
                if continuation:chain=True
                else:
                    if not any("连接" in frame for frame in self.frames):
                        raise ZhError(op,"主键简写查询需要当前连接")
                    short_id=conn
                    conn=[(encoded("连接"),op)]
            else:line.need(",")
        fields=record["fields"];keys=record["keys"]
        reverse={v:k for k,v in keys.items()}
        self.temp_id+=1
        base="__zh_db_"+str(self.temp_id)
        def emit(code):self.out.emit(depth,[(code,op)])
        if chain:
            result=self.query_chain(depth,line,op,ty,record,base,conn,target)
        elif op.text in ("创建","更新"):
            if attempt:raise ZhError(op,"创建和更新返回受影响行数，请检查返回值")
            item=line.name();line.need(")");line.done()
            if self.binding_kind(item.text)!="local:"+ty.text:raise ZhError(item,"写入需要同类型的具名对象")
            args=[]
            for key in record["order"]:
                field=reverse[key]
                args.append(("borrow " if fields[field]=="文本" else "")+encoded(item.text)+"."+encoded(field))
            fn=prefix+("create" if op.text=="创建" else "update")
            decl="let" if tokens[0].text=="常量" else "var"
            self.out.emit(depth,[(f"{decl} {encoded(target.text)}:i32={fn}(",op)]+conn+[(","+",".join(args)+");",item)])
            result=False
        elif op.text=="删除":
            if attempt:raise ZhError(op,"删除返回受影响行数，请检查返回值")
            key=line.expr();line.need(")");line.done()
            decl="let" if tokens[0].text=="常量" else "var"
            self.out.emit(depth,[(f"{decl} {encoded(target.text)}:i32={prefix}delete(",op)]+conn+[(",",op)]+key+[(");",op)])
            result=False
        elif op.text in ("查询","分页查询"):
            if (not attempt and short_id is None) or tokens[0].text!="设":raise ZhError(op,"查询请使用设和尝试")
            if self.return_type[0][0]!="outcome" or self.return_type[4][0]!="u8":
                raise ZhError(op,"模型查询需要返回字节错误的结果函数")
            if short_id is None:
                arg=line.expr();line.need(")")
            else:arg=short_id
            line.done()
            many=op.text=="分页查询"
            fn=prefix+("objects" if many else "find")
            self.out.emit(depth,[(f"using {base}=try {fn}(",op)]+conn+[(",",op)]+arg+[(");",op)])
            if many:
                cols=[(base+".col_"+keys[f],k) for f,k in zip(fields,self.list_layout(ty))]
                result=("列表",ty.text,base,tuple(cols))
            else:
                args=[]
                for i,(field,kind) in enumerate(fields.items()):
                    var=base+"_"+str(i)
                    call=f"{prefix}get_{keys[field]}(borrow {base})"
                    if kind=="文本":
                        emit(f"using {var}=try {call};")
                        args.append("move "+var)
                    else:args.append(call)
                emit(f"using {encoded(target.text)}={encoded(ty.text)}("+",".join(args)+");")
                result="local:"+ty.text
            self.has_text=True
        else:raise ZhError(op,"模型支持创建、更新、删除、查询和分页查询")
        self.frames[-1][target.text]=result
        if comment:self.out.emit(depth,[(comment.text,comment)])
        return True

    def json_binding(self,depth,line,comment):
        # Recognize only direct bindings, leaving user-defined packages alone.
        tokens=line.tokens
        if (len(tokens)<6 or tokens[0].text!="设" or tokens[2].text!="=" or
                tokens[3].text!="JSON" or tokens[4].text!="." or "JSON" in self.aliases or
                tokens[5].text not in ("序列化","反序列化","严格反序列化")):return False
        name=line.name();line.need("=");line.need("JSON");line.need(".");op=line.take()
        if name.text in self.frames[-1]:raise ZhError(name,"重复的变量名")
        strict=op.text=="严格反序列化"
        reading=strict or op.text=="反序列化"
        many=False
        if reading:
            line.need("<")
            many=bool(line.accept("列表"))
            if many:line.need("<")
            ty=line.name()
            if many:line.need(">")
            line.need(">")
        line.need("(");source=line.name()
        path_id = line.name() if reading and not many and line.accept(",") else None
        line.need(")");line.done()
        info=self.binding_kind(source.text)
        if reading:
            if not self.is_text(source.text):raise ZhError(source,"反序列化需要具名文本")
            record=self.records.get(ty.text)
        else:
            many=isinstance(info,tuple) and info[0]=="列表"
            record=self.records.get(info[1]) if many else local_record(self.records,info)
            if record:ty=record["name"]
        if not record:raise ZhError(source,"JSON 转换需要本地结构或结构列表")
        if path_id and not record.get("model"):
            raise ZhError(path_id,"指定编号需要映射模型")
        fields=record["fields"]
        if any(TYPES.get(k) not in ("i32","i64","u64","bool") and k!="文本" for k in fields.values()):
            raise ZhError(op,"JSON 字段支持整数、长整数、无符号长整数、布尔和文本")
        if many:self.list_layout(ty)
        if self.in_main:fail="return 77;"
        elif self.return_type[0][0]=="outcome" and self.return_type[4][0]=="u8":
            fail="return err::"+"".join(k for k,_ in self.return_type[1:])+"(77u8);"
        else:raise ZhError(op,"JSON 转换需要主函数或返回字节错误的结果函数")
        self.has_text=True
        self.temp_id+=1
        pre="__zh_json_"+str(self.temp_id)+"_"
        src=encoded(source.text);dst=encoded(name.text)
        spec="std:json" if reading else "std:jsonwrite"
        lib=self.json_modules[spec]
        def emit(code):
            self.out.emit(depth,[(code,op)])
        def append(value):
            literal=json.dumps(value,ensure_ascii=False)
            emit(f"if !str_append({dst},{literal}) {{{fail}}}")
        index=pre+"i"
        if reading:
            size=pre+"size";at=pre+"at";n=pre+"n"
            emit(f"let {size}:u32=len({src}); if !{lib}.validate(borrow {src},{size}) {{{fail}}}")
            if "文本" in fields.values():
                emit(f"using {pre}buf=alloc_u8(1024u32); if !buffer_ok({pre}buf) {{{fail}}}")
            if many:
                columns=[]
                for i,k in enumerate(self.list_layout(ty)):
                    slot=pre+"col"+str(i)
                    emit(f"using {slot}=vec::<{k}>();")
                    columns.append((slot,k))
                emit(f"let {n}:u32={lib}.array_count(borrow {src},0u32,{size}); if {n}>4096u32 {{{fail}}}")
                emit(f"var {at}:u32={lib}.skip(borrow {src},0u32,{size})+1u32; var {index}:u32=0u32;")
                emit(f"while {index}<{n} {{")
            else:emit(f"let {at}:u32=0u32;")
            # Each required mapped key is checked exactly once by member_utf8.
            # A path-supplied id only counts when present in the JSON object.
            expected=pre+"expected"
            if strict:
                emit(f"var {expected}:u32={len(fields)}u32;")
            args=[]
            for i,(field,kind) in enumerate(fields.items()):
                field=record["keys"][field]
                key=pre+"key"+str(i);pos=pre+"pos"+str(i);v=pre+"v"+str(i)
                emit(f'using {key}=string_utf8(); if !str_append({key},"{field}") {{{fail}}}')
                emit(f"let {pos}:u32={lib}.member_utf8(borrow {src},{at},{size},borrow {key});")
                if path_id and field == "id":
                    if strict:
                        emit(f"if {pos}=={lib}.absent() {{{expected}={expected}-1u32;}}")
                    # Only absence is optional. Reject duplicates and conflicting IDs.
                    emit(f"let {v}:i32={encoded(path_id.text)}; if {pos}!={lib}.absent() {{")
                    emit(f"if {pos}>={size} {{{fail}}}")
                    emit(f"match {lib}.integer(borrow {src},{pos},{size}) {{ok(x) {{if x!={v} {{{fail}}}}} err(e) {{{fail}}}}} }}")
                    args.append(v)
                    continue
                emit(f"if {pos}>={size} {{{fail}}}")
                if kind=="文本":
                    emit(f"let {v}len:u32={lib}.decode_string(borrow {src},{pos},{size},borrow mut {pre}buf);")
                    emit(f"using {v}=string_utf8(); if {v}len>1024u32 || !str_append({v},borrow {pre}buf,{v}len) {{{fail}}}")
                    args.append("move "+v)
                else:
                    native=TYPES[kind]
                    reader={"i32":"integer","i64":"integer_i64","u64":"integer_u64","bool":"boolean"}[native]
                    init={"i32":"0","i64":"0i64","u64":"0u64","bool":"false"}[native]
                    val="x!=0" if native=="bool" else "x"
                    emit(f"var {v}:{native}={init}; match {lib}.{reader}(borrow {src},{pos},{size}) {{ok(x) {{{v}={val};}} err(e) {{{fail}}}}}")
                    args.append(v)
                if many:
                    push="textvec_push_move" if kind=="文本" else "vec_push"
                    emit(f"if !{push}({columns[i][0]},{v}) {{{fail}}}")
            if strict:
                emit(f"if {lib}.object_count(borrow {src},{at},{size})!={expected} {{{fail}}}")
            if many:
                emit(f"{index}={index}+1u32; if {index}<{n} {{")
                emit(f"{at}={lib}.skip(borrow {src},{lib}.value_end(borrow {src},{at},{size}),{size})+1u32; }} }}")
                if ty.text in self.list_types:
                    moves=",".join("move "+slot for slot,_ in columns)
                    emit(f"using {pre}={self.list_types[ty.text]}(false,{moves});")
                    result=self.list_binding(ty,pre)
                else:result=("列表",ty.text,pre,tuple(columns))
            else:
                native=encoded(ty.text)
                decl="using "+dst if record["owned"] else f"let {dst}:{native}"
                emit(f"{decl}={native}("+",".join(args)+");")
                result="local:"+ty.text
        else:
            emit(f"using {dst}=string_utf8();")
            if many:
                append("[")
                emit(f"var {index}:u32=0u32; while {index}<len({info[3][0][0]}) {{")
                emit(f'if {index}>0u32 && !str_append({dst},",") {{{fail}}}')
            append("{")
            for i,(field,kind) in enumerate(fields.items()):
                append(("," if i else "")+'"'+record["keys"][field]+'":')
                value=src+"."+encoded(field)
                v=pre+"v"+str(i)
                if many:
                    slot=info[3][i][0]
                    if kind=="文本":
                        emit(f"using {v}=string_utf8(); if !textvec_copy_at({slot},{index},{v}) {{{fail}}}")
                        value=v
                    else:value=f"{slot}[{index}]"
                if kind=="布尔":
                    emit(f'if {value} {{if !str_append({dst},"true") {{{fail}}}}} else {{if !str_append({dst},"false") {{{fail}}}}}')
                    continue
                writer={"整数":"integer","长整数":"integer_i64","无符号长整数":"integer_u64","文本":"quote"}[kind]
                if kind=="文本":value="borrow "+value
                emit(f"using {v}out={lib}.{writer}({value});")
                emit(f"match move {v}out {{ok(piece) {{if !str_append({dst},borrow piece,len(piece)) {{{fail}}}}} err(e) {{{fail}}}}}")
            if many:
                for i,(key,slot) in enumerate(self.includes.get(info[2],[])):
                    append(","+'"'+key+'":')
                    child=pre+"include"+str(i)
                    emit(f"using {child}=string_utf8(); if !textvec_copy_at({slot},{index},{child}) || !str_append({dst},borrow {child},len({child})) {{{fail}}}")
            append("}")
            if many:
                emit(f"{index}={index}+1u32; }}")
                append("]")
            result="owner"
        self.frames[-1][name.text]=result
        if comment:self.out.emit(depth,[(comment.text,comment)])
        return True

    def collection(self,depth,line,t,comment):
        tokens=line.tokens
        kind=self.binding_kind(t.text)
        declaration=(t.text=="设" and len(tokens)>4 and tokens[2].text=="=" and
                     tokens[3].text in ("列表","字典","集合") and tokens[4].text=="<")
        fallback=(t.text=="设" and len(tokens)>6 and tokens[2].text=="=" and
                  tokens[4].text=="." and tokens[5].text=="读取" and
                  isinstance(self.binding_kind(tokens[3].text),tuple) and self.binding_kind(tokens[3].text)[0]=="字典")
        lookup=fallback or (t.text in ("设","输出") and any(x.text=="[" for x in tokens))
        loop=t.text=="遍历" and len(tokens)>2 and tokens[2].text=="于"
        call=t.text=="设" and len(tokens)>4 and tokens[2].text=="=" and tokens[3].text in self.list_functions
        returning=t.text=="返回" and self.list_return is not None
        if not (call or returning or declaration or lookup or loop or isinstance(kind,tuple)):return False
        if (declaration or call) and tokens[1].text in self.frames[-1]:raise ZhError(tokens[1],"重复的集合名称")
        if not self.in_main and (lookup or (declaration and tokens[3].text=="字典")):raise ZhError(t,"字典简写目前用于主函数")
        self.temp_id+=1
        prefix="__zh_coll_"+str(self.temp_id)
        fail=self.collection_failure()
        def emit(text,token=t,level=depth):
            self.out.emit(level,[(text,token)])
        def text_arg(temp):
            arg=line.peek()
            if arg.text.startswith('"'):
                source=line.literal().text
            else:
                arg=line.name()
                if not self.is_text(arg.text):raise ZhError(arg,"需要文本变量或文本字面量")
                native=encoded(arg.text)
                source=f"borrow {native},len({native})"
            emit(f"using {temp}=string_utf8(); if !str_append({temp},{source}) {{{fail}}}",arg)
        def key_arg():
            line.need("(" if fallback else "[")
            key=line.text_key()
            line.need("," if fallback else "]")
            return key
        if call:
            self.list_call(line,depth,prefix)
        elif returning:
            src=line.name();line.done()
            info=self.binding_kind(src.text)
            if not isinstance(info,tuple) or info[:2]!=("列表",self.list_return.text):
                raise ZhError(src,"返回的列表元素类型不匹配")
            if info[2] in self.includes:raise ZhError(src,"包含关联的只读列表不能作为普通列表返回")
            emit(f"return move {info[2]};",src)
        elif declaration:
            name=line.name();line.need("=");ctor=line.take();line.need("<")
            ty=line.take()
            if ctor.text=="集合" or (ctor.text=="字典" and line.i+1<len(tokens) and tokens[line.i+1].text=="无符号整数"):
                if ty.text not in ("文本","无符号整数"):raise ZhError(ty,"键需要文本或无符号整数")
                if ctor.text=="字典":line.need(",");line.need("无符号整数")
                line.need(">");line.need("(");line.need(")");line.done()
                native="map_utf8_u32" if ty.text=="文本" else "map_u32_u32"
                emit(f"using {prefix}={native}();")
                self.frames[-1][name.text]=("集合" if ctor.text=="集合" else "数值字典",ty.text,prefix,())
                self.has_text=True
                return True
            if ctor.text=="字典":
                if ty.text!="文本":raise ZhError(ty,"字典键需要文本")
                line.need(",");line.need("文本")
                emit(f"using {prefix}_keys=map_utf8_u32(); using {prefix}_free=vec_u32();")
                types=["文本"]
            elif ty.text in self.records:
                types=list(self.records[ty.text]["fields"].values())
            else:
                types=[ty.text]
            line.need(">");line.need("(");line.need(")");line.done()
            columns=[]
            for i,field in enumerate(types):
                native="string_utf8" if field=="文本" else TYPES.get(field)
                if "vec_"+str(native) not in VECTOR_NATIVE:
                    raise ZhError(ty,"列表元素和结构字段支持定宽整数或文本")
                slot=prefix+"_"+str(i)
                emit(f"using {slot}=vec::<{native}>();",ty)
                columns.append((slot,native))
            if name.text in self.frames[-1]:raise ZhError(name,"重复的集合名称")
            if ctor.text=="列表" and ty.text in self.list_types:
                args=",".join("move "+slot for slot,_ in columns)
                emit(f"using {prefix}={self.list_types[ty.text]}(false,{args});",ty)
                self.frames[-1][name.text]=self.list_binding(ty,prefix)
            else:self.frames[-1][name.text]=(ctor.text,ty.text,prefix,tuple(columns))
            self.has_text=True
        elif loop:
            item=line.name();line.need("于");source=line.name();line.done(True)
            info=self.binding_kind(source.text)
            if not isinstance(info,tuple) or info[0]!="列表":raise ZhError(source,"遍历需要已声明的列表")
            _,ty,base,columns=info
            index=prefix+"_index"
            emit(f"var {index}:u32=0u32;")
            emit(f"while {index}<len({columns[0][0]}) {{")
            args=[]
            for i,(slot,native) in enumerate(columns):
                dest=prefix+"_item"+str(i) if ty in self.records else encoded(item.text)
                if native=="string_utf8":
                    emit(f"using {dest}=string_utf8(); if !textvec_copy_at({slot},{index},{dest}) {{{fail}}}",item,depth+1)
                    args.append("move "+dest)
                else:
                    emit(f"let {dest}:{native}={slot}[{index}];",item,depth+1)
                    args.append(dest)
            binding="owner" if ty=="文本" else False
            if ty in self.records:
                typ=encoded(ty);dest=encoded(item.text)
                decl="using "+dest if self.records[ty]["owned"] else f"let {dest}:{typ}"
                emit(f"{decl}={typ}("+",".join(args)+");",item,depth+1)
                binding="local:"+ty
            emit(f"{index}={index}+1u32;",item,depth+1)
            self.loop_depth+=1
            self.iterating.append(base)
            try:self.body(depth+1,t,{item.text:binding})
            finally:
                self.iterating.pop()
                self.loop_depth-=1
            emit("}")
        elif not lookup and kind[0] in ("集合","数值字典"):
            slot=kind[2]
            line.need(".");op=line.take();line.need("(")
            if op.text=="清空":emit(f"map_clear({slot});")
            else:
                key=[(line.text_key(),op)] if kind[1]=="文本" else line.expr()
                if op.text=="删除":
                    self.out.emit(depth,[(f"match map_remove({slot},",op)]+key+[(f") {{ok(value) {{}} err(reason) {{if reason!=1u8 {{{fail}}}}}}}",op)])
                elif op.text==("添加" if kind[0]=="集合" else "写入"):
                    value=[("1u32",op)]
                    if kind[0]=="数值字典":line.need(",");value=line.expr()
                    self.out.emit(depth,[(f"if !map_put({slot},",op)]+key+[( ",",op)]+value+[(f") {{{fail}}}",op)])
                else:raise ZhError(op,"集合或字典操作不支持")
            line.need(")");line.done()
        elif not lookup and len(tokens)>2 and tokens[2].text in ("过滤","映射","排序"):
            line.need(".");op=line.take();line.need("(")
            if kind[0]!="列表" or kind[1] in self.records or kind[1]=="文本":
                raise ZhError(op,"需要整数列表")
            if kind[2] in self.iterating or kind[2] in self.includes:
                raise ZhError(op,"不能修改遍历中或只读的列表")
            slot,native=kind[3][0]
            ix=prefix+"_i";out=prefix+"_out"
            emit(f"var {ix}:u32=0u32;")
            if op.text=="排序":
                emit(f"using {out}=priority::<{native}>();")
                emit(f"while {ix}<len({slot}) {{if !heap_push({out},{slot}[{ix}]) {{{fail}}} {ix}={ix}+1u32;}}")
                emit(f"{ix}=0u32; while {ix}<len({slot}) {{")
                emit(f"match heap_take({out}) {{ok(v) {{{slot}[{ix}]=v;}} err(e) {{{fail}}}}} {ix}={ix}+1u32;}}")
            else:
                fn=line.name()
                if fn.text not in self.signatures:raise ZhError(fn,"需要本地函数")
                call=f"{encoded(fn.text)}({slot}[{ix}])"
                if op.text=="映射":
                    emit(f"while {ix}<len({slot}) {{{slot}[{ix}]={call}; {ix}={ix}+1u32;}}",fn)
                else:
                    emit(f"var {out}:u32=0u32; while {ix}<len({slot}) {{",fn)
                    emit(f"if {call} {{{slot}[{out}]={slot}[{ix}]; {out}={out}+1u32;}} {ix}={ix}+1u32;}}",fn)
                    emit(f"while len({slot})>{out} {{match vec_take({slot}) {{ok(v) {{}} err(e) {{{fail}}}}}}}")
            line.need(")");line.done()
        elif not lookup and len(tokens)>2 and tokens[2].text=="追加全部":
            line.need(".");line.need("追加全部");line.need("(")
            src=line.name();line.need(")");line.done()
            other=self.binding_kind(src.text)
            if kind[0]!="列表" or not isinstance(other,tuple) or kind[:2]!=other[:2]:
                raise ZhError(src,"追加全部需要相同元素类型的列表")
            if kind[2]==other[2] or kind[2] in self.iterating or kind[2] in self.includes or other[2] in self.includes:
                raise ZhError(src,"不能追加自身、修改遍历中的列表或合并关联查询结果")
            for i,((slot,native),(col,_)) in enumerate(zip(other[3],kind[3])):
                self.copy_column(emit,src,slot,col,native,prefix+"_index"+str(i),fail)
        elif not lookup and len(tokens)>2 and tokens[2].text=="删除":
            if kind[2] in self.includes:raise ZhError(t,"包含关联的列表为只读")
            if kind[2] in self.iterating:raise ZhError(t,"遍历期间不能修改当前列表")
            line.need(".");line.need("删除");line.need("(")
            if kind[0]=="字典":
                key=line.text_key();base=kind[2];values=kind[3][0][0]
                emit(f"match map_remove({base}_keys,{key}) {{")
                emit(f"ok(pos) {{using empty=string_utf8(); if !textvec_replace_move({values},pos,empty) || !vec_push({base}_free,pos) {{{fail}}}}}",t,depth+1)
                emit("err(reason) {if reason!=1u8 {return 76;}} }")
            else:
                index=prefix+"_pos"
                self.out.emit(depth,[(f"let {index}:i32=",t)]+line.expr()+[(";",t)])
                emit(f"if {index}>=0 && {index}<to_i32(to_f64(len({kind[3][0][0]}))) {{")
                for slot,_ in kind[3]:
                    emit(f"if !vec_remove_at({slot},to_u32(to_f64({index}))) {{{fail}}}",t,depth+1)
                emit("}")
            line.need(")");line.done()
        elif not lookup and len(tokens)>2 and tokens[2].text=="清空":
            if kind[2] in self.includes:raise ZhError(t,"包含关联的列表为只读")
            if kind[2] in self.iterating:raise ZhError(t,"遍历期间不能修改当前列表")
            line.need(".");line.need("清空");line.need("(");line.need(")");line.done()
            if kind[0]=="字典":emit(f"map_clear({kind[2]}_keys);vec_clear({kind[2]}_free);")
            for slot,_ in kind[3]:emit(f"vec_clear({slot});")
        elif lookup or kind[0]=="字典":
            if lookup:
                if t.text=="设":
                    target=line.name();line.need("=")
                table=line.name()
                kind=self.binding_kind(table.text)
                if not isinstance(kind,tuple) or kind[0]!="字典":raise ZhError(table,"下标读取需要文本字典")
            if fallback:line.need(".");line.need("读取")
            key=key_arg()
            keys=kind[2]+"_keys";values=kind[3][0][0]
            temp=prefix+"_value"
            if lookup:
                if t.text=="设":temp=encoded(target.text)
                missing="return 76;"
                if fallback:
                    default=line.literal()
                    line.need(")")
                    missing=f"if reason!=1u8 {{return 76;}} if !str_append({temp},{default.text}) {{{fail}}}"
                line.done()
                if t.text=="设":
                    self.frames[-1][target.text]="owner"
                emit(f"using {temp}=string_utf8();")
                emit(f"match map_get({keys},{key}) {{ok(pos) {{if !textvec_copy_at({values},pos,{temp}) {{{fail}}}}} err(reason) {{{missing}}}}}")
                if t.text=="输出":
                    emit(f"match io.write_chunk(1,borrow {temp},len({temp})) {{ok(n) {{}} err(e) {{return 74;}}}}")
                    emit('if io.println("")!=0 || io.flush(1)!=0 {return 74;}')
            else:
                line.need("=");text_arg(temp);line.done()
                emit(f"match map_get({keys},{key}) {{")
                emit(f"ok(pos) {{if !textvec_replace_move({values},pos,{temp}) {{{fail}}}}}",t,depth+1)
                emit("err(reason) {if reason!=1u8 {return 76;}",t,depth+1)
                emit(f"match vec_take({kind[2]}_free) {{",t,depth+2)
                emit(f"ok(at) {{if !map_put({keys},{key},at) || !textvec_replace_move({values},at,{temp}) {{{fail}}}}}",t,depth+3)
                emit(f"err(none) {{if !map_put({keys},{key},len({values})) || !textvec_push_move({values},{temp}) {{{fail}}}}}",t,depth+3)
                emit("} }",t,depth+1)
                emit("}")
        else:
            _,ty,base,columns=kind
            if base in self.includes:raise ZhError(t,"包含关联的列表为只读")
            if base in self.iterating:raise ZhError(t,"遍历期间不能修改当前列表")
            line.need(".");line.need("添加");line.need("(")
            item=line.peek()
            existing=ty in self.records and self.binding_kind(item.text)=="local:"+ty and line.tokens[-2]==item
            if existing:line.name()
            elif ty in self.records:line.need(ty);line.need("(")
            for i,(slot,native) in enumerate(columns):
                if existing:
                    field=list(self.records[ty]["fields"])[i]
                    value=encoded(item.text)+"."+encoded(field)
                    if native=="string_utf8":
                        temp=prefix+"_text"+str(i)
                        emit(f"using {temp}=string_utf8(); if !str_append({temp},borrow {value},len({value})) || !textvec_push_move({slot},{temp}) {{{fail}}}",item)
                    else:emit(f"if !vec_push({slot},{value}) {{{fail}}}",item)
                    continue
                if i:line.need(",")
                if native=="string_utf8":
                    temp=prefix+"_text"+str(i)
                    text_arg(temp)
                    emit(f"if !textvec_push_move({slot},{temp}) {{{fail}}}")
                else:
                    self.out.emit(depth,[(f"if !vec_push({slot},",t)]+line.expr()+[(") {"+fail+"}",t)])
            if ty in self.records and not existing:line.need(")")
            line.need(")");line.done()
        if comment:emit(comment.text,comment)
        return True

    def transaction_binding(self,depth,line,comment):
        tokens=line.tokens
        if len(tokens)<5 or tokens[0].text not in ("设","常量") or tokens[2].text!="=":
            return False
        attempt=tokens[3].text=="尝试"
        start=4 if attempt else 3
        # A local declaration takes precedence over the contextual shorthand.
        if (tokens[start].text!="事务" or len(tokens)<=start+1 or tokens[start+1].text!="("
                or "事务" in self.signatures or "事务" in self.records):
            return False
        op=tokens[start]
        if tokens[0].text!="设":raise ZhError(op,"事务结果请使用设")
        db=next((encoded(k) for k,v in self.aliases.items() if v=="std:mysql"),None)
        if not db:raise ZhError(op,"事务需要显式导入 std:mysql")
        target=line.name();line.need("=");line.accept("尝试");line.need("事务");line.need("(")
        connection=line.name()
        if not any(connection.text in frame for frame in self.frames):
            raise ZhError(connection,"事务需要已声明的整数连接")
        line.need(",");callback=line.name();line.need("(")
        spec=self.tx_callbacks.get(callback.text)
        if not spec:raise ZhError(callback,"事务需要本地普通结果函数，首个参数为整数连接")
        parameters,kind=spec
        if not parameters or parameters[0]!="i32" or any(t not in set(TYPES.values())|{"borrow [u8]"} for t in parameters[1:]):
            raise ZhError(callback,"事务函数的首个参数必须为整数连接，其余参数支持标量或借用文本")
        result="".join(k for k,_ in kind)
        match=re.fullmatch(r"outcome<([A-Za-z_][A-Za-z0-9_.]*),(u8|i32)>",result)
        if not match:raise ZhError(callback,"事务函数必须返回结果<T, 字节> 或结果<标量, 整数>")
        payload,error=match.groups()
        owner=result_owner(kind)
        if payload not in TYPES.values() and not owner:
            raise ZhError(callback,"事务成功值需为标量或已支持的拥有结果")
        args=[(encoded(connection.text),connection)]
        for i,ty in enumerate(parameters[1:]):
            if i:line.need(",")
            args.append((",",callback))
            if ty=="borrow [u8]" and self.is_text(line.peek().text):
                token=line.name();args.append(("borrow "+encoded(token.text),token))
            else:args.extend(line.expr())
        line.need(")");line.need(")");line.done()
        if target.text in self.frames[-1]:raise ZhError(target,"重复的变量名")
        wrapper=self.tx_wrappers.get(callback.text)
        if not wrapper:
            wrapper=("__zh_tx_"+str(len(self.tx_wrappers)+1),db,callback,parameters,result,payload,error,owner)
            self.tx_wrappers[callback.text]=wrapper
        name=wrapper[0]
        if attempt:
            decl="using" if owner else "var"
            annotation=[] if owner else [(":"+payload,target)]
            binding=("owner" if payload=="string_utf8" else payload) if owner else False
        else:
            decl="using" if owner else "var"
            annotation=[(":"+result,target)]
            binding="result:"+owner if owner else False
        if owner:self.has_text=True
        self.frames[-1][target.text]=binding
        self.out.emit(depth,[(decl,target),(encoded(target.text),target)]+annotation+[("=",op)]
                      +([("try",op)] if attempt else [])+[(name+"(",op)]+args+[( ");",op)]
                      +([(comment.text,comment)] if comment else []))
        return True

    def emit_transactions(self):
        # A separate native helper handles each callback's return; normal
        # callback try/return paths finish and release resources before commit
        # or rollback. The underlying MySQL driver rejects nested begin.
        for name,db,callback,parameters,result,payload,error,owner in self.tx_wrappers.values():
            args=",".join(f"p{i}:{ty}" for i,ty in enumerate(parameters))
            actual=",".join(("borrow " if ty.startswith("borrow ") else "")+f"p{i}" for i,ty in enumerate(parameters))
            codes=("250u8","251u8","252u8","253u8") if error=="u8" else (
                "-2000000001","-2000000002","-2000000003","-2000000004")
            err=lambda code:f"return err::<{payload},{error}>({code});"
            ok="return ok::<"+payload+","+error+">("+("move " if owner else "")+"value);"
            decl="using" if owner else "let"
            move="move " if owner else ""
            def emit(code,depth=0):self.out.emit(depth,[(code,callback)])
            emit(f"fn {name}({args})->{result} {{")
            emit(f"if {db}.begin(p0)!=0 {{{err(codes[0])}}}",1)
            emit(f"{decl} result:{result} = {encoded(callback.text)}({actual});",1)
            emit(f"match {move}result {{",1)
            emit("ok(value) {",2)
            emit(f"if {db}.commit(p0)==0 {{{ok}}}",3)
            emit(f"if {db}.rollback(p0)!=0 {{{err(codes[3])}}}",3)
            emit(err(codes[1]),3)
            emit("}",2)
            emit("err(reason) {",2)
            emit(f"if {db}.rollback(p0)!=0 {{{err(codes[2])}}}",3)
            emit(err("reason"),3)
            emit("}",2)
            emit("}",1)
            emit("}")

    def project_rows(self):
        # Includes are project-root relative and share the entry's imports.
        # Keep entry line numbers stable and give each included file a distinct range.
        result=[];extra=[];offset=self.line_count;self.hook=None
        self.out.includes={};self.out.origins=[]
        for depth,tokens,comment in self.rows:
            if not tokens or depth!=0 or tokens[0].text not in ("引入","注册响应"):
                result.append((depth,tokens,comment));continue
            head=tokens[0]
            if self.root is None or self.dependencies is None or self.module_mode:
                raise ZhError(head,"引入与注册响应仅支持中文应用工程")
            line=Line(tokens);line.take()
            if head.text=="注册响应":
                if self.hook:raise ZhError(head,"只能注册一个响应处理函数")
                self.hook=line.name();line.done();continue
            path=line.literal(False);line.done()
            name=json.loads(path.text)
            if not re.fullmatch(r"(?:[\w-]+/)*[\w-]+\.zh",name) or name.startswith("vendor/"):
                raise ZhError(path,"仅允许项目内相对 .zh 文件，不能引入 vendor")
            if name in self.out.includes:raise ZhError(path,"重复引入 "+name)
            if len(self.out.includes)>=16:raise ZhError(path,"最多引入16个文件")
            from moraine_packages import safe_read
            try:
                raw=safe_read(self.root,name,65536)
                text=raw.decode("utf-8")
            except (OSError,ValueError) as exc:raise ZhError(path,f"无法引入 {name}：{exc}") from None
            count=text.count("\n")+1
            if "\0" in text or offset+count>4096 or sum(map(len,self.out.includes.values()))+len(raw)>131072:
                raise ZhError(path,"引入文件含 NUL 或超出总行数、字节限制")
            self.out.includes[name]=raw
            self.out.origins.append((offset,offset+count,name,text))
            try:rows=scan(text)
            except ZhError as exc:raise ZhError(path,f"{name}:{exc.token.row}:{exc.token.col}: {exc.message}") from None
            def shift(t):return Tok(t.text,t.row+offset,t.col,t.end)
            for level,items,note in rows:
                if level==0 and (items[0].text!="函数" or len(items)<2 or items[1].text=="主"):
                    raise ZhError(path,f"{name}:{items[0].row}: 公共文件只允许定义普通函数，导入统一放在入口")
                extra.append((level,[shift(t) for t in items],shift(note) if note else None))
            offset+=count
        rows=[];pending=None
        for level,items,note in result+extra:
            if pending is None:
                if not any(t.text=="{" for t in items):
                    rows.append((level,items,note));continue
                pending=(level,[],note);balance=0
            if level is None:continue
            if pending[1] and level==0:raise ZhError(items[0],"上一条 JSON 对象未闭合")
            pending[1].extend(items)
            for t in items:
                balance+=(t.text=="{")-(t.text=="}")
                if balance<0:raise ZhError(t,"多余的 JSON 结束括号")
            if balance==0:rows.append(pending);pending=None
        if pending:raise ZhError(pending[1][0],"JSON 对象未闭合")
        self.rows=rows

    def response_failure(self,where):
        result="".join(v for v,_ in self.return_type)
        if result.startswith("outcome<") and result.endswith(",u8>"):
            return "return err::"+result[7:]+"(77u8);"
        if result=="i32":
            for arg,kind in self.frames[0].items():
                for alias,spec in self.aliases.items():
                    if spec=="pkg:web" and kind=="borrow-record:"+encoded(alias)+".Request":
                        return f"return {encoded(alias)}.error(borrow {encoded(arg)},503);"
            if self.in_main:return "return 75;"
        raise ZhError(where,"JSON 构建需要返回字节错误的结果函数、主函数或带借用 Request 的整数函数")

    def literal_argument(self,depth,literal,callee,index):
        params=self.parameters.get((None,callee),())
        if index>=len(params) or params[index]!="borrow [u8]":
            raise ZhError(literal,"字符串参数需要借用文本形参")
        self.temp_id+=1;dst=f"__zh_literal_{self.temp_id}"
        fail=self.response_failure(literal)
        self.has_text=True
        self.out.emit(depth,[(f"using {dst}=string_utf8(); if !str_append({dst},{literal.text}) {{{fail}}}",literal)])
        return [("borrow "+dst,literal)]

    def json_value(self,depth,line):
        anchor=line.peek();fail=self.response_failure(anchor)
        self.has_text=True;self.temp_id+=1
        dst=f"__zh_value_{self.temp_id}"
        writer=self.json_modules["std:jsonwrite"];reader=self.json_modules["std:json"]
        def emit(code,t=anchor):self.out.emit(depth,[(code,t)])
        emit(f"using {dst}=string_utf8();")
        def append(text,t):
            literal=json.dumps(text,ensure_ascii=False)
            emit(f"if !str_append({dst},{literal}) {{{fail}}}",t)
        def value(level):
            t=line.peek()
            if level>12:raise ZhError(t,"JSON 嵌套不得超过12层")
            if t.text in ("{","["):
                start=line.take();end="}" if start.text=="{" else "]"
                append(start.text,start);keys=set()
                if line.peek().text!=end:
                    while True:
                        if end=="}":
                            key=line.literal();name=json.loads(key.text)
                            if name in keys:raise ZhError(key,"重复的 JSON 字段 "+name)
                            keys.add(name);line.need(":");append(key.text+":",key)
                        value(level+1)
                        if not line.accept(","):break
                        append(",",t)
                line.need(end);append(end,t);return
            if t.text.startswith('"'):append(line.take().text,t);return
            if t.text in ("真","假","空"):
                append({"真":"true","假":"false","空":"null"}[line.take().text],t);return
            if t.text=="JSON" and line.i+1<len(line.tokens) and line.tokens[line.i+1].text==".":
                line.take();line.need(".");line.need("原值");line.need("(")
                name=line.name();line.need(")")
                if not self.is_text(name.text):raise ZhError(name,"JSON.原值 需要文本")
                ref=encoded(name.text)
                emit(f"if !{reader}.validate(borrow {ref},len({ref})) || !str_append({dst},borrow {ref},len({ref})) {{{fail}}}",name)
                return
            if t.text=="-" or digit(t.text[:1]):
                negative=bool(line.accept("-"));n=line.take()
                if not re.fullmatch(r"(0|[1-9][0-9]*)(?:\.[0-9]+(?:[eE][+-]?[0-9]+)?)?",n.text):
                    raise ZhError(n,"需要合法 JSON 数字")
                append(("-" if negative else "")+n.text,n);return
            name=line.name();ref=encoded(name.text)
            method="quote" if self.is_text(name.text) else "integer"
            arg="borrow "+ref if method=="quote" else ref
            self.temp_id+=1;tmp=f"__zh_piece_{self.temp_id}"
            emit(f"using {tmp}={writer}.{method}({arg});",name)
            emit(f"match move {tmp} {{ok(piece) {{if !str_append({dst},borrow piece,len(piece)) {{{fail}}}}} err(e) {{{fail}}}}}",name)
        value(0)
        emit(f"if len({dst})>8192u32 || !{reader}.validate(borrow {dst},len({dst})) {{{fail}}}")
        return dst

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
            line.records=self.records
            line.generic=self.generic
            line.native_trait=self.native_trait
            line.auto_borrow=self.auto_borrow
            line.byte_argument=lambda literal:self.byte_argument(depth,literal)
            line.object_arg=lambda:self.json_value(depth,line)
            line.literal_arg=lambda literal,callee,index:self.literal_argument(depth,literal,callee,index)
            # Frames grow in declaration order. Save their visible prefixes
            # before this statement without copying every visible identifier.
            self.out.scopes[t.row]=[(frame,len(frame)) for frame in self.frames]
            if t.text=="清空文本" and line.peek().text=="(":
                line.take();dest=line.name();line.need(")");line.done()
                if self.is_text(dest.text)!="owner":raise ZhError(dest,"清空文本需要拥有的文本变量")
                self.out.emit(depth,[("str_clear(",t),(encoded(dest.text),dest),(");",t)]+([(comment.text,comment)] if comment else []))
                continue
            if t.text in ("设","返回") and "JSON" not in self.aliases:
                start=3 if t.text=="设" else 1
                if [x.text for x in tokens[start:start+4]]==["JSON",".","构建","("]:
                    if t.text=="设":
                        name=line.name();line.need("=")
                        if name.text in self.frames[-1]:raise ZhError(name,"变量名重复")
                    line.need("JSON");line.need(".");line.need("构建");line.need("(")
                    dst=self.json_value(depth,line);line.need(")");line.done()
                    if t.text=="设":
                        self.frames[-1][name.text]="owner"
                        code=f"using {encoded(name.text)}=move {dst};"
                    else:
                        if "".join(v for v,_ in self.return_type)!="outcome<string_utf8,u8>":
                            raise ZhError(t,"返回 JSON.构建 需要返回 结果<文本, 字节>")
                        code=f"return ok::<string_utf8,u8>(move {dst});"
                    self.out.emit(depth,[(code,t)]);continue
            if self.transaction_binding(depth,line,comment):continue
            if self.model_binding(depth,line,comment):continue
            if self.json_binding(depth,line,comment):continue
            if self.collection(depth,line,t,comment):continue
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
                rhs=tokens[1:-1] if tokens[-1].text==":" else tokens[1:]
                auto_type=self.call_type(rhs)
                auto_owner=None
                if auto_type[:1]==["结果"]:
                    annotation=Line([Tok(v,t.row,t.col,t.end) for v in auto_type],self.aliases).typ()
                    auto_owner=result_owner(annotation)
                explicit=line.peek().text=="移动"
                kind=self.binding_kind(rhs[-1].text) if len(rhs)==1 or (explicit and len(rhs)==2) else False
                named=isinstance(kind,str) and kind.startswith("result:")
                if explicit and not named:raise ZhError(line.peek(),"匹配移动需要有明确拥有结果类型的名称")
                owned_match=bool(named or auto_owner)
                success_kind=kind.split(":",1)[1] if named else auto_owner or False
                if success_kind=="string_utf8":success_kind="owner"
                value=line.expr();line.done(True)
                if auto_owner:
                    self.has_text=True
                    self.temp_id+=1
                    temp="__zh_match_"+str(self.temp_id)
                    self.out.emit(depth,[("using",t),(temp,t),(":",t)]+annotation+[("=",t)]+value+[(";",t)])
                    value=[("move",t),(temp,t)]
                elif named and not explicit:value=[("move",t)]+value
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
                if line.peek().text=="=" and line.i+2<len(tokens) and tokens[line.i+1].text in self.records and tokens[line.i+2].text=="(":
                    self.construct(depth,line,t,name,comment)
                    continue
                if line.peek().text=="=":
                    self.infer_binding(line)
                colon=line.need(":")
                if line.peek().text in self.aliases and line.i+1<len(line.tokens) and line.tokens[line.i+1].text==".":
                    record=line.qualified_type()
                    if t.text!="设":raise ZhError(t,"拥有结构必须使用设")
                    eq=line.need("=");attempt=line.need("尝试")
                    value=line.expr();line.done()
                    self.frames[-1][name.text]=record[0];self.has_text=True
                    parts=[("using",t),(encoded(name.text),name),(":",colon),record,("=",eq),("try",attempt)]+value+[(";",t)]
                    self.out.emit(depth,parts+([(comment.text,comment)] if comment else []))
                    continue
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
                if line.peek().text in ("优先队列","独占盒"):
                    if t.text!="设":raise ZhError(t,"独占资源必须使用设")
                    marker=line.take();kind=line.option_type()[1]
                    native=CONTAINER_TYPES[marker.text]+"_"+kind[0]
                    eq=line.need("=")
                    attempt=line.accept("尝试")
                    if attempt:
                        init=[(":",colon),(native,marker),("=",eq),("try",attempt)]+line.expr()
                    elif line.accept("移动"):
                        src=line.name()
                        if self.binding_kind(src.text)!=native:raise ZhError(src,"资源类型不匹配")
                        init=[("=",eq),("move",src),(encoded(src.text),src)]
                    else:
                        ctor=line.need(marker.text)
                        if line.option_type()[1][0]!=kind[0]:raise ZhError(ctor,"资源类型不匹配")
                        line.need("(");line.need(")")
                        init=[("=",eq),(CONTAINER_TYPES[marker.text]+"::<"+kind[0]+">()",ctor)]
                    line.done()
                    self.frames[-1][name.text]=native;self.has_text=True
                    parts=[("using",t),(encoded(name.text),name)]
                    self.out.emit(depth,parts+init+[(";",t)]+([(comment.text,comment)] if comment else []))
                    continue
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
            elif t.text in ("延后","调用") and len(tokens)>2 and tokens[2].text=="(":
                name=line.peek()
                if [v.text for v in self.signatures.get(name.text,())]!=["无返回"]:
                    raise ZhError(name,t.text+"需要声明返回无返回的本地函数")
                value=line.expr();line.done()
                parts=([("defer",t)] if t.text=="延后" else [])+value+[(";",t)]
            elif t.text=="返回" and self.return_type[0][0]=="unit":
                line.done();parts=[("return",t),(";",t)]
            elif t.text in ("跳出","继续"):
                if not self.loop_depth:raise ZhError(t,t.text+"必须位于当循环中")
                line.done();parts=[("break" if t.text=="跳出" else "continue",t),(";",t)]
            elif t.text=="返回":
                if self.return_type[0][0]=="option" and line.peek().text in ("有值","无值") and len(tokens)>2 and tokens[2].text=="(":
                    ctor=line.take()
                    kind=[(v,ctor) for v,_ in self.return_type[1:]]
                    value=line.option_value(ctor,kind,0)
                    line.done()
                    self.out.emit(depth,[("return",t)]+value+[(";",t)]+([(comment.text,comment)] if comment else []))
                    continue
                if line.peek().text in ("成功","失败") and len(tokens)>2 and tokens[2].text=="(":
                    ctor=line.take()
                    if self.return_type[0][0]!="outcome":
                        raise ZhError(ctor,"返回成功或失败需要函数声明返回结果类型")
                    line.need("(");value=line.expr();line.need(")");line.done()
                    parts=[("return",t),("ok" if ctor.text=="成功" else "err",ctor),("::",ctor)]
                    parts.extend((v,ctor) for v,_ in self.return_type[1:])
                    parts+=[("(",ctor)]+value+[(")",ctor),(";",t)]
                    self.out.emit(depth,parts+([(comment.text,comment)] if comment else []))
                    continue
                forward=(result_owner(self.return_type) and line.peek().text in self.signatures
                         and len(tokens)>2 and tokens[2].text=="(")
                value=line.expr();line.done()
                if forward:
                    self.temp_id+=1
                    tmp=f"__zh_return_{self.temp_id}"
                    self.out.emit(depth,[(f"using {tmp}=",t)]+value+[(";",t)])
                    value=[("move "+tmp,t)]
                parts=[("return",t)]+value+[(";",t)]
            elif t.text=="输出":
                if not self.in_main:raise ZhError(t,"输出仅允许在返回整数的主函数中")
                self.output=True
                if line.peek().text.startswith('"'):
                    literal=line.literal(allow_nul=False);line.done()
                    self.out.emit(depth,[("if",t),("io.println",t),("(",t),(literal.text,literal),(")",t),("!=",t),("0",t),("{",t),("return",t),("74",t),(";",t),("}",t)])
                    parts=[("if",t),("io.flush(1)",t),("!=",t),("0",t),("{",t),("return",t),("74",t),(";",t),("}",t)]
                else:
                    record=local_record(self.records,self.binding_kind(line.peek().text))
                    text_field=record and len(tokens)==4 and tokens[2].text=="." and record["fields"].get(tokens[3].text)=="文本"
                    if text_field or (ident(line.peek().text) and self.is_text(line.peek().text)):
                        name=line.name();native=encoded(name.text)
                        if text_field:
                            line.need(".");native+="."+encoded(line.name().text)
                        line.done()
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
    def read_records(self):
        # Lift methods into private functions. Keep source tokens for diagnostics.
        rows=[]
        current=None
        method=False
        for depth,tokens,comment in self.rows:
            if depth is None:
                rows.append((depth,tokens,comment))
                continue
            if depth==0:
                current=None
                if tokens[0].text=="结构" and len(tokens)>1 and tokens[1].text!="(":
                    line=Line(tokens);head=line.take();name=line.name()
                    model=None
                    if line.accept("映射"):
                        alias=line.name();line.need(".");native=line.name()
                        if not re.fullmatch(r"[A-Z][A-Za-z0-9]{0,30}",native.text):raise ZhError(native,"需要 ORM 模型名称")
                        model=(alias,native)
                    line.done(True)
                    if name.text in self.records or name.text=="主":raise ZhError(name,"重复或无效的结构名称")
                    current=name.text
                    self.records[current]=dict(name=name,fields={},methods={},owned=False,keys={},rules={},model=model)
                    method=False
                    if comment:rows.append((None,[],comment))
                    continue
            if current is None:
                rows.append((depth,tokens,comment))
                continue
            record=self.records[current]
            if depth==1:
                line=Line(tokens)
                if line.accept("函数"):
                    member=line.name();line.need("(")
                    if member.text in record["fields"] or member.text in record["methods"]:
                        raise ZhError(member,"重复的结构成员")
                    key=current+"."+member.text
                    record["methods"][member.text]=key
                    self.receivers[member.row]=current
                    tokens=[tokens[0],Tok(key,member.row,member.col,member.end),*tokens[2:]]
                    method=True
                else:
                    if method:raise ZhError(tokens[0],"请在方法前声明字段")
                    field=line.name();line.need(":");ty=line.take()
                    key=line.literal() if line.accept("映射") else None
                    label=json.loads(key.text) if key else field.text
                    if key and (not ident(label) or len(label)>63):raise ZhError(key or field,"映射键需要有效的标识符，最多63个字符")
                    if label in record["keys"].values():raise ZhError(key or field,"重复的字段映射")
                    record["keys"][field.text]=label
                    if line.accept("校验"):
                        record["rules"][field.text] = request_rule(line, ty)
                    line.done()
                    if ty.text!="文本" and TYPES.get(ty.text) not in ("bool","i8","i16","i32","i64","u8","u16","u32","u64"):
                        raise ZhError(ty,"结构字段支持整数、布尔或文本")
                    if field.text in record["fields"]:raise ZhError(field,"重复的结构字段")
                    if len(record["fields"])>=16:raise ZhError(field,"结构最多支持16个字段")
                    record["fields"][field.text]=ty.text
                    if ty.text=="文本":record["owned"]=True
                    if comment:rows.append((None,[],comment))
                    continue
            if not method:raise ZhError(tokens[0],"结构字段需要一层缩进")
            rows.append((depth-1,tokens,comment))
        self.rows=rows
        for key,record in self.records.items():
            name=record["name"]
            if not record["fields"]:raise ZhError(name,"结构至少需要一个字段")
            fields=", ".join(encoded(k)+":"+TYPES.get(v,"string_utf8") for k,v in record["fields"].items())
            prefix="owned " if record["owned"] else ""
            self.out.emit(0,[(prefix+"struct "+encoded(key)+" { "+fields+" }",name)])

    def construct(self,depth,line,head,name,comment):
        eq=line.need("=");ctor=line.take();record=self.records[ctor.text]
        if head.text!="设":raise ZhError(head,"结构实例请使用设")
        native=encoded(ctor.text)
        parts=[("using" if record["owned"] else "let",head),(encoded(name.text),name)]
        if not record["owned"]:parts.extend([(":",eq),(native,ctor)])
        parts.extend([("=",eq),(native,ctor),("(",line.need("("))])
        for i,ty in enumerate(record["fields"].values()):
            if i:parts.append((",",line.need(",")))
            if ty!="文本":
                parts.extend(line.expr())
            elif line.peek().text.startswith('"'):
                literal=line.literal()
                if not self.in_main:raise ZhError(literal,"普通函数请用移动传入已创建的文本")
                self.temp_id+=1
                temp="__zh_field_"+str(self.temp_id)
                self.out.emit(depth,[("using "+temp+"=string_utf8();",literal)])
                self.out.emit(depth,[("if !str_append("+temp+","+literal.text+") {return 75;}",literal)])
                parts.extend([("move",literal),(temp,literal)])
            else:
                move=line.need("移动");value=line.name()
                if self.is_text(value.text)!="owner":raise ZhError(value,"文本字段需要移动拥有文本")
                parts.extend([("move",move),(encoded(value.text),value)])
        parts.extend([(")",line.need(")")),(";",head)]);line.done()
        if record["owned"]:self.has_text=True
        self.frames[-1][name.text]="local:"+ctor.text
        self.out.emit(depth,parts+([(comment.text,comment)] if comment else []))

    def read_trait(self,line,comment,public):
        head=line.need("特征");name=line.name();line.done(True)
        if name.text in self.traits or name.text in self.aliases or name.text in self.records:
            raise ZhError(name,"特征与已有声明重名")
        methods=set();types=set()
        if public and name.text.isascii():raise ZhError(name,"中文公开特征名至少包含一个汉字")
        self.out.emit(0,([("pub",public)] if public else [])+[("trait",head),(encoded(name.text),name),("{",head)]+([(comment.text,comment)] if comment else []))
        while self.i<len(self.rows):
            self.comments(1)
            if self.i==len(self.rows) or self.rows[self.i][0]==0:break
            level,row,note=self.rows[self.i];self.i+=1
            item=Line(row);op=item.take()
            if level!=1:raise ZhError(op,"特征成员需要一级缩进")
            if op.text=="方法":
                if types:raise ZhError(op,"请在实现之前声明全部方法")
                method=item.name()
                if method.text in methods:raise ZhError(method,"重复特征方法")
                methods.add(method.text)
                ret=item.need("返回")
                kind=("Self",item.take()) if item.peek().text=="自身" else item.scalar()
                parts=[("fn",op),(encoded(method.text),method),("(value:Self)->",ret),kind,(";",op)]
            elif op.text=="实现":
                if not methods:raise ZhError(op,"请先声明特征方法")
                kind=item.scalar()
                if kind[0]=="bool" or kind[0] in types:raise ZhError(kind[1],"特征实现需要不重复的数值类型")
                types.add(kind[0]);seen=set()
                parts=[("impl",op),kind,("{",op)]
                while True:
                    method=item.name();eq=item.need("=");target=item.name()
                    if method.text not in methods:raise ZhError(method,"未声明的特征方法")
                    if method.text in seen:raise ZhError(method,"重复绑定特征方法")
                    seen.add(method.text)
                    parts.extend([(encoded(method.text),method),("=",eq),(encoded(target.text),target),(";",target)])
                    if not item.accept(","):break
                if methods-seen:raise ZhError(op,"缺少特征方法："+ "、".join(sorted(methods-seen)))
                parts.append(("}",op))
            else:raise ZhError(op,"特征中只能声明方法和实现")
            item.done()
            self.out.emit(1,parts+([(note.text,note)] if note else []))
        if not types:raise ZhError(name,"特征至少需要一个数值类型实现")
        self.out.emit(0,[("}",head)])
        self.traits.add(name.text)

    def read_headers(self):
        # Imports are complete at the first function. Parse each header once,
        # so both return inference and borrowing work across forward calls.
        headers={}
        self.bind_models()
        self.json_modules={spec:encoded(alias) for alias,spec in self.aliases.items()}
        where=next((t for _,row,_ in self.rows for t in row if t.text in ("{","构建")),None)
        if where:
            for spec in ("std:json","std:jsonwrite"):
                if spec not in self.json_modules:
                    alias="__zh_"+spec[4:]
                    self.out.emit(0,[(f'import {alias} "{spec}";',where)])
                    self.json_modules[spec]=alias
        for _,row,_ in self.rows:
            if len(row)<6 or row[0].text!="设" or [v.text for v in row[2:5]]!=["=","JSON","."] or "JSON" in self.aliases:continue
            spec={"序列化":"std:jsonwrite","反序列化":"std:json","严格反序列化":"std:json"}.get(row[5].text)
            if spec and spec not in self.json_modules:
                alias="__zh_"+spec[4:]
                self.out.emit(0,[(f'import {alias} "{spec}";',row[5])])
                self.json_modules[spec]=alias
        for depth,tokens,_ in self.rows:
            if depth or not tokens or tokens[0].text not in ("公开","函数"):continue
            if tokens[0].text=="公开" and len(tokens)>1 and tokens[1].text=="特征":continue
            line=Line(tokens,self.aliases)
            line.accept("公开");line.need("函数")
            name=line.take() if tokens[0].row in self.receivers else line.name()
            generic=[]
            if line.accept("<"):
                if name.text=="主" or name.row in self.receivers or tokens[0].text=="公开":
                    raise ZhError(name,"特征约束只支持本地普通函数")
                param=line.name();colon=line.need(":");trait=line.name()
                domain=[(encoded(trait.text),trait)]
                dot=line.accept(".")
                if dot:
                    if not self.aliases.get(trait.text,"").startswith("pkg:"):
                        raise ZhError(trait,"跨模块特征需要导入项目声明的软件包")
                    member=line.name()
                    line.native_trait=member.text.isascii()
                    domain.extend([(".",dot),(member.text if line.native_trait else encoded(member.text),member)])
                elif trait.text=="整数类型" and trait.text not in self.traits:domain=[("integer",trait)]
                elif trait.text not in self.traits:raise ZhError(trait,"需要已声明的特征")
                end=line.need(">")
                if param.text in self.aliases:raise ZhError(param,"类型参数与导入别名重名")
                line.generic=param.text
                generic=[("<",name),("T",param),(":",colon)]+domain+[(">",end)]
            params=[];bindings={};line.need("(")
            arg_types=[]
            tx_types=[]
            list_args=[]
            has_complex_arg=False
            if name.row in self.receivers:
                key=self.receivers[name.row]
                prefix="borrow " if self.records[key]["owned"] else ""
                bindings["自己"]="local:"+key
                arg_types.append(prefix+encoded(key))
                params=[(encoded("自己")+":"+prefix+encoded(key),name)]
                if line.peek().text!=")":params.append((",",name))

            if line.peek().text!=")":
                while True:
                    arg=line.name();colon=line.need(":")
                    if line.peek().text=="列表":
                        if arg.text in bindings:raise ZhError(arg,"重复参数名称")
                        ty=self.list_signature(line)
                        list_args.append(ty)
                        bindings[arg.text]=self.list_binding(ty,encoded(arg.text))
                        params.extend([(encoded(arg.text),arg),(":",colon),(self.list_types[ty.text],ty)])
                        comma=line.accept(",")
                        if not comma:break
                        params.append((",",comma))
                        continue
                    list_args.append(None)
                    typ=line.typ(allow_borrow=True)
                    if arg.text in bindings:raise ZhError(arg,"重复参数名称")
                    if len(typ)>1:has_complex_arg=True
                    arg_types.append("borrow "+typ[1][0] if typ[0][0]=="borrow" else "")
                    tx_types.append(("borrow " if typ[0][0]=="borrow" else "")+"".join(v for v,_ in (typ[1:] if typ[0][0]=="borrow" else typ)))
                    owner=result_owner(typ)
                    if owner:self.has_text=True
                    bindings[arg.text]="result:"+owner if owner else ("borrow" if typ[1][0]=="[u8]" else "borrow-record:"+typ[1][0]) if typ[0][0]=="borrow" else False
                    if typ[0][0] in ("borrow","borrow mut") and typ[1][0].startswith(("box<","priority<")):
                        bindings[arg.text]=typ[1][0][:-1].replace("<","_")
                    params.extend([(encoded(arg.text),arg),(":",colon)]+typ)
                    comma=line.accept(",")
                    if not comma:break
                    params.append((",",comma))
            line.need(")");ret=line.need("返回")
            start=line.i
            if line.peek().text=="列表":
                if has_complex_arg or name.row in self.receivers or tokens[0].text=="公开" or name.text=="主":
                    raise ZhError(name,"列表函数仅支持本地普通函数、列表与标量参数")
                ret_ty=self.list_signature(line)
                kind=[(self.list_types[ret_ty.text],ret_ty)]
                self.list_functions[name.text]=(list_args,ret_ty)
                self.has_text=True
            elif any(list_args):raise ZhError(name,"列表参数目前需要返回列表")
            elif line.peek().text=="无返回":kind=[("unit",line.take())]
            else:kind=line.typ()
            self.signatures[name.text]=line.tokens[start:line.i]
            if line.generic:self.type_params[name.text]=line.generic
            if not any(list_args) and name.row not in self.receivers and name.text!="主":
                self.tx_callbacks[name.text]=(tx_types,kind)
            line.done(True)
            self.parameters[None,encoded(name.text)]=arg_types
            headers[name.row]=(params,bindings,ret,kind,generic,line.generic,line.native_trait)
        return headers

    def compile(self):
        self.traits=set();self.generic=None
        self.project_rows()
        self.read_records()
        self.rows = expand_endpoints(self.rows, self.records)
        parallel=next((tok for _,row,_ in self.rows for i,tok in enumerate(row[:-1])
                       if (tok.text in PARALLEL or tok.text in CHANNELS) and row[i+1].text=="(" and (not i or row[i-1].text!=".")),None)
        if parallel:
            if self.module_mode or self.dependencies is None:
                raise ZhError(parallel,"并行任务需要显式中文应用项目与 task.parallel")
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
                if alias.text in self.records or alias.text in self.aliases or spec in self.imported_packages:raise ZhError(alias,"不允许重复软件包或本地别名")
                self.aliases[alias.text]=spec;self.imported_packages.add(spec)
                self.out.emit(0,[("import",head),(encoded(alias.text),alias),(literal.text,literal),(";",head)]+([(comment.text,comment)] if comment else []))
                self.comments(0);continue
            public=line.accept("公开")
            if public and not self.module_mode:raise ZhError(public,"公开函数或特征仅支持 模块 源码")
            if line.peek().text=="特征":
                if depth or self.functions:raise ZhError(line.peek(),"特征必须顶格，位于函数之前")
                self.read_trait(line,comment,public)
                continue
            head=line.need("函数")
            if depth!=0:raise ZhError(head,"函数声明必须顶格")
            name=line.take() if head.row in self.receivers else line.name()
            if name.text in self.records:raise ZhError(name,"函数与结构重名")
            if self.module_mode and name.text=="主":raise ZhError(name,"模块不能声明主函数")
            if public:
                if name.text.isascii():raise ZhError(name,"中文公开函数名至少包含一个汉字，保留原生ASCII包接口")
                self.public_count+=1
            if name.text in self.functions or name.text in self.aliases:raise ZhError(name,"重复函数或软件包别名 "+name.text)
            if not self.functions:headers=self.read_headers()
            self.functions.add(name.text)
            main=name.text=="主";self.in_main=main
            params,bindings,ret,kind,generic,self.generic,self.native_trait=headers[name.row]
            if result_owner(kind):self.has_text=True
            if main and (params or "".join(x[0] for x in kind)!="i32"):raise ZhError(name,"主函数必须无参数且返回整数")
            if main:
                self.main=True
                if self.hosted:params=[("__zh_argc",name),(":",name),("i32",name)]
                fn=[("export",head),("fn",head),("moraine_main" if self.hosted else "main",name)]
            else:fn=([("pub",public)] if public else [])+[("fn",head),(encoded(name.text),name)]
            self.out.emit(0,fn+generic+[("(",name)]+params+[(")",name),("->",ret)]+kind+[("{",head)]+([(comment.text,comment)] if comment else []))
            self.list_return=self.list_functions.get(name.text,(None,None))[1]
            self.return_type=kind
            self.body(1,head,bindings);self.out.emit(0,[("}",head)]);self.comments(0)
        if self.module_mode:
            if not self.public_count:raise ZhError(Tok("",1,1,1),"模块至少需要一个公开函数")
        elif not self.main:raise ZhError(Tok("",1,1,1),"需要函数 主() 返回 整数")
        if self.hook:
            target=encoded(self.hook.text)
            if (self.parameters.get((None,target))!=["","borrow [u8]"] or
                self.tx_callbacks.get(self.hook.text,([],))[0]!=["i32","borrow [u8]"] or
                "".join(v for v,_ in self.tx_callbacks[self.hook.text][1])!="outcome<string_utf8,u8>"):
                raise ZhError(self.hook,"响应处理函数需要 (状态: 整数, 数据: 借用 文本) 返回 结果<文本, 字节>")
            self.out.emit(0,[(f"fn moraine_http_response(status:i32,data:borrow [u8])->outcome<string_utf8,u8> {{using result={target}(status,borrow data);return move result;}}",self.hook)])
        self.out.functions=self.functions
        self.emit_transactions()
        self.out.capabilities=(["stdout","stderr"] if self.has_output else [])+(["heap"] if self.has_text or self.has_arg_text else [])+(["args"] if self.has_args else [])
        if parallel:self.out.capabilities.append("task.parallel")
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
def near_name(a,b):
    """One insertion, deletion, substitution or adjacent transposition."""
    if a==b or min(len(a),len(b))<2 or abs(len(a)-len(b))>1:return False
    if len(a)>len(b):a,b=b,a
    i=next((i for i in range(len(a)) if a[i]!=b[i]),len(a))
    if len(a)<len(b):return a[i:]==b[i+1:]
    return a[i+1:]==b[i+1:] or (a[i:i+2]==b[i:i+2][::-1] and a[i+2:]==b[i+2:])

def mapped_error(source,mapped,message,out):
    row,col,end=mapped
    for offset,last,name,text in getattr(out,"origins",()):
        if offset<row<=last:
            return ZhError(Tok("",row,col,end),message)
    word=source.split("\n")[row-1][col-1:end-1]
    token=Tok(word,row,col,end)
    if not ident(word) or word in WORDS:return ZhError(token,message)
    if message=="unknown binding "+encoded(word):
        code,kind="E1002","变量"
        candidates={name for frame,n in out.scopes.get(row,()) for name in islice(frame,n)}
    elif message=="unknown function "+encoded(word):
        code,kind="E1003","函数"
        candidates=out.functions
    else:return ZhError(token,message)
    matches=[name for name in candidates if near_name(word,name) and name!="主"]
    replacement=matches[0] if len(matches)==1 else None
    detail=f"找不到{kind}「{word}」"
    if replacement:detail+=f"，你是否想使用「{replacement}」？"
    return ZhError(token,detail,code,replacement)

def display_width(text):
    return sum(0 if unicodedata.combining(ch) else
               2 if unicodedata.east_asian_width(ch) in ("W","F") else 1 for ch in text)

def diagnostic(path,source,err,out=None):
    for offset,last,name,text in getattr(out,"origins",()):
        if offset<err.token.row<=last:
            t=err.token
            err=ZhError(Tok(t.text,t.row-offset,t.col,t.end),err.message)
            path=name;source=text;break
    row,col,end=err.token.row,err.token.col,err.token.end
    rows=source.split("\n")
    line=rows[row-1] if 0<row<=len(rows) else ""
    marker=" "*display_width(line[:col-1])+"^"*max(1,display_width(line[col-1:end-1]))
    message=f"{err.code} {err.message}" if err.code else decode_message(err.message)
    print(f"{path}:{row}:{col}: error: {message}\n{line}\n{marker}",file=sys.stderr)
def map_generated(spans,row,col):
    choices=[s for s in spans if s["generated"][0]==row]
    if not choices:return None
    return min(choices,key=lambda s: 0 if s["generated"][1]<=col<s["generated"][2] else abs(s["generated"][1]-col))["source"]

class DebugMap:
    def __init__(self,path,source,out):
        self.path=path
        self.lines=source.split("\n")
        self.rows={}
        for item in out.spans:
            self.rows.setdefault(item["generated"][0],[]).append(item)

    def locate(self,line,column):
        mapped=map_generated(self.rows.get(line,()),line,column)
        if not mapped:return 0,0
        row,col,_=mapped
        return row,min(65535,len(self.lines[row-1][:col-1].encode("utf-8"))+1)

    def display(self,name):
        if name in ("main","moraine_main"):return "主"
        if re.fullmatch(r"zh_[a-f0-9]+",name):
            try:
                value=bytes.fromhex(name[3:]).decode("utf-8")
                if ident(value):return value
            except (ValueError,UnicodeError):pass
        return name


def debug_map(root,graph):
    from moraine_packages import safe_read
    root,config=load_project(root,allow_ffi=True)
    validate_locked_dependencies(graph)
    path=graph.project.entry.with_suffix(".zh")
    source=safe_read(root,path.relative_to(root),65536).decode("utf-8")
    if "\x00" in source or source.count("\n")>=2048:raise ValueError("中文调试入口超出源码限制")
    try:out=Frontend(source,config.get("dependencies",{}),root).compile()
    except ZhError as e:raise ValueError(f"{path}:{e.token.row}:{e.token.col}: {e.message}") from None
    if out.source().encode("utf-8")!=graph.read_source(graph.project.entry):
        raise ValueError("中文调试入口与锁定源码不一致，请重新生成并锁定入口")
    return DebugMap(path,source,out)


def translate_diagnostic(result,path,source,generated,out):
    # The shared compiler emits its precise generated line/column. Map back
    # to the original token. Backend/linker diagnostics remain backend errors.
    pattern=re.compile(re.escape(str(generated.resolve()))+r":(\d+):(\d+): error: (.*)")
    for line in result.stderr.splitlines():
        match=pattern.match(line)
        if match:
            row,col=map(int,match.group(1,2))
            mapped=map_generated(out.spans,row,col)
            if mapped:
                diagnostic(path,source,mapped_error(source,mapped,match[3],out),out);return
    sys.stderr.write(result.stderr.replace(str(generated.resolve()),str(path)))

class StopRun(Exception):pass

def run_bounded(binary,cwd,service=False,arguments=(),workers=False,desktop_seconds=None):
    # A normal user stop must unwind the child even if the launcher gets SIGTERM.
    def stop(_signum,_frame):raise StopRun()
    old=signal.signal(signal.SIGTERM,stop)
    try:return _run_bounded(binary,cwd,service,arguments,workers,desktop_seconds)
    except StopRun:return 143
    finally:signal.signal(signal.SIGTERM,old)

def _run_bounded(binary,cwd,service=False,arguments=(),workers=False,desktop_seconds=None):
    # Only this pure/explicit-output program runs. Drain both pipes so an infinite
    # printer cannot block forever or retain unbounded bytes in memory.
    seconds=30 if service else (desktop_seconds or 5)
    deadline=time.monotonic()+seconds
    with subprocess.Popen([str(binary),*arguments],cwd=cwd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=workers) as proc:
        def kill_owned():
            if workers:
                try:os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError:pass
            elif proc.poll() is None:proc.kill()
            proc.wait()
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
                        kill_owned()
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
            if proc.poll() is None:
                if workers:
                    proc.terminate()
                    try:proc.wait(timeout=7)
                    except subprocess.TimeoutExpired:kill_owned()
                else:kill_owned()

SYSTEM_FLAGS = {"directory":"fs.directory", "file-write":"file.write",
                "env-read":"env.read", "spawn":"process.spawn"}

def load_project(root,allow_ffi=False):
    from moraine_packages import read_json,valid_config,VERSION
    if root.is_symlink():raise ValueError("项目根目录不能是符号链接")
    root=root.resolve(strict=True)
    config=read_json(root/"moraine.json")
    deps=valid_config(config)
    if any(not VERSION.fullmatch(dep["version"]) for dep in deps.values()):
        raise ValueError("中文实验项目要求依赖使用精确版本，不接受版本范围")
    native=set()
    if {"ffi","unsafe"}<=set(config.get("capabilities",[])):
        if not allow_ffi:raise ValueError("原生库项目请使用 zh lower、zh check 和 project build --locked --c-bundle")
        native={"ffi","unsafe"}
    if "capabilities" not in config or not set(config["capabilities"])<=native | set(SYSTEM_FLAGS.values()) | {"stdout","stderr","heap","net.loopback","args","task.parallel","task.worker","db.local","net.loopback.client","db.mysql.local","db.mysql.tls","ui.desktop","file.read","file.private.read","clock.read"}:
        raise ValueError("中文实验项目必须显式声明 capabilities，只允许 stdout/stderr/heap/net.loopback/args/task.parallel/task.worker/db.local/net.loopback.client/db.mysql.local/db.mysql.tls/ui.desktop/file.read/file.private.read/clock.read/fs.directory/file.write/env.read/process.spawn")
    if "file.read" in config["capabilities"] and not {"file.private.read","fs.directory"}.intersection(config["capabilities"]):
        raise ValueError("只允许为 file.private.read 或 fs.directory 声明 file.read")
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
            result=subprocess.run([sys.executable,"-E","-s","-S","-B","-X","pycache_prefix=/dev/null",str(compiler),"project","lock","--project",str(stage)],capture_output=True,text=True,timeout=30)
            if result.returncode:
                translate_diagnostic(result,source_path,source,staged_entry,out);return 1
            resolve_project(stage/"moraine.json",config,locked=True)
            new_lock=safe_read(stage,"moraine.lock",MAX_LOCK)
        # Reject any concurrent source, manifest, lock or dependency edit. File
        # writes below use pinned directory descriptors and same-filesystem rename.
        resolve_project(root/"moraine.json",config,locked=True)
        if (any(safe_read(root,name,65536)!=raw for name,raw in out.includes.items())
            or safe_read(root,relative,65536)!=data or safe_read(root,entry,MAX_SOURCE)!=old_source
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
                if (any(safe_read(root,name,65536)!=raw for name,raw in out.includes.items())
            or safe_read(root,relative,65536)!=data or safe_read(root,entry,MAX_SOURCE)!=old_source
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
    if config:frontend.dependencies=config.get("dependencies",{});frontend.root=root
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
                raise mapped_error(source,mapped,err.message,out) from None
        # Never publish dependency diagnostics under a generated or private path.
        where=origin.relative_to(root).as_posix() if origin and root in origin.parents else "编译器/标准库"
        raise ValueError(where+": "+decode_message(err.message)) from None

FRONTEND_API = 1

def library_source(raw):
    """Lower a standalone package entry without touching the author's files."""
    source=raw.decode("utf-8")
    if len(raw)>65536 or len(source.split("\n"))>2048 or "\x00" in source:
        raise ValueError("中文模块最多 64 KiB、2048 行，不能包含 NUL")
    try:
        frontend=Frontend(source)
        if not frontend.module_mode:raise ValueError("发布中文库需要以 模块 声明开头")
        return frontend.compile().source().encode("utf-8")
    except ZhError as err:
        raise ValueError(f"{err.token.row}:{err.token.col}: {err.message}") from None


WRITE_HINTS={"创建":"创建(对象)","更新":"更新(编号, 对象)","删除":"删除(编号)"}
MODEL_HINTS={
    "查询":"查询() 或 查询(编号)", "分页查询":"分页查询(连接, 偏移)",
    "创建":"创建(连接, 对象)", "更新":"更新(连接, 对象)", "删除":"删除(连接, 编号)"}
AGGREGATES=("求和","平均值","最小值","最大值","统计")
CHAIN_HINTS={
    "条件":"条件(字段 比较符 值)", "条件组":"条件组()", "或者":"或者(字段 比较符 值)",
    "结束组":"结束组()", "排序":"排序(字段, 升序或降序)", "包含":"包含(子模型)",
    "分页":"分页(页码, 条数)", "限制":"限制(条数)", "偏移":"偏移(起点)",
    "获取":"获取()", "获取全部":"获取全部()", "计数":"计数()",
    **{name:name+"(整数字段)" for name in AGGREGATES}}

def chain_hints(steps,relation):
    if any(step in ("获取","获取全部","计数",*AGGREGATES) for step in steps):return {}
    room=7-int(relation)-steps.count("条件")-steps.count("或者")
    if steps.count("条件组")>steps.count("结束组"):
        if steps[-1]=="条件组":return {"条件":CHAIN_HINTS["条件"]}
        allowed=["或者"] if room>0 else []
        if steps[-1]=="或者":allowed.append("结束组")
        return {name:CHAIN_HINTS[name] for name in allowed}
    omit={"或者","结束组"}
    if room<2:omit.add("条件组")
    if room<1:omit.add("条件")
    if steps.count("包含")>=3:omit.add("包含")
    for name in ("排序","分页","偏移","限制"):
        if name in steps:omit.add(name)
    if "分页" in steps:omit.update(("限制","偏移"))
    if "限制" in steps or "偏移" in steps:omit.add("分页")
    if omit.intersection(("排序","分页","偏移","限制")) or "包含" in steps:
        omit.update(("计数",*AGGREGATES))
    return {name:detail for name,detail in CHAIN_HINTS.items() if name not in omit}

def draft_type(words,records):
    if words[:1]==["尝试"]:words=words[1:]
    if not words:return ""
    if words[1:4]==[".","关联查询","("] and len(words)>4 and words[4] in records and ("获取" in words or "获取全部" in words):
        return "列表<"+words[4]+">"
    if words[0] in records:
        if words[1:2]==["("]:return words[0]
        if words[1:3]==[".","查询"] and words.count(".")==1 and words[-1]==")" and words[4:5]!=[")"]:
            return words[0]
        if words[1:3]==[".","分页查询"] or "获取" in words or "获取全部" in words:
            return "列表<"+words[0]+">"
    if len(words)>4 and words[2] in ("解析为","严格解析为","反序列化","严格反序列化") and words[3]=="<":
        if words[4] in records:return words[4]
        words=words[4:]
    if words[:2]==["列表","<"] and len(words)>2:return "列表<"+words[2]+">"
    if words[0].startswith('"'):return "文本"
    if words[0] in ("真","假"):return "布尔"
    if len(words)==1 and words[0].isdigit():return "整数"
    return ""

SYSTEM_HINTS={
    "写入盒":"写入盒(独占盒, 数值) 返回 布尔",
    "读取盒":"读取盒(独占盒) 返回 结果<元素, 字节>",
    "取出盒":"取出盒(独占盒) 返回 结果<元素, 字节>",
    "限时等待":"限时等待(通道, 毫秒) 返回 结果<无符号整数, 字节>",
    "调度任务":"调度任务(纯函数, 输入, 通道) 返回 结果<无符号整数, 字节>",
    "启动任务":"启动任务(纯函数, 输入, 通道) 返回 结果<无符号整数, 字节>",
    "取消单个任务":"取消单个任务(任务号) 返回 整数",
    "取消任务":"取消任务(通道) 返回 整数",
    "任务已取消":"任务已取消() 返回 布尔",
    "优先入队":"优先入队(整数向量, 数值) 返回 布尔",
    "取最小":"取最小(整数向量) 返回 结果<元素, 字节>",
    "提交任务":"提交任务(纯函数, 输入, 通道) 返回 整数",
    "等待消息":"等待消息(通道) 返回 结果<无符号整数, 字节>",
    "创建通道":"创建通道(容量: 无符号整数) 返回 无符号整数",
    "发送消息":"发送消息(通道, 数值) 返回 整数",
    "接收消息":"接收消息(通道) 返回 结果<无符号整数, 字节>",
    "关闭通道":"关闭通道(通道) 返回 整数",
    "释放通道":"释放通道(通道) 返回 整数",
    "并行映射":"并行映射(函数, 借用 输入, 借用 可变 输出, 线程数) 返回 结果<无符号整数, 字节>",
    "并行直到":"并行直到(函数, 借用 输入, 借用 可变 输出, 线程数, 取消值) 返回 结果<无符号整数, 字节>",
    "并行流水线":"并行流水线(生产函数, 消费函数, 借用 输入, 借用 可变 输出, 容量) 返回 结果<无符号整数, 字节>",
    "延后":"延后 清理函数(参数) · 离开当前块时逆序执行",
    "调用":"调用 函数名(参数) · 立即执行无返回函数",
}
VECTOR_HINTS={
    "读取":"读取::<元素>(借用 向量, 下标: 无符号整数) 返回 可选<元素>",
    "查找":"查找::<元素>(借用 向量, 目标: 元素) 返回 可选<无符号整数>",
    "交换":"交换::<元素>(借用 可变 向量, 左下标, 右下标) 返回 布尔",
    "反转":"反转::<元素>(借用 可变 向量) 返回 无符号整数",
}

def draft_symbols(rows,depth,cut):
    # Keep declarations independent of the validity of a partially typed body.
    records={};models=set();functions={};imports={};owner=None
    declarations={};traits={};trait=None
    for level,words,raw,start,tokens in rows:
        def declare(index,owner=None):
            declarations[(owner,words[index])]=start+tokens[index].col-1
        if level==0:
            owner=None;trait=None
            if words[0]=="特征" and len(words)>=2:
                trait=words[1];traits[trait]={};declare(1)
            if words[0]=="导入" and len(words)==3 and words[2].startswith('"'):
                imports[words[1]]=json.loads(words[2]);declare(1)
            if words[0]=="结构" and len(words)>=2:
                owner=words[1];records[owner]={};declare(1)
                if len(words)>=6 and words[2]=="映射" and words[4]==".":models.add(owner)
            head=words[1:] if words[0]=="公开" else words
            if len(head)>=3 and head[0]=="函数" and head[2] in ("(","<") and head[1]!="主":
                functions[head[1]]=raw.strip();declare(2 if words[0]=="公开" else 1)
        elif trait and level==1 and len(words)>=4 and words[0]=="方法" and words[2]=="返回":
            traits[trait][words[1]]=(2,f"{words[1]}(值: 自身) 返回 {words[3]}")
            declare(1,trait)
        elif owner and level==1 and len(words)>=3:
            if words[1]==":":records[owner][words[0]]=(5,words[2]);declare(0,owner)
            elif words[0]=="函数":records[owner][words[1]]=(2,raw.strip());declare(1,owner)
    scopes={};owner=None
    for level,words,raw,start,tokens in rows[:cut]:
        if level==0:owner=words[1] if len(words)>1 and words[0]=="结构" else None
        for key in list(scopes):
            if key>level:del scopes[key]
        head=words[1:] if words[0]=="公开" else words
        if head[:1]==["函数"]:
            frame=scopes[level+1]={}
            if owner:frame["自己"]=(owner,None)
            first=3
            if len(head)>=8 and head[2]=="<" and head[4]==":" and head[6:8]==[">","("]:
                frame[head[3]]=("特征 "+head[5],start+tokens[3].col-1)
                first=8
            elif len(head)>=10 and head[2]=="<" and head[4]==":" and head[6]=="." and head[8:10]==[">","("]:
                frame[head[3]]=("特征 "+head[5]+"."+head[7],start+tokens[3].col-1)
                first=10
            for i in range(first,len(head)-1):
                if head[i]==")":break
                if head[i]==":" and ident(head[i-1]):
                    end=i+1
                    while end<len(head) and head[end] not in (",",")"):end+=1
                    token=tokens[i if words[0]=="公开" else i-1]
                    frame[head[i-1]]=("".join(head[i+1:end]).removeprefix("借用"),start+token.col-1)
        elif words[0]=="接口" and len(words)>=3:
            frame=scopes[1]={"请求":("网页.Request",None),"连接":("整数",None)}
            if words[2].endswith('/:id"'):frame["编号"]=("整数",None)
        elif words[0] in ("设","常量") and len(words)>3 and "=" in words:
            eq=words.index("=")
            ty="".join(words[3:eq]) if words[2]==":" else draft_type(words[eq+1:],records)
            scopes.setdefault(level,{})[words[1]]=(ty,start+tokens[1].col-1)
        elif words[0] in ("成功","失败","遍历") and len(words)>1:
            ty=""
            if words[0]=="遍历" and len(words)>=4:
                source=next((frame[words[3]][0] for frame in reversed(list(scopes.values())) if words[3] in frame),"")
                if source.startswith("列表<"):ty=source[3:-1]
            scopes[level+1]={words[1]:(ty,start+tokens[1].col-1)}
    visible={}
    for d,frame in scopes.items():
        if d<=depth:
            for name,(ty,location) in frame.items():
                visible[name]=ty
                declarations[(None,name)]=location
    return imports,functions,records,models,visible,declarations,traits

def draft_context(text,caret):
    """Read the unsaved buffer only. A lexical error on another line is local."""
    if len(text.encode("utf-8"))>65536 or text.count("\n")>=2048:return None
    lines=text.split("\n")
    row=text.count("\n",0,caret)
    column=caret-text.rfind("\n",0,caret)-1
    current=lines[row][:column]
    depth=(len(current)-len(current.lstrip(" ")))//4
    rows=[];words=[];cut=0
    start=0
    for i,raw in enumerate(lines):
        if i:start+=len(lines[i-1])+1
        if i==row:cut=len(rows)
        try:parsed=scan(current if i==row else raw)
        except ZhError:
            if i==row:return None
            if i<row and raw and not raw.startswith(" "):rows.append((0,["?"],raw,start,[]))
            continue
        if i==row:
            if parsed:
                _,tokens,note=parsed[0]
                if note:return None
                words=[t.text for t in tokens]
        elif parsed and parsed[0][0] is not None:
            level,tokens,_=parsed[0]
            parts=[t.text for t in tokens]
            if i<row and parts[0]=="." and rows and rows[-1][1][0]=="设" and level>rows[-1][0]:
                rows[-1][1].extend(parts)
            else:
                rows.append((level,parts,raw,start,tokens))
    if words[:1]==["."] and cut and depth>rows[cut-1][0]:
        words=rows[cut-1][1]+words
    return current,depth,words,draft_symbols(rows,depth,cut)

def public_api(spec,resolve):
    if not resolve or not spec.startswith("pkg:"):return {}
    def display(match):
        try:
            name=bytes.fromhex(match[0][3:]).decode("utf-8")
            if ident(name) and not name.isascii() and match[0]==encoded(name):return name
        except (ValueError,UnicodeError):pass
        return match[0]
    def decode(text):return re.sub(r"\bzh_[0-9a-f]+\b",display,text)
    return {decode(name):(decode(detail),location) for name,(detail,location) in resolve(spec).items()}


def complete(text,caret,span=None,resolve=None):
    context=draft_context(text,caret)
    if not context:return []
    current,depth,words,(imports,functions,records,models,visible,_,traits)=context
    prefix=""
    if words and ident(words[-1]) and current.endswith(words[-1]):prefix=words.pop()
    end=caret
    while end<len(text) and (letter(text[end]) or digit(text[end])):end+=1
    edit=span(text,caret-len(prefix),end) if span else None
    def items(options):
        result=[]
        for label,(kind,detail) in options.items():
            if not label.startswith(prefix):continue
            item={"label":label,"kind":kind,"detail":detail}
            if edit:item["textEdit"]={"range":edit,"newText":label}
            result.append(item)
        return result
    if words[-1:]==["."] and len(words)>1 and ident(words[-2]):
        name=words[-2]
        if name in imports:
            module=imports[name]
            if module.startswith("pkg:"):
                constraint=words[-3:-2]==[":"] and "<" in words
                return items({k:(8 if constraint else 3,v[0]) for k,v in public_api(module,resolve).items()
                              if "." not in k and v[0].startswith("特征 ")==constraint})
            if module=="std:vector":return items({k:(3,v) for k,v in VECTOR_HINTS.items()})
            return items({k:(3,module+"."+v) for k,v in MEMBERS.get(module,{}).items()})
        if name in models:
            if words[0]=="返回":
                return items({k:(2,v) for k,v in WRITE_HINTS.items()})
            return items({k:(2,v) for k,v in MODEL_HINTS.items()})
        ty=visible.get(name)
        if ty and ty.startswith("特征 "):
            alias,sep,trait=ty[3:].partition(".")
            if sep:
                api=public_api(imports.get(alias,""),resolve)
                return items({k.split(".",1)[1]:(2,v[0]) for k,v in api.items() if k.startswith(trait+".")})
            return items(traits.get(alias,{}))
        members=dict(records.get(ty,{}))
        if ty in models:members["关联查询"]=(2,"关联查询(子模型)")
        return items(members)
    if words[:1]==["设"] and "=" in words:
        rhs=words[words.index("=")+1:]
        if rhs[:1]==["尝试"]:rhs=rhs[1:]
        if len(rhs)>=4 and rhs[1]=="." and rhs[2] in ("查询","关联查询") and rhs[3]=="(":
            relation=rhs[2]=="关联查询"
            model=rhs[4] if relation and len(rhs)>4 else rhs[0]
            if model in models:
                steps=[];balance=0
                for i in range(3,len(rhs)):
                    if rhs[i]=="(":balance+=1
                    if rhs[i]==")":balance-=1
                    if balance==0 and rhs[i]=="." and i+1<len(rhs):steps.append(rhs[i+1])
                if balance==0 and rhs[-1]==".":
                    return items({k:(2,v) for k,v in chain_hints(steps,relation).items()})
                if len(rhs)>=3 and rhs[-3] in ("条件","或者") and rhs[-2]=="(":
                    member=records[model].get(rhs[-1])
                    if member and member[0]==5:
                        return items({op:(24,member[1]+" 字段比较") for op in ("==","<","<=",">",">=")})
                if steps and rhs[-1]=="(" and steps[-1] in ("条件","或者","排序",*AGGREGATES):
                    return items({k:v for k,v in records[model].items() if v[0]==5 and
                                  (steps[-1] not in AGGREGATES or v[1] in ("整数","长整数"))})
                if rhs[-4:-2]==["排序","("] and rhs[-1]==",":
                    return items({k:(14,"排序方向") for k in ("升序","降序")})
    if not depth or (not words and not prefix) or words[-1:] in (["设"],["常量"],["."]):return []
    if words and words[-1].startswith('"'):return []
    options={k:(3,v) for k,v in SYSTEM_HINTS.items() if prefix}
    options.update({k:(3,v) for k,v in functions.items()})
    options.update({k:(22,"ORM 模型" if k in models else "结构") for k in records})
    options.update({k:(9,v) for k,v in imports.items()})
    options.update({k:(6,v or "局部变量") for k,v in visible.items()})
    return items(options)


def draft_lookup(words,name,symbols,resolve=None):
    imports,functions,records,models,visible,locations,traits=symbols
    if words[-1:]==["."]:
        if len(words)<2:return None,None
        receiver=words[-2]
        owner=visible.get(receiver)
        if owner and owner.startswith("特征 "):
            trait=owner[3:]
            if "." in trait:
                alias,member=trait.split(".",1)
                return public_api(imports.get(alias,""),resolve).get(member+"."+name,(None,None))
            return traits.get(trait,{}).get(name,(None,None))[1],locations.get((trait,name))
        member=records.get(owner,{}).get(name)
        if member:
            kind,detail=member
            return (detail if kind==2 else f"{owner}.{name}: {detail}"),locations.get((owner,name))
        if receiver in models:
            if words[0]=="返回" and name in ("创建","更新","删除"):
                return WRITE_HINTS[name],None
            return MODEL_HINTS.get(name),None
        if owner in models and name=="关联查询":return "关联查询(子模型)",None
        module=imports.get(receiver)
        if module and module.startswith("pkg:"):return public_api(module,resolve).get(name,(None,None))
        if module=="std:vector":return VECTOR_HINTS.get(name),None
        if module and name in MEMBERS.get(module,{}):return module+"."+MEMBERS[module][name],None
        if receiver==")" and ("查询" in words or "关联查询" in words):
            return CHAIN_HINTS.get(name),None
        return None,None
    if words[-1:]==["("] and len(words)>=3 and words[-3]=="." and words[-2] in ("排序","条件","或者",*AGGREGATES):
        for i,part in enumerate(words[:-2]):
            if part=="查询" and i>=2 and words[i-1]==".":owner=words[i-2]
            elif part=="关联查询" and words[i+1]=="(":owner=words[i+2]
            else:continue
            if owner in models and name in records[owner]:
                return f"{owner}.{name}: {records[owner][name][1]}",locations.get((owner,name))
    target=locations.get((None,name))
    if name in visible:return name+": "+(visible[name] or "局部变量"),target
    if name in functions:return functions[name],target
    if name in traits:return "特征 "+name,target
    if name in SYSTEM_HINTS:return SYSTEM_HINTS[name],None
    if name in records:return ("ORM 模型 " if name in models else "结构 ")+name,target
    if name in imports:return "导入 "+name+" "+imports[name],target
    return None,None

def package_uses(text,specs,native):
    """Find qualified uses of an installed entry, including encoded Chinese exports."""
    if len(text.encode("utf-8"))>65536 or text.count("\n")>=2048:return []
    try:rows=scan(text)
    except ZhError:return []
    starts=[0]+[m.end() for m in re.finditer("\n",text)]
    aliases=set();uses=[]
    for depth,tokens,_ in rows:
        if depth==0 and len(tokens)==3 and tokens[0].text=="导入" and tokens[2].text.startswith('"'):
            if json.loads(tokens[2].text) in specs:aliases.add(tokens[1].text)
        for i in range(2,len(tokens)):
            if tokens[i-1].text!="." or tokens[i-2].text not in aliases:continue
            t=tokens[i]
            if not ident(t.text) or (t.text if t.text.isascii() else encoded(t.text))!=native:continue
            start=starts[t.row-1]
            uses.append((start+t.col-1,start+t.end-1))
    return uses


def occurrences(text,caret,resolve,new_name=None):
    """Index lexical declarations and references by offset, never by textual replacement."""
    if len(text.encode("utf-8"))>65536 or text.count("\n")>=2048:return None
    try:rows=scan(text)
    except ZhError:return None
    starts=[0]+[m.end() for m in re.finditer("\n",text)]
    def offset(t):return starts[t.row-1]+t.col-1
    names=set();globals_={};imports={};readonly=set()
    for level,tokens,_ in rows:
        names.update(t.text for t in tokens if ident(t.text))
        if level!=0 or len(tokens)<2:continue
        public=tokens[0].text=="公开"
        head=tokens[1:] if public else tokens
        if len(head)<2 or head[0].text not in ("函数","导入"):continue
        name=head[1]
        if public or name.text=="主":readonly.add(offset(name))
        globals_[name.text]=offset(name)
        if head[0].text=="导入" and len(head)==3 and head[2].text.startswith('"'):
            imports[name.text]=json.loads(head[2].text)
    scopes={};groups={};selected=None
    for level,tokens,_ in rows:
        if not tokens:continue
        for d in list(scopes):
            if d>level:del scopes[d]
        words=[t.text for t in tokens]
        decls={}
        fn=1 if words[0]=="公开" else 0
        if words[fn:fn+1]==["函数"]:
            for i in range(fn+3,len(words)-1):
                if words[i]==")":break
                if words[i+1]==":" and ident(words[i]):decls[i]=level+1
        elif level and len(tokens)>1:
            if words[0] in ("设","常量"):decls[1]=level
            elif words[0] in ("遍历","成功","失败"):decls[1]=level+1
        for i,t in enumerate(tokens):
            if not ident(t.text):continue
            pos=offset(t)
            if i in decls:key=pos
            elif i and words[i-1]==".":
                spec=imports.get(words[i-2]) if i>1 else None
                if not spec or not spec.startswith("pkg:"):continue
                key=(spec,t.text)
            elif t.text in imports and words[i+1:i+2]==["."]:
                key=globals_[t.text]
            elif not level or words[fn:fn+1]==["函数"]:
                if globals_.get(t.text)!=pos:continue
                key=pos
            else:
                key=next((frame[t.text] for frame in reversed(list(scopes.values()))
                          if t.text in frame),globals_.get(t.text))
                if key is None:continue
            groups.setdefault(key,[]).append((pos,pos+len(t.text)))
            if pos<=caret<=pos+len(t.text):selected=key,t.text,pos
        for i,d in decls.items():
            scopes.setdefault(d,{})[words[i]]=offset(tokens[i])
    if not selected:return None
    key,name,start=selected
    external=None
    if isinstance(key,tuple):
        hit=public_api(key[0],resolve).get(name)
        if not hit:return None
        external=hit[1]
    if key==globals_.get(name) and imports.get(name,"").startswith("pkg:") and not resolve(imports[name]):
        return None
    writable=not external and key not in readonly
    if new_name is not None:
        if not writable:raise ValueError("不能修改入口或软件包公开接口")
        if len(new_name)>256 or not ident(new_name) or new_name in WORDS or new_name in {"主","自己","结构","接口","事务","遍历"}:
            raise ValueError("请使用有效的非关键字名称")
        if new_name!=name and new_name in names:raise ValueError("该名称已在文档中使用")
    return name,start,key,groups[key],external,writable


def signature(detail,active,transaction=False):
    if not detail:return None
    label=detail.split("#",1)[0].split("//",1)[0].strip()
    label=label.translate(PUNCT)
    if "(" not in label or ")" not in label:return None
    if label==MODEL_HINTS["查询"]:
        choices=["查询()","查询(编号)","查询(连接, 编号)"]
        return {"signatures":[signature(choice,active)["signatures"][0] for choice in choices],
                "activeSignature":2 if active else 1,"activeParameter":min(active,1)}
    args=label[label.index("(")+1:label.index(")")]
    params=[];depth=0;start=0
    for i,ch in enumerate(args+","):
        if ch=="<":depth+=1
        elif ch==">":depth-=1
        elif ch=="," and not depth:
            if args[start:i].strip():params.append({"label":args[start:i].strip()})
            start=i+1
    if transaction and params:
        # The transaction wrapper supplies the connection argument.
        params=params[1:]
        label=label[:label.index("(")+1]+", ".join(p["label"] for p in params)+label[label.index(")"):]
    return {"signatures":[{"label":label,"parameters":params}],"activeSignature":0,
            "activeParameter":min(active,max(0,len(params)-1))}

def inspect_draft(method,text,caret,uri,span,resolve=None):
    """Resolve same-document source names, never generated or private paths."""
    if method.endswith("/signatureHelp"):
        context=draft_context(text,caret)
        if not context:return None
        _,_,words,symbols=context
        depth=active=0
        for i in range(len(words)-1,-1,-1):
            token=words[i]
            if token==")":depth+=1
            elif token=="(":
                if depth:depth-=1
                elif i>=6 and words[i-5:i-2]==[":",":","<"] and words[i-1]==">":
                    detail,_=draft_lookup(words[:i-6],words[i-6],symbols,resolve)
                    return signature(detail,active)
                elif i and ident(words[i-1]):
                    detail,_=draft_lookup(words[:i-1],words[i-1],symbols,resolve)
                    transaction=i>=5 and words[i-5:i-3]==["事务","("] and words[i-2]=="," and "事务" not in symbols[1]
                    return signature(detail,active,transaction)
                else:return None
            elif token=="," and not depth:active+=1
        return None
    start=end=caret
    while start and (letter(text[start-1]) or digit(text[start-1])):start-=1
    while end<len(text) and (letter(text[end]) or digit(text[end])):end+=1
    name=text[start:end]
    if not ident(name):return None
    context=draft_context(text,start)
    if not context:return None
    _,_,words,symbols=context
    detail,target=draft_lookup(words,name,symbols,resolve)
    if method.endswith("/definition"):
        if target is None or isinstance(target,dict):return target
        return {"uri":uri,"range":span(text,target,target+len(name))}
    if not detail:return None
    return {"contents":{"kind":"plaintext","value":detail},"range":span(text,start,end)}


def diagnostics(text,path,project,target,span):
    from moraine import Error
    try:
        diagnose_overlay(text,path,project,target)
    except ZhError as err:
        rows=text.split('\n');row=max(0,min(err.token.row-1,len(rows)-1))
        start=sum(len(line)+1 for line in rows[:row]);length=len(rows[row].removesuffix('\r'))
        a=start+max(0,min(err.token.col-1,length));b=start+max(0,min(err.token.end-1,length))
        item={'range':span(text,a,max(a,b)),'severity':1,'source':'moraine-zh',
              'message':err.message if err.code else decode_message(err.message)}
        if err.code:item['code']=err.code
        if err.replacement:item['data']={'replacement':err.replacement}
        return [item]
    except (Error,OSError,UnicodeError,RecursionError,ValueError) as err:
        return [{'range':span(text,0,0),'severity':1,'source':'moraine-zh','message':'中文项目无法检查：'+str(err)}]
    return []

def main(argv=None):
    if argv and argv[0]=="词典":
        if len(argv)>2 or (len(argv)==2 and argv[1] not in MEMBERS):
            print("用法：moraine zh 词典 ["+" | ".join(MEMBERS)+"]",file=sys.stderr)
            return 2
        for module in (argv[1:] or MEMBERS):
            for chinese,native in MEMBERS[module].items():
                print(module,chinese,native)
        return 0
    parser=argparse.ArgumentParser(allow_abbrev=False,epilog="查看中文函数名：moraine zh 词典",prog="moraine zh",description="实验性确定性中文前端；无AI调用。")
    parser.add_argument("command",choices=("check","transpile","map","run","lower","diagnose","prepare"));parser.add_argument("source",type=Path)
    parser.add_argument("--project",type=Path);parser.add_argument("--locked",action="store_true")
    parser.add_argument("--checked-sources",action="store_true",help="diagnose 成功后列出实际检查的项目中文源码（JSON）")
    parser.add_argument("--serve",action="store_true",help="明确许可一次有时间上限的本机回环服务运行")
    parser.add_argument("--mysql-tls",action="store_true",help="允许锁定项目通过校验证书的 MySQL TLS 连接指定主机")
    parser.add_argument("--connect",action="store_true",help="明确许可一次有时间上限的本机HTTP(S)客户端运行")
    parser.add_argument("--desktop-seconds",type=int,help="桌面运行上限 1～300 秒，默认 5 秒")
    parser.add_argument("--desktop",action="store_true",help="明确许可一次有限时间桌面窗口运行")
    parser.add_argument("--private-read",action="store_true",help="明确许可本次项目读取调用者选定的私有文件")
    parser.add_argument("--arg",action="append",default=[],help="显式传入一个参数；最多16个，每个最多256 UTF-8字节")
    for flag,cap in SYSTEM_FLAGS.items():
        parser.add_argument("--"+flag,action="store_true",help="允许锁定项目本次使用 "+cap)
    args=parser.parse_args(argv)
    source=""
    try:
        root=None;config=None
        granted={cap for flag,cap in SYSTEM_FLAGS.items() if getattr(args,flag.replace("-","_"))}
        if granted and (args.command!="run" or not args.project or not args.locked):
            raise ValueError("系统权限仅适用于显式锁定的中文项目 run")
        if args.checked_sources and args.command!="diagnose":
            raise ValueError("--checked-sources 仅用于 zh diagnose")
        if args.arg and (args.command!="run" or (args.serve and not args.directory)):
            raise ValueError("--arg 用于中文 run，服务模式需显式授权 --directory")
        if len(args.arg)>16 or any(len(value.encode("utf-8"))>256 or "\x00" in value for value in args.arg):
            raise ValueError("参数最多16个、每个256 UTF-8字节，不能含NUL")
        if args.private_read and (args.command!="run" or not args.project or not args.locked):
            raise ValueError("--private-read 仅适用于显式锁定中文项目 run")
        if args.desktop_seconds is not None and (not args.desktop or not 1<=args.desktop_seconds<=300):
            raise ValueError("--desktop-seconds 需要 --desktop 且范围为 1～300 秒")
        if args.desktop and (args.command!="run" or not args.project or not args.locked or args.serve):
            raise ValueError("--desktop 仅适用于显式锁定中文项目 run，不与 --serve 混用")
        if args.mysql_tls and (args.command!="run" or not args.project or not args.locked):
            raise ValueError("--mysql-tls 仅适用于显式锁定的中文项目 run")
        if args.connect and (args.command!="run" or not args.project or not args.locked):
            raise ValueError("--connect 仅适用于显式锁定的中文项目 run")
        if args.serve and args.connect:raise ValueError("--serve 与 --connect 不可同时使用")
        if args.serve and (args.command!="run" or not args.project or not args.locked):
            raise ValueError("--serve 仅适用于显式锁定的中文项目 run")
        if args.project:
            if args.command=="lower" and args.locked:raise ValueError("lower 仅生成可审阅源码，不读取锁")
            if args.command!="lower" and not args.locked:raise ValueError("中文项目检查与运行必须显式 --locked")
            root,config=load_project(args.project,allow_ffi=args.command in ("lower","check","diagnose"))
            if args.command=="run":
                for flag,cap in SYSTEM_FLAGS.items():
                    if (cap in config["capabilities"]) != (cap in granted):
                        raise ValueError("项目能力 "+cap+" 与运行授权 --"+flag+" 必须一致")
            private="file.private.read" in config["capabilities"]
            if args.command=="run" and private!=args.private_read:
                raise ValueError("私有文件读取需要明确 file.private.read 与 --private-read")
            desktop="ui.desktop" in config["capabilities"]
            if args.command=="run" and desktop!=args.desktop:
                raise ValueError("桌面窗口需要明确 ui.desktop 与 --desktop")
            if args.command=="run" and ("db.mysql.tls" in config["capabilities"])!=args.mysql_tls:
                raise ValueError("MySQL 加密连接需要 db.mysql.tls 与 --mysql-tls")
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
        frontend=Frontend(source,config.get("dependencies",{}) if config else None,root)
        out=frontend.compile()
        if out.module_mode and (args.project or args.command=="run"):
            raise ValueError("中文模块只支持独立 check/transpile/map；包由普通 project lock/package pack 管理，不能直接运行模块")
        if args.arg and "args" not in (config["capabilities"] if config is not None else out.capabilities):
            raise ValueError("--arg 需要中文参数表达式或锁定项目显式 args 权限")
        mor=out.source();compiler=Path(__file__).resolve().parents[2] / "moraine.py"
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
                        translate_diagnostic(result,args.source,source,path,out);return 1
                    if args.checked_sources:
                        print(json.dumps({"sources":[relative.as_posix(),*out.includes]},ensure_ascii=False))
                    return 0
                check=subprocess.run([sys.executable,"-E","-s","-S","-B","-X","pycache_prefix=/dev/null",str(compiler),"project","check","--locked","--project",str(temporary)],capture_output=True,text=True,timeout=30)
                if check.returncode:
                    translate_diagnostic(check,args.source,source,path,out);return 1
                if args.command=="transpile":sys.stdout.write(mor);return 0
                if args.command=="map":
                    print(json.dumps({"version":1,"coordinate":"1-based Unicode code points; end exclusive","spans":out.spans},ensure_ascii=False));return 0
                if args.command=="check":return 0
                build=subprocess.run([sys.executable,"-E","-s","-S","-B","-X","pycache_prefix=/dev/null",str(compiler),"project","build","--locked","--project",str(temporary)],capture_output=True,text=True,timeout=60)
                if build.returncode:
                    translate_diagnostic(build,args.source,source,path,out);return 1
                binary=temporary/".moraine"/config["name"]
                if not binary.is_file() or binary.is_symlink():raise ValueError("项目生成的原生程序缺失")
                return run_bounded(binary,temporary,service=args.serve,arguments=args.arg,desktop_seconds=args.desktop_seconds,workers="task.worker" in config["capabilities"] or args.spawn)
            path=temporary/"generated.mor";path.write_text(mor,encoding="utf-8")
            check=subprocess.run([sys.executable,"-E","-s","-S","-B","-X","pycache_prefix=/dev/null",str(compiler),"check",str(path)],capture_output=True,text=True,timeout=30)
            if check.returncode:
                translate_diagnostic(check,args.source,source,path,out);return 1
            # A fixed strict project contract is checked by the same capability
            # auditor. The frontend cannot synthesize arbitrary modules or permissions.
            config={"version":1,"name":"zh-experiment","package_version":"0.1.0","entry":"generated.mor",
                    "capabilities":out.capabilities}
            (path.parent/"moraine.json").write_text(json.dumps(config),encoding="utf-8")
            audit=subprocess.run([sys.executable,"-E","-s","-S","-B","-X","pycache_prefix=/dev/null",str(compiler),"project","check","--project",str(path.parent)],capture_output=True,text=True,timeout=30)
            if audit.returncode:
                translate_diagnostic(audit,args.source,source,path,out);return 1
            if args.command=="transpile":sys.stdout.write(mor);return 0
            if args.command=="map":
                print(json.dumps({"version":1,"coordinate":"1-based Unicode code points; end exclusive","spans":out.spans},ensure_ascii=False));return 0
            if args.command=="check":return 0
            binary=path.with_name("program")
            build=subprocess.run([sys.executable,"-E","-s","-S","-B","-X","pycache_prefix=/dev/null",str(compiler),"build",str(path),"-o",str(binary)],capture_output=True,text=True,timeout=60)
            if build.returncode:
                translate_diagnostic(build,args.source,source,path,out);return 1
            return run_bounded(binary,path.parent,arguments=args.arg)
    except ZhError as err:
        diagnostic(args.source,source,err,getattr(locals().get("frontend"),"out",None));return 1
    except KeyboardInterrupt:
        return 130
    except subprocess.TimeoutExpired:
        print(f"{args.source}: error: 编译或运行超时",file=sys.stderr);return 124
    except (OSError,ValueError,UnicodeError,RecursionError) as err:
        print(f"{args.source}: error: {err}",file=sys.stderr);return 1
