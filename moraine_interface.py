"""Checked, deterministic source-level package interface contracts (preview v1)."""
import itertools
from pathlib import Path
import re
import tempfile

from moraine_packages import canonical,digest,require,resolve_project,version_tuple,MAX_PACKAGES
from moraine_archive import read_archive,select_archives,dependency_plan,populate,verify_tree,archive_data,SUFFIX

FORMAT=1
KIND="moraine-source-interface-preview"
MAX_MEMBERS=2048
MAX_TYPES=256
MAX_REPORT=2*1024*1024

def bounded_report(value):
    require(len(canonical(value))<=MAX_REPORT,"interface report exceeds byte limit")
    return value

def inspect(archive,dependencies=()):
    """Read only explicit archives; compile in a disposable verified source graph."""
    from moraine import Modules,Compiler,Token,Error,host_triple,check_profile,TYPES,BORROWS,outcome_types,GENERIC_DOMAINS,test_cases
    from moraine_capabilities import report,validate
    from moraine_version import VERSION
    require(archive.suffix==SUFFIX and all(p.suffix==SUFFIX for p in dependencies),"interface requires .morpkg archives")
    require(len(dependencies)+1<=MAX_PACKAGES,"interface archive count exceeds limit")
    config,files,checksum,pins=read_archive(archive)
    package=config["name"];version=config["package_version"]
    archives=select_archives(dependencies) if dependencies else {}
    require(package not in archives,"root package cannot also be a dependency archive")
    archives[package]=(config,files,checksum,pins)
    tree=dependency_plan(package,version,archives)
    require(validate(config) is not None,"interface requires an explicit root capabilities contract")
    with tempfile.TemporaryDirectory(prefix="moraine-interface-") as temporary:
        root=Path(temporary).resolve()/package
        populate(root,tree);verify_tree(root,tree)
        graph=resolve_project(root/"moraine.json",config)
        require(graph.project.digest==tree[5],"verified archive graph identity mismatch")
        # Immutable verified snapshot, not a write or an implicit project lock.
        graph.locked=True
        for pkg in graph.packages.values():list(test_cases(pkg.config.get("tests",[])))
        entry=graph.project.entry
        modules=Modules(entry,profile="hosted",package_graph=graph)
        try:
            # Load as an imported library: entry export/C-main symbols are not a
            # normal package interface. Hosted functions need no executable main.
            modules.load(entry,Token("package",0,entry))
            parsed=modules.parse(entry)
            target=host_triple()
            compiler=Compiler(parsed,target);compiler.compile();check_profile(compiler,"hosted")
            effects=report(modules,parsed,graph)
            require(not effects["missing"],"missing capabilities in package interface: "+", ".join(effects["missing"]))
        except Error as err:
            origin=err.token.origin or entry
            text=modules.sources.get(origin,"")
            relative=origin.relative_to(root).as_posix() if root in origin.parents else "std:"+origin.stem
            row=text.count("\n",0,err.token.pos)+1
            col=err.token.pos-text.rfind("\n",0,err.token.pos)
            raise ValueError(f"{package}:{relative}:{row}:{col}: {err.message}") from None
        except (RuntimeError,RecursionError) as err:
            raise ValueError("package interface compiler check failed: "+str(err)) from None

        # Public nominal identity follows the actual resolved module, not the
        # compiler's private mN symbol prefix or the user's physical root path.
        nominal={}
        for path,visible in modules.enum_exports.items():
            if not visible:continue
            owner_root=graph.root_for(path)
            require(owner_root is not None,"unsupported public nominal type in bundled module")
            owner=graph.packages[owner_root]
            slot=owner_root.relative_to(root).as_posix()
            module="entry" if path==owner.entry else "source:"+path.relative_to(owner_root).as_posix()
            for name,internal in visible.items():
                identity="|".join((slot,owner.config["name"],module,name))
                require(internal not in nominal,"duplicate public nominal identity")
                nominal[internal]=(identity,name,path==entry)
        shapes={}
        def type_contract(t):
            from moraine import record_borrow,container_view
            if container_view(t):return {"borrow":"exclusive" if t.startswith("borrow mut:") else "shared","type":t.split(":")[1]}
            if record_borrow(t):return {"borrow":"shared","type":type_contract(record_borrow(t))}
            payload=outcome_types(t)
            if payload and (payload[0] in compiler.owned_records or payload[1] in compiler.enums):
                good,bad=payload
                if compiler.is_owned_outcome(t):
                    from moraine import RESULT_OWNER_KINDS
                    return {"owned_outcome":{"ok":good if good in RESULT_OWNER_KINDS else type_contract(good),"err":type_contract(bad)}}
                return {"outcome":{"ok":type_contract(good),"err":type_contract(bad)}}
            if t=="u8[]" or t in TYPES or t in BORROWS or outcome_types(t) or re.fullmatch(r"[iu](?:8|16|32|64)\[[0-9]+\]",t):
                return t
            require(t in nominal,"unsupported public type in source interface: "+t)
            add_nominal(t)
            return {"nominal":nominal[t][0]}
        def add_nominal(internal):
            identity,name,visible=nominal[internal]
            if identity in shapes:return
            require(len(shapes)<MAX_TYPES,"interface public type limit exceeded")
            if internal in compiler.enums:
                variants=compiler.enums[internal]
                shape={"kind":"enum","variants":[{"name":key,"payload":payload} for key,(_,payload) in variants.items()]}
            elif internal in compiler.owned_records:
                from moraine import record_value
                shape={"kind":"owned-struct","fields":[({"name":field.text,"value":kind} if record_value(kind) else {"name":field.text,"owner":type_contract(kind) if kind in compiler.owned_records else kind}) for field,kind in compiler.owned_records[internal]]}
            else:raise ValueError("unsupported public nominal type: "+name)
            shapes[identity]={"id":identity,"name":name,"entry_public":visible,**shape}
        for internal,(_,_,visible) in nominal.items():
            if visible:add_nominal(internal)

        public=modules.modules[entry][2]
        require(len(public)<=MAX_MEMBERS,"interface public function limit exceeded")
        functions={}
        for spelling,internal in sorted(public.items()):
            base,separator,encoded=spelling.partition("$g$")
            types=encoded.split("$") if separator else []
            require(internal in compiler.funcs,"unsupported public function in source interface: "+base)
            _,args,ret,_,_=compiler.funcs[internal]
            instance={"type_args":types,"parameters":[type_contract(t) for _,t in args],"return":type_contract(ret)}
            functions.setdefault(base,[]).append(instance)
        entries=[]
        for name,instances in sorted(functions.items()):
            instances.sort(key=lambda x:x["type_args"])
            choices=[item["type_args"] for item in instances];arity=len(choices[0])
            require(all(len(row)==arity for row in choices),"unsupported mixed generic arity")
            domains=[]
            for i in range(arity):
                allowed=sorted({row[i] for row in choices})
                domain=next((name for name,values in GENERIC_DOMAINS.items() if list(values)==allowed),None)
                # A trait may admit a strict subset of a numeric domain.
                if domain is None:
                    require(set(allowed)<=set(GENERIC_DOMAINS["number"]),"unsupported generic domain")
                    domain="closed-numeric"
                domains.append({"domain":domain,"types":allowed})
            product=list(itertools.product(*[d["types"] for d in domains]))
            require(product==[tuple(row) for row in choices],"unsupported incomplete generic domain")
            entries.append({"name":name,"generic_domains":domains,"instances":instances})
        api={"functions":entries,"types":[shape for _,shape in sorted(shapes.items())],
             "capabilities":{"declared":effects["declared"],"required":effects["required"]}}
        # Omit empty metadata so pre-trait packages retain their fingerprints.
        traits=modules.trait_exports[entry]
        if traits:
            require(len(traits)<=MAX_TYPES,"interface trait limit exceeded")
            require(sum(len(m)*(1+len(impls)) for m,impls in traits.values())<=MAX_MEMBERS,
                    "interface trait member limit exceeded")
            api["traits"]={name:{"methods":methods,
                "implementations":{ty:{method:target.text for method,target in bindings.items()}
                                   for ty,bindings in impls.items()}}
                for name,(methods,impls) in traits.items()}
        link_records=[]
        for path,pkg in sorted(graph.packages.items(),key=lambda item:item[0].relative_to(root).as_posix()):
            if path==root:continue
            link_records.append({"slot":path.relative_to(root).as_posix(),"name":pkg.config["name"],
                                 "version":pkg.config["package_version"],"graph_sha256":pkg.digest})
        # Verify all original bytes and pins; no external JSON signature is trusted.
        verify_tree(root,tree)
        fingerprint=digest(canonical({"format":FORMAT,"kind":KIND,"package":package,"interface":api}))
        return bounded_report({"format":FORMAT,"kind":KIND,"sdk_version":VERSION,"verified_target":target,
            "package":package,"package_version":version,"archive_sha256":digest(canonical(archive_data(config,files,pins))),
            "graph_sha256":graph.project.digest,"dependencies":link_records,"interface_sha256":fingerprint,"interface":api})

