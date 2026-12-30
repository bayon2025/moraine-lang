"""Generate a standalone ordinary MySQL model package from a bounded JSON schema."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from moraine_packages import VERSION, read_json, require, version_tuple

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "examples/orm"
ID = {"name":"id", "type":"i32", "zh":"编号"}
SQL = {"i32":"INT", "i64":"BIGINT", "text":"VARCHAR(1024)"}
TEXT = "outcome<string_utf8,u8>"


def check_name(value, pattern):
    require(isinstance(value, str) and re.fullmatch(pattern, value), "invalid model identifier: " + repr(value))


def condition(key):
    return (key,"=") if isinstance(key,str) else tuple(key)


def filter_field(model, models, column):
    fields=[ID,*model["fields"]]
    if "." not in column:
        return next((f for f in fields if f["name"]==column),None),None
    key,parent_field=column.split(".",1)
    ref=next((f.get("references") for f in fields if f["name"]==key),None)
    require(ref in models,"expected a foreign key before the dot")
    parent=models[ref]
    field=next((f for f in [ID,*parent["fields"]] if f["name"]==parent_field),None)
    return field,parent


def validate(schema):
    require(isinstance(schema, dict) and set(schema)=={"version","models"}, "expected version and models")
    require(isinstance(schema["version"],str) and VERSION.fullmatch(schema["version"]), "invalid package version")
    models=schema["models"]
    require(isinstance(models,list) and 1<=len(models)<=8, "expected 1..8 models")
    seen, tables, labels = {}, set(), set()
    for m in models:
        require(isinstance(m,dict) and set(m)-{"decrement","find_json","queries","summary","relations","objects","indexes","belongs_to","compare_set"}=={"name","zh","table","fields"}, "invalid model")
        check_name(m["name"],r"[A-Z][a-zA-Z0-9]{0,30}")
        check_name(m["zh"],r"[一-鿿]{1,12}")
        check_name(m["table"],r"[a-z][a-z0-9_]{0,62}")
        require(m["name"] not in seen and m["table"] not in tables and m["zh"] not in labels, "duplicate model")
        fields=m["fields"]
        require(isinstance(fields,list) and 1<=len(fields)<=7, "expected 1..7 fields in addition to id")
        names, zh = {"id"}, {"编号"}
        for f in fields:
            require(isinstance(f,dict) and set(f) in ({"name","type","zh"},{"name","type","zh","references"},{"name","type","zh","default"}), "invalid field")
            check_name(f["name"],r"[a-z][a-z0-9_]{0,62}")
            check_name(f["zh"],r"[一-鿿]{1,12}")
            require(f["name"] not in names and f["zh"] not in zh, "duplicate field")
            require(isinstance(f["type"],str) and f["type"] in SQL, "expected i32, i64 or text")
            if "default" in f:
                bits={"i32":32,"i64":64}.get(f["type"])
                require(bits and type(f["default"]) is int and -(1<<(bits-1))<=f["default"]<(1<<(bits-1)),
                        "default requires an in-range integer field")
            if "references" in f:
                require(f["type"]=="i32" and isinstance(f["references"],str) and f["references"] in seen,
                        "foreign key must be i32 and reference an earlier model")
            names.add(f["name"]);zh.add(f["zh"])
        indexes=m.get("indexes",{})
        require(isinstance(indexes,dict) and len(indexes)<=8,"expected up to 8 named indexes")
        numeric={"id"}|{f["name"] for f in fields if f["type"]!="text"}
        for index,cols in indexes.items():
            check_name(index,r"idx_[a-z][a-z0-9_]{0,55}")
            require(isinstance(cols,list) and 1<=len(cols)<=4 and
                    all(isinstance(c,str) and c in numeric for c in cols)
                    and len(set(cols))==len(cols),"index requires distinct numeric fields")
        require(len(set(map(tuple,indexes.values())))==len(indexes),"duplicate index columns")
        parents=m.get("belongs_to",[])
        require(isinstance(parents,list) and all(isinstance(k,str) and
                any(f["name"]==k and "references" in f for f in fields) for k in parents)
                and len(set(parents))==len(parents),"belongs_to requires distinct foreign keys")
        queries=m.get("queries",[])
        require(isinstance(queries,list) and len(queries)<=8, "expected up to 8 queries per model")
        methods=set()
        for q in queries:
            require(isinstance(q,dict) and set(q)-{"sort","any","project","groups"}=={"name","zh","where","order"}, "invalid query")
            check_name(q["name"],r"[a-z][a-z0-9_]{0,30}")
            check_name(q["zh"],r"[一-鿿]{1,12}")
            require(not methods.intersection((q["name"],q["zh"])), "duplicate query")
            methods.update((q["name"],q["zh"]))
            keys=q["where"]
            require(isinstance(keys,list) and len(keys)<=7, "expected up to 7 filters")
            alternatives=q.get("any",[])
            require(isinstance(alternatives,list) and ("any" not in q or len(alternatives)>=2)
                    and len(keys)+len(alternatives)<=7,"OR group needs at least two terms and at most seven total filters")
            groups=q.get("groups",[])
            require(isinstance(groups,list) and all(isinstance(g,list) and len(g)>=2 for g in groups),
                    "expected OR groups")
            alternatives=alternatives+[key for group in groups for key in group]
            require(len(keys)+len(alternatives)<=7,"too many conditions")
            project=q.get("project",{})
            require(isinstance(project,dict),"invalid projection")
            for dest,src in project.items():
                require(isinstance(src,str) and "." in src and dest in names and dest!="id","invalid projection")
                field,parent=filter_field(m,seen,src)
                fk=src.split(".")[0]
                require(field and field["type"]==filter_field(m,seen,dest)[0]["type"] and
                        not any(f["name"]==fk for f in parent["fields"]),"ambiguous or incompatible projection")
            filters=set()
            for pos,key in enumerate(keys+alternatives):
                require(isinstance(key,str) or (isinstance(key,list) and len(key)==2 and
                        all(isinstance(v,str) for v in key)), "invalid filter")
                column,op=condition(key)
                require(pos<len(keys) or "." not in column,"OR group requires local fields")
                require(filter_field(m,seen,column)[0] and op in ("=","<",">","<=",">=") and
                        (column,op) not in filters, "unknown or repeated filter")
                filters.add((column,op))
            sort=q.get("sort","id")
            require(isinstance(sort,str) and sort in names, "unknown sort column")
            require(q["order"] in ("asc","desc"), "order must be asc or desc")
        relations=m.get("relations",[])
        require(isinstance(relations,list) and len(relations)<=7 and
                all(isinstance(key,str) and any(f["name"]==key and "references" in f for f in fields)
                    for key in relations) and len(set(relations))==len(relations),
                "relations must list distinct foreign keys")
        if "summary" in m:
            summary=m["summary"]
            require(isinstance(summary,dict) and set(summary)=={"by","sum"} and
                    any(f["name"]==summary["by"] and "references" in f for f in fields) and
                    any(f["name"]==summary["sum"] and f["type"] in ("i32","i64") for f in fields),
                    "summary requires a foreign key and an integer column")
        require(type(m.get("objects",False)) is bool, "objects must be boolean")
        require(type(m.get("find_json",False)) is bool, "find_json must be boolean")
        if "decrement" in m:
            require(any(f["name"]==m["decrement"] and f["type"]=="i32" and "references" not in f
                        for f in fields), "decrement needs a non-reference i32 field")
        if "compare_set" in m:
            require(isinstance(m["compare_set"],str) and
                    any(f["name"]==m["compare_set"] and f["type"]=="i32" and "references" not in f
                        for f in fields), "compare_set needs a non-reference i32 field")
        require(any(f["type"]=="text" for f in fields), "owned models require a text field")
        seen[m["name"]]=m;tables.add(m["table"]);labels.add(m["zh"])
    return seen


def public(name, zh, args, result, body):
    """Both spellings expose the same implementation through the frontend ABI."""
    params=", ".join(k+":"+v for k,v in args)
    call=name+"("+",".join(("borrow " if v.startswith("borrow ") else "")+k for k,v in args)+")"
    forward="return "+call+";"
    if result.startswith("outcome"):
        forward="using result="+call+"; return move result;"
    return (f"pub fn {name}({params}) -> {result} {{\n    {body}\n}}\n"
            f"// {zh}\npub fn zh_{zh.encode().hex()}({params}) -> {result} {{ {forward} }}\n")


def bind(fields):
    lines=["var status:i32=0;"]
    for i,(key,ty) in enumerate(fields,1):
        arg=("borrow " if ty=="text" else "")+key
        lines.append(f"if status==0 {{status=db.bind_{ty}(stmt,{i},{arg});}}")
    return "\n    ".join(lines)


def prepare(sql,error):
    return f'''using sql=string_utf8();
    if !str_append(sql,"{sql}") {{{error}}}
    let stmt:i32=db.prepare(conn,borrow sql);
    if stmt<=0 {{{error.replace("return -1;", "return stmt;")}}}'''


def object_queries(m, fields):
    """Build SQL exclusively from schema identifiers and fixed operator codes."""
    name = m["name"]
    keys = [f["name"] for f in fields]
    page = name + "_Page"
    fail = f"return err::<{page},u8>(1u8);"
    def choices(param, values):
        return "\n    ".join(
            f'if {param}=={i} {{if !str_append(sql,"{value}") {{return err::<i32,u8>(1u8);}}}}'
            for i, value in enumerate(values, 1))
    operators = ["=?", "<?", "<=?", ">?", ">=?"]
    projections = []
    for index,field in enumerate(fields,1):
        if field["type"] not in ("i32","i64"):continue
        terms = [f"{fn}({field['name']})" for fn in ("SUM","AVG","MIN","MAX")]
        for mode,expr in enumerate(terms+[",".join(terms)],2):
            projections.append(f'if mode=={mode} && sort=={index} {{if !str_append(sql,",{expr}") {{return err::<i32,u8>(1u8);}}}}')
    numeric = " || ".join(f"sort=={i}" for i,f in enumerate(fields,1) if f["type"] in ("i32","i64"))
    # Pairs are one-based column and comparison indices. One bind slot is reserved for OFFSET.
    yield f"""fn {name}_chain_prepare(conn:i32,plan:[u8],sort:i32,descending:bool,pagesize:i32,mode:i32)->outcome<i32,u8> {{
    if len(plan)>14u32 || len(plan)%2u32!=0u32 || sort<1 || sort>{len(keys)} || pagesize<1 || pagesize>128 {{return err::<i32,u8>(1u8);}}
    using sql=string_utf8();
    if mode<0 || mode>6 || (mode>1 && !({numeric})) {{return err::<i32,u8>(1u8);}}
    if mode!=0 {{
        if !str_append(sql,"SELECT COUNT(id)") {{return err::<i32,u8>(1u8);}}
        {" ".join(projections)}
        if !str_append(sql," FROM {m['table']}") {{return err::<i32,u8>(1u8);}}
    }} else {{
        if !str_append(sql,"SELECT {','.join(keys)} FROM {m['table']}") {{return err::<i32,u8>(1u8);}}
    }}
    var grouped:bool=false;
    var pos:u32=0u32;
    while pos<len(plan) {{
        let column:i32=to_i32(to_f64(widen_u32(plan[pos])));
        let code:i32=to_i32(to_f64(widen_u32(plan[pos+1u32])));
        let flag:i32=code/10;
        let cmp:i32=code%10;
        if flag>3 || grouped!=(flag>=2) {{return err::<i32,u8>(1u8);}}
        if column<1 || column>{len(keys)} || cmp<1 || cmp>{len(operators)} {{return err::<i32,u8>(1u8);}}
        if pos==0u32 {{
            if !str_append(sql," WHERE ") {{return err::<i32,u8>(1u8);}}
        }} else {{
            if grouped {{
                if !str_append(sql," OR ") {{return err::<i32,u8>(1u8);}}
            }} else {{
                if !str_append(sql," AND ") {{return err::<i32,u8>(1u8);}}
            }}
        }}
        if flag==1 {{
            if !str_append(sql,"(") {{return err::<i32,u8>(1u8);}}
            grouped=true;
        }}
        {choices("column",keys)}
        {choices("cmp",operators)}
        if flag==3 {{
            if !str_append(sql,")") {{return err::<i32,u8>(1u8);}}
            grouped=false;
        }}
        pos=pos+2u32;
    }}
    if grouped {{return err::<i32,u8>(1u8);}}
    if mode!=0 {{
        if !str_append(sql," LIMIT 1") {{return err::<i32,u8>(1u8);}}
    }} else {{
        if !str_append(sql," ORDER BY ") {{return err::<i32,u8>(1u8);}}
        {choices("sort",keys)}
        if descending {{if !str_append(sql," DESC") {{return err::<i32,u8>(1u8);}}}}
        if sort!=1 {{if !str_append(sql,",id ASC") {{return err::<i32,u8>(1u8);}}}}
        using digits=try writer.integer(pagesize);
        if !str_append(sql," LIMIT ") || !str_append(sql,borrow digits,len(digits)) || !str_append(sql," OFFSET ?") {{return err::<i32,u8>(1u8);}}
    }}
    let stmt:i32=db.prepare(conn,borrow sql);
    if stmt<=0 {{return err::<i32,u8>(1u8);}}
    return ok::<i32,u8>(stmt);
}}
pub fn {name}_chain_groups()->bool {{return true;}}
pub fn {name}_chain_open(conn:i32,plan:[u8],sort:i32,descending:bool,pagesize:i32)->outcome<i32,u8> {{
    return {name}_chain_prepare(conn,plan,sort,descending,pagesize,0);
}}
pub fn {name}_chain_count(conn:i32,plan:[u8])->outcome<i32,u8> {{
    return {name}_chain_prepare(conn,plan,1,false,1,1);
}}
pub fn {name}_chain_aggregate(conn:i32,plan:[u8],column:i32,mode:i32)->outcome<i32,u8> {{
    if mode<2 {{return err::<i32,u8>(1u8);}}
    return {name}_chain_prepare(conn,plan,column,false,1,mode);
}}
pub fn {name}_chain_finish(stmt:i32,status:i32,index:i32,offset:i32)->outcome<{page},u8> {{
    if stmt<=0 {{{fail}}}
    if status!=0 || offset<0 || db.bind_i32(stmt,index,offset)!=0 {{let closed:i32=db.finalize(stmt); {fail}}}
    using rows={name}_collect(stmt);
    if db.finalize(stmt)!=0 {{{fail}}}
    return move rows;
}}"""
    for index, field in enumerate([None, *fields]):
        params = "conn:i32,"
        bindings = []
        suffix = "all"
        cmp = "0u8"
        check = ""
        if field:
            suffix = "by_" + field["name"]
            ty = field["type"]
            params += "cmp:i32,value:" + ("borrow [u8]" if ty=="text" else ty) + ","
            bindings.append(("value",ty))
            cmp = "narrow_u8(to_u32(to_f64(cmp)))"
            check = f"if cmp<1 || cmp>{len(operators)} {{{fail}}}"
        size = 2 if field else 0
        yield f"""pub fn {name}_chain_{suffix}({params}sort:i32,descending:bool,pagesize:i32,offset:i32)->outcome<{page},u8> {{
    {check}
    let plan:[u8;2]=[{index}u8,{cmp}];
    let stmt:i32=try {name}_chain_open(conn,slice(plan,0u32,{size}u32),sort,descending,pagesize);
    if stmt<=0 {{{fail}}}
    {bind(bindings)}
    using rows={name}_chain_finish(stmt,status,{len(bindings)+1},offset);
    return move rows;
}}"""


def object_page(m,fields):
    """A typed page owns one vector per column, in the same order as create/update."""
    name=m["name"]
    page=name+"_Page"
    result=f"outcome<{page},u8>"
    fail=f"return err::<{page},u8>(1u8);"
    keys=[f["name"] for f in fields]
    types=["string_utf8" if f["type"]=="text" else f["type"] for f in fields]
    members=", ".join(f"col_{key}:vec<{ty}>" for key,ty in zip(keys,types))
    yield f"pub owned struct {page} {{ {members} }}"
    init=[];read=[];moves=[]
    for i,ty in enumerate(types):
        init.append(f"using c{i}=vec::<{ty}>();")
        moves.append(f"move c{i}")
        if ty=="string_utf8":
            read.append(f"using v{i}=try read_text(stmt,{i});")
            push="textvec_push_move"
        else:
            read.append(f"let v{i}:{ty}=try db.read_{ty}(stmt,{i});")
            push="vec_push"
        read.append(f"if !{push}(c{i},v{i}) {{{fail}}}")
    yield f'''fn {name}_collect(stmt:i32)->{result} {{
    {" ".join(init)}
    var status:i32=db.step(stmt);
    while status==1 {{
        {" ".join(read)}
        status=db.step(stmt);
    }}
    if status!=0 {{{fail}}}
    using data={page}({",".join(moves)});
    return ok::<{page},u8>(move data);
}}'''
    sql=f"SELECT {','.join(keys)} FROM {m['table']} ORDER BY id LIMIT 20 OFFSET ?"
    body=f'''if offset<0 {{{fail}}}
    {prepare(sql,fail)}
    if db.bind_i32(stmt,1,offset)!=0 {{let closed:i32=db.finalize(stmt); {fail}}}
    using rows={name}_collect(stmt);
    if db.finalize(stmt)!=0 {{{fail}}}
    return move rows;'''
    yield public(name+"_objects","分页读取"+m["zh"]+"对象",[("conn","i32"),("offset","i32")],result,body)


def generate_model(m, models):
    name, zh, table = m["name"], m["zh"], m["table"]
    fields=[ID,*m["fields"]]
    keys=[f["name"] for f in fields]
    columns=",".join(keys)
    types=[f["type"] for f in fields]
    args=[("p"+str(i),ty) for i,ty in enumerate(types)]
    conn=[("conn","i32")]
    owned=f"outcome<{name},u8>"
    failed=f"return err::<{name},u8>(1u8);"
    bad="return err::<string_utf8,u8>(1u8);"
    members=", ".join("f"+str(i)+":"+("string_utf8" if ty=="text" else ty) for i,ty in enumerate(types))
    yield f"pub owned struct {name} {{ {members} }}\n"
    for op,label,sql,values in [
        ("create","创建",f"INSERT INTO {table}({columns}) VALUES({','.join('?' for _ in keys)})",args),
        ("update","更新",f"UPDATE {table} SET "+",".join(k+"=?" for k in keys[1:])+" WHERE id=?",args[1:]+args[:1]),
        ("delete","删除",f"DELETE FROM {table} WHERE id=?",args[:1])]:
        inputs=args[:1] if op=="delete" else args
        params=[(key,"borrow [u8]" if ty=="text" else ty) for key,ty in inputs]
        checks=["p0<=0"]+[f"len({key})>1024u32" for key,ty in inputs if ty=="text"]
        body="if "+" || ".join(checks)+" {return -1;}\n    "+prepare(sql,"return -1;")
        body+="\n    "+bind(values)+"\n    return finish(stmt,status);"
        yield public(name+"_"+op,label+zh,conn+params,"i32",body)

    if "decrement" in m:
        key=m["decrement"]
        label=next(f["zh"] for f in fields if f["name"]==key)
        sql=f"UPDATE {table} SET {key}={key}-? WHERE id=? AND {key}>=?"
        params=[("id","i32"),("quantity","i32")]
        body="if id<=0 || quantity<=0 {return -1;}\n    "+prepare(sql,"return -1;")
        body+="\n    "+bind([params[1],params[0],params[1]])+"\n    return finish(stmt,status);"
        yield public(name+"_decrement_"+key,"扣减"+zh+label,conn+params,"i32",body)

    if "compare_set" in m:
        key=m["compare_set"]
        label=next(f["zh"] for f in fields if f["name"]==key)
        sql=f"UPDATE {table} SET {key}=? WHERE id=? AND {key}=?"
        params=[("id","i32"),("previous","i32"),("next_value","i32")]
        body="if id<=0 || previous==next_value {return -1;}\n    "+prepare(sql,"return -1;")
        body+="\n    "+bind([params[2],params[0],params[1]])+"\n    return finish(stmt,status);"
        yield public(name+"_compare_set_"+key,"比较更新"+zh+label,conn+params,"i32",body)

    read=[];values=[];render=["using out=string_utf8();"]
    for i,f in enumerate(fields):
        ty=f["type"];v=f"v{i}";member=f"item.f{i}"
        if ty=="text":
            read.append(f"using {v}=try read_text(stmt,{i});")
            values.append("move "+v)
            expr=f"writer.quote(borrow {member})"
            getter=f"using out=string_utf8(); if !str_append(out,borrow {member},len({member})) {{{bad}}} return ok::<string_utf8,u8>(move out);"
        else:
            read.append(f"let {v}:{ty}=try db.read_{ty}(stmt,{i});")
            values.append(v)
            expr=("writer.integer" if ty=="i32" else "writer.integer_i64")+f"({member})"
            getter=f"return {member};"
        yield public(name+"_get_"+f["name"],zh+f["zh"],[("item","borrow "+name)],TEXT if ty=="text" else ty,getter)
        prefix=json.dumps(("{" if i==0 else ",")+json.dumps(f["name"])+":")
        render.append(f"using {v}=try {expr};")
        render.append(f"if !str_append(out,{prefix}) || !str_append(out,borrow {v},len({v})) {{{bad}}}")
    read += [f"using item={name}({','.join(values)});",f"return ok::<{name},u8>(move item);"]
    render += ['if !str_append(out,"}") {'+bad+'}',"return ok::<string_utf8,u8>(move out);"]
    yield f"fn {name}_read(stmt:i32) -> {owned} {{\n    "+"\n    ".join(read)+"\n}"
    yield public(name+"_json",zh+"转文本",[("item","borrow "+name)],TEXT,"\n    ".join(render))
    find=prepare(f"SELECT {columns} FROM {table} WHERE id=? LIMIT 1",failed)
    find+=f'''
    var status:i32=db.bind_i32(stmt,1,id);
    if status==0 {{status=db.step(stmt);}}
    if status!=1 {{
        let closed:i32=db.finalize(stmt);
        if status==0 && closed==0 {{return err::<{name},u8>(2u8);}}
        {failed}
    }}
    using result={name}_read(stmt);
    if db.finalize(stmt)!=0 {{{failed}}}
    return move result;'''
    yield public(name+"_find","查询"+zh,conn+[("id","i32")],owned,find)
    if m.get("objects"):
        yield from object_page(m,fields)
        yield from object_queries(m,fields)
    if m.get("find_json"):
        body=f"""using item=try {name}_find(conn,id);
    using data={name}_json(borrow item);
    return move data;"""
        yield public(name+"_find_json","查询"+zh+"文本",conn+[("id","i32")],TEXT,body)
    yield f'''fn {name}_rows_bounded(stmt:i32,cap:u32) -> {TEXT} {{
    using out=string_utf8();
    if !str_append(out,"[") {{{bad}}}
    var status:i32=db.step(stmt);
    var count:u32=0u32;
    while status==1 {{
        if cap!=0u32 && count>=cap {{{bad}}}
        count=count+1u32;
        using item=try {name}_read(stmt);
        using row=try {name}_json(borrow item);
        if len(out)>1u32 && !str_append(out,",") {{{bad}}}
        if !str_append(out,borrow row,len(row)) {{{bad}}}
        status=db.step(stmt);
    }}
    if status!=0 || !str_append(out,"]") {{{bad}}}
    return ok::<string_utf8,u8>(move out);
}}'''
    yield f"""fn {name}_rows(stmt:i32)->{TEXT} {{
    using rows={name}_rows_bounded(stmt,0u32);
    return move rows;
}}"""
    if "summary" in m:
        summary=m["summary"]
        query=prepare(f"SELECT COUNT(id),SUM({summary['sum']}) FROM {table} WHERE {summary['by']}=? LIMIT 1",bad)
        yield f'''fn {name}_totals(stmt:i32) -> {TEXT} {{
    let count:i64=try db.read_i64(stmt,0);
    using digits=try writer.integer_i64(count);
    using out=string_utf8();
    if !str_append(out,"{{\\"count\\":") || !str_append(out,borrow digits,len(digits)) || !str_append(out,",\\"sum\\":") {{{bad}}}
    if count==0i64 {{
        if !str_append(out,"0") {{{bad}}}
    }} else {{
        using total=try read_text(stmt,1);
        if !str_append(out,borrow total,len(total)) {{{bad}}}
    }}
    if !str_append(out,"}}") {{{bad}}}
    return ok::<string_utf8,u8>(move out);
}}'''
        body=f'''{query}
    if db.bind_i32(stmt,1,id)!=0 || db.step(stmt)!=1 {{let closed:i32=db.finalize(stmt); {bad}}}
    using result={name}_totals(stmt);
    if db.finalize(stmt)!=0 {{{bad}}}
    return move result;'''
        yield public(name+"_summary","统计"+zh,conn+[("id","i32")],TEXT,body)

    custom={}
    pages=[("_page","分页查询"+zh,[], "id","20",[])]
    for field in m["fields"]:
        pages.append(("_by_"+field["name"],"按"+field["zh"]+"查询"+zh,[field["name"]],"id","20",[]))
    for q in m.get("queries",[]):
        sort=q.get("sort","id")
        ordering=sort+" "+q["order"].upper()+(",id ASC" if sort!="id" else "")
        custom["_query_"+q["name"]]=q
        pages.append(("_query_"+q["name"],q["zh"],q["where"],ordering,None,q.get("any",[])))
    for suffix,label,filters,direction,limit,alternatives in pages:
        options=custom.get(suffix,{})
        groups=([alternatives] if alternatives else [])+options.get("groups",[])
        filters=[condition(k) for k in filters+[k for group in groups for k in group]]
        clauses,params=[],[]
        for i,(k,op) in enumerate(filters):
            field,parent=filter_field(m,models,k)
            term=field["name"]+op+"?"
            if parent:
                term=k.split(".")[0]+" IN (SELECT id FROM "+parent["table"]+" WHERE "+term+")"
            clauses.append(term)
            params.append(("filtervalue" if limit else "v"+str(i),field["type"]))
        end=len(filters)
        for group in reversed(groups):
            start=end-len(group)
            clauses[start:end]=["("+" OR ".join(clauses[start:end])+")"]
            end=start
        where=" WHERE "+" AND ".join(clauses) if clauses else ""
        params.append(("offset","i32"))
        inputs=params[:]
        selected=keys.copy()
        for dest,src in options.get("project",{}).items():
            field,parent=filter_field(m,models,src)
            selected[keys.index(dest)]=f"(SELECT {field['name']} FROM {parent['table']} WHERE id={src.split('.')[0]} LIMIT 1)"
        sql=f"SELECT {','.join(selected)} FROM {table}{where} ORDER BY {direction} LIMIT "
        if limit:
            query=prepare(sql+limit+" OFFSET ?",bad)
        else:
            inputs.insert(-1,("pagesize","i32"))
            # Only decimal digits from a bounded integer can enter the LIMIT literal.
            query=f'''if pagesize<1 || pagesize>128 {{{bad}}}
    using digits=try writer.integer(pagesize);
    using sql=string_utf8();
    if !str_append(sql,"{sql}") || !str_append(sql,borrow digits,len(digits)) || !str_append(sql," OFFSET ?") {{{bad}}}
    let stmt:i32=db.prepare(conn,borrow sql);
    if stmt<=0 {{{bad}}}'''
        body=f'''if offset<0 {{{bad}}}
    {query}
    {bind(params)}
    if status!=0 {{let closed:i32=db.finalize(stmt); {bad}}}
    using result={name}_rows(stmt);
    if db.finalize(stmt)!=0 {{{bad}}}
    return move result;'''
        yield public(name+suffix,label,conn+[(k,"borrow [u8]" if t=="text" else t) for k,t in inputs],TEXT,body)

    for slot,field in enumerate(m["fields"],1):
        if field["name"] in m.get("belongs_to",[]):
            parent=models[field["references"]]
            dest=parent["name"]
            yield public(name+"_parent_"+field["name"],"按"+field["zh"]+"查询"+parent["zh"],
                         [("item","borrow "+name),*conn],f"outcome<{dest},u8>",
                         f"using value={dest}_find(conn,item.f{slot}); return move value;")
        if field["name"] not in m.get("relations",[]):continue
        parent=models[field["references"]]
        target=field["name"]
        body=f"using rows={name}_by_{target}(conn,parent.f0,offset); return move rows;"
        yield public(name+"_for_"+target,"按"+field["zh"]+"关联"+zh,
                     [("parent","borrow "+parent["name"]),*conn,("offset","i32")],TEXT,body)
        if m.get("objects") and parent.get("objects"):
            # An exported, typed helper is the relationship contract. The frontend
            # detects it by exact parent, child and FK names; no naming guesses.
            relation=parent["name"]+"_relation_"+name+"_"+target
            page=name+"_Page"
            yield f"""pub fn {relation}(conn:i32,id:i32,sort:i32,descending:bool,pagesize:i32,offset:i32)->outcome<{page},u8> {{
    if id<=0 {{return err::<{page},u8>(1u8);}}
    using rows={name}_chain_by_{target}(conn,1,id,sort,descending,pagesize,offset);
    return move rows;
}}"""
            include=parent["name"]+"_include_"+name+"_"+target
            query=prepare(f"SELECT {columns} FROM {table} WHERE {target}=? ORDER BY id LIMIT 128",bad)
            # The driver allows up to LIMIT 128. Reserve the final row as an
            # overflow sentinel, so a single SELECT can return an entire child
            # array (at most 127 rows) or fail without a count/read race.
            yield f"""pub fn {include}(conn:i32,id:i32)->{TEXT} {{
    if id<=0 {{{bad}}}
    {query}
    if db.bind_i32(stmt,1,id)!=0 {{let closed:i32=db.finalize(stmt); {bad}}}
    using rows={name}_rows_bounded(stmt,127u32);
    if db.finalize(stmt)!=0 {{{bad}}}
    return move rows;
}}"""



def column(field):
    spec=field["name"]+" "+SQL[field["type"]]+" NOT NULL"
    if "default" in field:
        spec+=" DEFAULT "+str(field["default"])
    return spec


def index_sql(name,cols):
    return "INDEX "+name+" ("+",".join(cols)+")"


def create_table(m, models):
    cols=["id INT PRIMARY KEY", *map(column,m["fields"])]
    cols.extend(index_sql(k,v) for k,v in sorted(m.get("indexes",{}).items()))
    for f in m["fields"]:
        if "references" in f:
            parent=models[f["references"]]["table"]
            cols.append(f"FOREIGN KEY ({f['name']}) REFERENCES {parent}(id)")
    return "CREATE TABLE "+m["table"]+" (\n    "+",\n    ".join(cols)+"\n) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;"


def migration(previous, schema, models):
    old=validate(previous)
    require(version_tuple(schema["version"])>version_tuple(previous["version"]), "increase version for migration")
    require(old.keys()<=models.keys(), "removing or renaming a model requires a manual migration")
    statements=[]
    for key,m in models.items():
        if key not in old:
            statements.append(create_table(m,models))
            continue
        prior=old[key]
        require(prior["table"]==m["table"], "renaming a table requires a manual migration")
        fields={f["name"]:f for f in m["fields"]}
        for f in prior["fields"]:
            require(fields.get(f["name"])==f, "changing or dropping a field requires a manual migration")
        for f in m["fields"]:
            if f not in prior["fields"]:
                require("default" in f, "a new column on an existing table needs an explicit integer default")
                statements.append("ALTER TABLE "+m["table"]+" ADD COLUMN "+column(f)+";")
        before=prior.get("indexes",{});after=m.get("indexes",{})
        require(all(after.get(k)==v for k,v in before.items()),"changing or dropping an index requires a manual migration")
        for idx,cols in sorted(after.items()):
            if idx not in before:statements.append("ALTER TABLE "+m["table"]+" ADD "+index_sql(idx,cols)+";")
    return statements


def generate(schema, dest, previous=None):
    models=validate(schema)
    code=[(SAMPLE/"runtime.mor").read_text(encoding="utf-8")]
    ddl=[]
    if any(m.get("objects") for m in models.values()):
        code.append("""fn agg_value(stmt:i32,col:i32)->outcome<string_utf8,u8> {
    let kind:i32=db.kind(stmt,col);
    if kind==5 {
        using empty=string_utf8();
        if !str_append(empty,"null") {return err::<string_utf8,u8>(1u8);}
        return ok::<string_utf8,u8>(move empty);
    }
    if kind==1 {
        let n:i64=try db.read_i64(stmt,col);
        using digits=writer.integer_i64(n);
        return move digits;
    }
    using decimal=read_text(stmt,col);
    return move decimal;
}
fn agg_row(stmt:i32,summary:bool)->outcome<string_utf8,u8> {
    if !summary {
        using only=agg_value(stmt,1);
        return move only;
    }
    using out=string_utf8();
    using n=try agg_value(stmt,0);
    using total=try agg_value(stmt,1);
    using mean=try agg_value(stmt,2);
    using low=try agg_value(stmt,3);
    using high=try agg_value(stmt,4);
    if !str_append(out,"{\\"count\\":") || !str_append(out,borrow n,len(n)) ||
       !str_append(out,",\\"sum\\":") || !str_append(out,borrow total,len(total)) ||
       !str_append(out,",\\"avg\\":") || !str_append(out,borrow mean,len(mean)) ||
       !str_append(out,",\\"min\\":") || !str_append(out,borrow low,len(low)) ||
       !str_append(out,",\\"max\\":") || !str_append(out,borrow high,len(high)) ||
       !str_append(out,"}") {return err::<string_utf8,u8>(1u8);}
    return ok::<string_utf8,u8>(move out);
}
pub fn chain_aggregate_finish(stmt:i32,status:i32,summary:bool)->outcome<string_utf8,u8> {
    if status!=0 || db.step(stmt)!=1 {
        let closed:i32=db.finalize(stmt);
        return err::<string_utf8,u8>(1u8);
    }
    using result=agg_row(stmt,summary);
    if db.finalize(stmt)!=0 {return err::<string_utf8,u8>(1u8);}
    return move result;
}""")
        code.append("""pub fn chain_count_finish(stmt:i32,status:i32)->outcome<i64,u8> {
    if status!=0 || db.step(stmt)!=1 {
        let closed:i32=db.finalize(stmt);
        return err::<i64,u8>(1u8);
    }
    let total:outcome<i64,u8> = db.read_i64(stmt,0);
    if db.finalize(stmt)!=0 {return err::<i64,u8>(1u8);}
    return total;
}""")
        for ty in ("i32","i64","text"):
            kind="borrow [u8]" if ty=="text" else ty
            arg="borrow value" if ty=="text" else "value"
            code.append(f"pub fn chain_bind_{ty}(stmt:i32,index:i32,value:{kind})->i32 {{return db.bind_{ty}(stmt,index,{arg});}}")
    for m in models.values():
        code.extend(generate_model(m, models))
        ddl.append(create_table(m,models))
    if previous is not None:
        changes=migration(previous,schema,models)
        (dest/"migration.sql").write_text("\n".join(changes)+"\n",encoding="utf-8")
    config=dict(version=1,name="orm",package_version=schema["version"],entry="orm.mor",
                capabilities=["heap","db.mysql.local"])
    (dest/"moraine.json").write_text(json.dumps(config,indent=2)+"\n")
    (dest/"orm.mor").write_text("\n".join(code)+"\n",encoding="utf-8")
    (dest/"schema.sql").write_text("\n".join(ddl)+"\n",encoding="utf-8")


def demo():
    """Only the SDK's own example and newly initialized socket-only server."""
    spec=importlib.util.spec_from_file_location("orm_fixture", ROOT/"examples/mysql-records/fixture.py")
    fixture=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    require(fixture.installed(),"demo requires an existing Oracle MySQL 8 server and development tools")
    def run(*args):
        subprocess.run([sys.executable,"-E","-s","-S","-B","-X","pycache_prefix=/dev/null",ROOT/"moraine.py",*args],check=True)
    with tempfile.TemporaryDirectory() as tmp:
        app=Path(tmp)/"shop"
        run("new",app,"--template","zh-orm")
        schema=validate(read_json(SAMPLE/"models.json"))
        with fixture.running() as db:
            db.query("USE moraine_fixture;\n"+"\n".join(create_table(m,schema) for m in schema.values()))
            run("run","--project",app,"--",db.sock)
            for m in schema.values():
                require(db.query("SELECT COUNT(*) FROM moraine_fixture."+m["table"])==b"0\n","rollback failed")
            print("示例事务已回滚，用户和订单表均为空。")


def query_schema(args):
    """Extend a checked schema, without accepting SQL fragments or literal values."""
    schema=read_json(args.schema)
    models=validate(schema)
    require(VERSION.fullmatch(args.version) and version_tuple(args.version)>version_tuple(schema["version"]),
            "new package version must increase")
    model=next((m for m in models.values() if args.model in (m["name"],m["zh"])),None)
    require(model is not None,"unknown query model")
    fields={f[k]:f["name"] for f in [ID,*model["fields"]] for k in ("zh","name")}
    def column(label):
        require(label in fields,"unknown query field: "+label)
        return fields[label]
    filters=[]
    for expression in args.where+args.any:
        match=re.fullmatch(r"([a-z][a-z0-9_]*|[一-鿿]+)(?:[.]([a-z][a-z0-9_]*|[一-鿿]+))?(<=|>=|=|<|>)?",expression)
        require(match,"expected a field and optional comparison operator, without a value")
        key=column(match[1])
        if match[2]:
            ref=next((f.get("references") for f in model["fields"] if f["name"]==key),None)
            require(ref in models,"expected a foreign key before the dot")
            remote={f[k]:f["name"] for f in [ID,*models[ref]["fields"]] for k in ("zh","name")}
            require(match[2] in remote,"unknown parent field")
            key+="."+remote[match[2]]
        filters.append([key,match[3] or "="])
    model.setdefault("queries",[]).append(dict(name=args.name,zh=args.zh,where=filters[:len(args.where)],
            sort=column(args.sort),order={"升序":"asc","降序":"desc"}.get(args.order,args.order)))
    if args.any:model["queries"][-1]["any"]=filters[len(args.where):]
    for label in args.relation:
        foreign=column(label)
        for key in ("relations","belongs_to"):
            if foreign not in model.setdefault(key,[]):model[key].append(foreign)
    schema["version"]=args.version
    validate(schema)
    return schema