def compare(old,new):
    """Only in-process reports generated by inspect are accepted by the CLI."""
    require(old["package"]==new["package"],"cannot compare different package names")
    lv,rv=version_tuple(old["package_version"]),version_tuple(new["package_version"])
    require(rv>=lv,"new package version is older than baseline")
    if rv==lv:require(old["graph_sha256"]==new["graph_sha256"],"same exact package version has different content; refuse comparison")
    breaking=[];additions=[];review=[]
    left=old["interface"];right=new["interface"]
    a={f["name"]:f for f in left["functions"]};b={f["name"]:f for f in right["functions"]}
    for name in sorted(a.keys()-b.keys()):breaking.append({"kind":"removed-function","name":name})
    for name in sorted(b.keys()-a.keys()):additions.append({"kind":"added-function","name":name})
    for name in sorted(a.keys()&b.keys()):
        x={tuple(s["type_args"]):s for s in a[name]["instances"]}
        y={tuple(s["type_args"]):s for s in b[name]["instances"]}
        for args in sorted(x.keys()-y.keys()):
            breaking.append({"kind":"removed-specialization","name":name,"type_args":list(args)})
        for args in sorted(y.keys()-x.keys()):
            additions.append({"kind":"added-specialization","name":name,"type_args":list(args)})
        for args in sorted(x.keys()&y.keys()):
            if x[args]!=y[args]:
                breaking.append({"kind":"changed-signature","name":name,"type_args":list(args),
                                 "old":x[args],"new":y[args]})
        if a[name]["generic_domains"]!=b[name]["generic_domains"]:
            review.append({"kind":"generic-domain-changed","name":name,
                           "old":a[name]["generic_domains"],"new":b[name]["generic_domains"]})
    a={t["id"]:t for t in left["types"]};b={t["id"]:t for t in right["types"]}
    for identity in sorted(a.keys()-b.keys()):breaking.append({"kind":"removed-type","id":identity})
    for identity in sorted(b.keys()-a.keys()):additions.append({"kind":"added-type","id":identity})
    for identity in sorted(a.keys()&b.keys()):
        if a[identity]!=b[identity]:
            breaking.append({"kind":"changed-nominal-type","id":identity,"old":a[identity],"new":b[identity]})
    a=left.get("traits",{});b=right.get("traits",{})
    for name in sorted(a.keys()-b.keys()):breaking.append({"kind":"removed-trait","name":name})
    for name in sorted(b.keys()-a.keys()):additions.append({"kind":"added-trait","name":name})
    for name in sorted(a.keys()&b.keys()):
        m=a[name]["methods"];n=b[name]["methods"]
        for method in sorted(m.keys()-n.keys()):
            breaking.append({"kind":"removed-trait-method","name":name,"method":method})
        for method in sorted(n.keys()-m.keys()):
            additions.append({"kind":"added-trait-method","name":name,"method":method})
        for method in sorted(m.keys()&n.keys()):
            if m[method]!=n[method]:
                breaking.append({"kind":"changed-trait-result","name":name,"method":method,
                                 "old":m[method],"new":n[method]})
        x=a[name]["implementations"];y=b[name]["implementations"]
        for ty in sorted(x.keys()-y.keys()):
            breaking.append({"kind":"removed-trait-type","name":name,"type":ty})
        # Additional types force downstream generic bodies to be checked again.
        for ty in sorted(y.keys()-x.keys()):
            review.append({"kind":"added-trait-type","name":name,"type":ty})
        for ty in sorted(x.keys()&y.keys()):
            for method in sorted(m.keys()&n.keys()):
                if x[ty][method]!=y[ty][method]:
                    review.append({"kind":"changed-trait-binding","name":name,"type":ty,
                                   "method":method,"old":x[ty][method],"new":y[ty][method]})
    for field in ("declared","required"):
        x=set(left["capabilities"][field]);y=set(right["capabilities"][field])
        if y-x:breaking.append({"kind":"capability-broadened","contract":field,"capabilities":sorted(y-x)})
        if x-y:review.append({"kind":"capability-narrowed","contract":field,"capabilities":sorted(x-y)})
    a={d["slot"]:d for d in old["dependencies"]};b={d["slot"]:d for d in new["dependencies"]}
    for slot in sorted(a.keys()|b.keys()):
        if a.get(slot)!=b.get(slot):review.append({"kind":"dependency-changed","slot":slot,"old":a.get(slot),"new":b.get(slot)})
    if breaking:status="breaking"
    elif additions:status="compatible-additions"
    elif old["interface_sha256"]==new["interface_sha256"]:status="interface-unchanged"
    else:status="compatible-with-review"
    def summary(item):
        return {k:item[k] for k in ("package_version","archive_sha256","graph_sha256","interface_sha256")}
    return bounded_report({"format":FORMAT,"kind":KIND,"package":old["package"],"classification":status,
        "old":summary(old),"new":summary(new),"breaking":breaking,"additions":additions,"review":review,
        "scope":"source-interface-only; not behavioral, binary ABI, trust or production compatibility"})

def cli(args):
    if args.action=="interface":
        print(canonical(inspect(args.archive,args.dependency)).decode("ascii"),end="")
        return 0
    result=compare(inspect(args.old,args.old_dependency),inspect(args.new,args.new_dependency))
    print(canonical(result).decode("ascii"),end="")
    return 3 if result["breaking"] else 0