def main(argv):
    parser=argparse.ArgumentParser(prog="moraine orm",description=__doc__)
    sub=parser.add_subparsers(dest="action",required=True)
    sub.add_parser("demo",help="run the Chinese shop example against an isolated temporary MySQL server")
    query=sub.add_parser("query",help="write an extended named-query schema to stdout, using Chinese or native model fields")
    query.add_argument("schema",type=Path)
    for option in ("model","name","zh","version"):
        query.add_argument("--"+option,required=True)
    query.add_argument("--where",action="append",default=[],help="field with optional operator, e.g. 金额分>= or 用户编号.姓名")
    query.add_argument("--any",action="append",default=[],help="repeat 2+ local comparisons for a grouped OR after --where")
    query.add_argument("--sort",default="id")
    query.add_argument("--order",choices=["asc","desc","升序","降序"],default="asc")
    query.add_argument("--relation",action="append",default=[],help="generate both directions for a foreign key")
    build=sub.add_parser("generate",help="emit checked model sources, archive and SQL without connecting")
    build.add_argument("schema",type=Path)
    build.add_argument("-o","--output",required=True,type=Path)
    build.add_argument("--from-schema",type=Path,help="also emit an additive migration from an earlier schema")
    args=parser.parse_args(argv)
    try:
        if args.action=="query":
            print(json.dumps(query_schema(args),ensure_ascii=False,indent=2))
            return 0
        if args.action=="demo":
            demo()
            return 0
        dest=args.output.absolute()
        require(not dest.exists() and not dest.is_symlink(),"output directory must not exist")
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            project=Path(tmp)/"models"
            project.mkdir(mode=0o700)
            previous=read_json(args.from_schema) if args.from_schema else None
            if args.from_schema:require(isinstance(previous,dict),"invalid previous schema")
            generate(read_json(args.schema),project,previous)
            from moraine_archive import pack
            archive=project/"orm.morpkg"
            pack(project,archive)
            subprocess.run([sys.executable,"-E","-s","-S","-B","-X","pycache_prefix=/dev/null",ROOT/"moraine.py","package","interface",archive],
                           check=True,stdout=subprocess.DEVNULL)
            dest.mkdir(mode=0o700)
            try:os.replace(project,dest)
            except OSError:
                dest.rmdir()
                raise
        print(dest/"orm.morpkg")
        return 0
    except (ValueError,OSError,RuntimeError,subprocess.SubprocessError) as err:
        print("moraine orm:",err,file=sys.stderr)
        return 1
