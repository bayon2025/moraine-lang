"""Edit exact offline dependencies without executing package code or granting permissions."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from moraine_archive import (install, pack, populate, project_config, read_archive, verify_tree)
from moraine_packages import (NAME, VERSION, MAX_LOCK, MAX_MANIFEST, require,
                              resolve_project, safe_read, valid_config, version_tuple)

CLI = Path(__file__).resolve().with_name("moraine.py")


def cli(*args):
    result = subprocess.run([sys.executable, "-E","-s","-S","-B","-X","pycache_prefix=/dev/null", str(CLI), *map(str, args)],
                            capture_output=True, text=True, timeout=90)
    require(result.returncode == 0, result.stderr.strip() or "project check failed")


def search(args):
    if args.cache:
        from moraine_resolve import directory, load_cache, Resolver
        index = Resolver(load_cache(directory(args.cache), trust=args.trust)).index
        rows = [(name, item[0]["package_version"]) for name in sorted(index) for item in index[name]]
        origin = "signed" if args.trust else "local"
    else:
        require(not args.trust, "--trust requires --cache")
        from tools.quickstart import catalog
        rows = sorted(catalog())
        origin = "sdk"
    matches = [{"name": name, "version": version, "source": origin}
               for name, version in rows if args.query.casefold() in name.casefold()]
    if args.json:
        print(json.dumps(matches, ensure_ascii=False))
    else:
        for item in matches:
            print(f"{item['name']}@{item['version']}  [{origin}]")


def publish_package(args, root, config):
    from moraine_resolve import cache_add, checked_merge, directory, entry, load_cache, Resolver, simple_tree
    valid_config(config, dependent=True)
    cache = args.cache.resolve()
    require(cache.parent.is_dir(), "cache parent directory must exist")
    require(root != cache and root not in cache.parents, "keep cache outside the package project")
    with tempfile.TemporaryDirectory(prefix="moraine-publish-") as tmp:
        stage = Path(tmp)
        from moraine_frontends import FRONTENDS, load
        for name, suffix in FRONTENDS.items():
            source = Path(config["entry"]).with_suffix(suffix)
            if not os.path.lexists(root/source):
                continue
            require(not config.get("dependencies"), "frontend library modules must be standalone")
            lower = getattr(load(name), "library_source", None)
            require(lower, "this frontend does not support library publication")
            native = lower(safe_read(root, source, 65536))
            if os.path.lexists(root/config["entry"]):
                require(safe_read(root, config["entry"], len(native)) == native,
                        "generated entry differs from frontend source; refresh it before publication")
            root = stage/"module"
            target = root/config["entry"]
            target.parent.mkdir(parents=True)
            target.write_bytes(native)
            (root/"moraine.json").write_text(json.dumps(config), encoding="utf-8")
            break
        archive = stage/"package.morpkg"
        package, sha = pack(root, archive)
        existing = load_cache(directory(args.cache)) if os.path.lexists(args.cache) else {}
        value = entry(archive)
        resolver = Resolver(checked_merge(existing, {sha: value}))
        tree = resolver.build(value)
        # Compile the exact packed files and pinned dependencies, even if the
        # author edits the original project while publication is in progress.
        checked = stage/"checked"
        populate(checked, simple_tree(tree))
        cli("project", "check", "--project", checked)
        if not args.dry_run:
            cache_add(args.cache, [archive])
        print(("Preview" if args.dry_run else "Local cache") +
              f": {package['name']}@{package['package_version']}  sha256={sha}")


def archives(args, work):
    if args.package.endswith(".morpkg"):
        require(not args.cache, "use a package name with --cache")
        paths = [Path(args.package), *args.dependency]
        return read_archive(paths[0])[0], paths
    require(not args.dependency, "--dependency requires a .morpkg file")
    name, sep, version = args.package.partition("@")
    require(NAME.fullmatch(name) and (not sep or VERSION.fullmatch(version)), "expected name or name@x.y.z")
    if args.cache:
        from moraine_resolve import directory, load_cache, Resolver
        cache = directory(args.cache)
        require(not (cache/"index.json").exists(), "signed caches require package resolve --trust")
        resolver = Resolver(load_cache(cache))
        choices = resolver.index.get(name, [])
        if sep:
            choices = resolver.candidates(name, version)
        require(choices, "no matching cached package: " + args.package)
        tree = resolver.build(choices[0])
        paths = []
        for checksum in resolver.identities([tree]).values():
            path = work / (checksum + ".morpkg")
            path.write_bytes(resolver.cache[checksum][5])
            paths.append(path)
        return tree[0], paths
    target = work / "archives"
    cli("quickstart", "export", name, target)
    config = read_archive(target / (name + ".morpkg"))[0]
    require(not sep or config["package_version"] == version, "SDK package version mismatch")
    return config, sorted(target.glob("*.morpkg"))


def snapshot_tree(graph, package):
    require(package.content_digest, "only archive-installed packages can be edited")
    files = {p.relative_to(package.root).as_posix(): graph.read_source(p)
             for p in graph.source_hashes if graph.root_for(p) == package.root}
    children = [(child.root.relative_to(package.root).as_posix(), snapshot_tree(graph, child))
                for child in package.dependencies.values()]
    pins = {alias: child.digest for alias, child in package.dependencies.items()}
    return package.config, files, package.content_digest, children, pins, package.digest


def describe(alias, package, config):
    caps = set()
    children = set()
    undeclared = set()
    def collect(pkg):
        if "capabilities" not in pkg.config:
            undeclared.add(pkg.config["name"])
        caps.update(pkg.config.get("capabilities", []))
        for child in pkg.dependencies.values():
            children.add(child.config["name"] + "@" + child.config["package_version"])
            collect(child)
    collect(package)
    missing = sorted(caps - set(config.get("capabilities", [])))
    print(f"{alias} -> {package.config['name']}@{package.config['package_version']}")
    if children:
        print("  dependencies: " + ", ".join(sorted(children)))
    if undeclared:
        print("  no capability declaration: " + ", ".join(sorted(undeclared)))
    if missing:
        print("  declared by packages, not granted by project: " + ", ".join(missing))


def apply_edit(root, stage, relative, action, backup):
    """Rollback ordinary failures. Preserve backups if a rollback itself fails."""
    vendor = root / "vendor"
    created = not vendor.exists()
    if created:
        vendor.mkdir(mode=0o700)
    undo = []
    try:
        def move(src, dst):
            os.replace(src, dst)
            undo.append((dst, src))
        if action in ("remove", "update"):
            move(root/relative, backup/"removed")
        if action in ("add", "update"):
            require(not (root/relative).exists() and not (root/relative).is_symlink(),
                    "destination already exists")
            move(stage/relative, root/relative)
        for filename in ("moraine.json", "moraine.lock"):
            move(root/filename, backup/filename)
            move(stage/filename, root/filename)
    except BaseException:
        for src, dst in reversed(undo):
            os.replace(src, dst)
        if created:
            vendor.rmdir()
        raise


def signed_edit(args, root, config, work):
    """Change one direct signed dependency while preserving unrelated pins."""
    from moraine_resolve import (Resolver, directory, load_cache, verify_managed,
                                 managed_source, source_for_trust, resolve)
    require(args.cache and args.trust and not args.dependency,
            "signed package edit requires --cache and --trust, without archive dependencies")
    require("capabilities" in config,"declare project capabilities explicitly before editing packages")
    graph=resolve_project(root/"moraine.json",config,locked=True)
    source=source_for_trust(args.trust)
    cache=load_cache(directory(args.cache),trust=args.trust)
    resolver=Resolver(cache)
    require(source==source_for_trust(args.trust),"trust changed during verification")
    updated=dict(config);deps=updated["dependencies"]=dict(config.get("dependencies",{}))
    remove=args.action=="remove"
    target=args.alias if remove else args.package
    name,sep,version=target.partition("@")
    require(NAME.fullmatch(name) and (not sep or (not remove and VERSION.fullmatch(version))),"expected name or name@x.y.z")
    alias=(args.alias or name) if args.action=="add" else name
    if args.action=="add":
        relative="vendor/"+name
        require(alias not in deps and all(d["path"]!=relative for d in deps.values()),
                "dependency alias or path already declared")
    else:
        require(alias in deps,"unknown dependency: "+alias)
        relative=deps[alias]["path"]
        child=graph.project.dependencies[alias]
        name=child.config["name"]
    if remove:
        del deps[alias]
        if not deps:del updated["dependencies"]
    else:
        choices=resolver.candidates(name,version) if sep else resolver.index.get(name,[])
        require(choices,"no matching signed package: "+target)
        selected=choices[0][0]["package_version"]
        if args.action=="update":
            require(version_tuple(selected)>=version_tuple(child.config["package_version"]),"update cannot downgrade "+alias)
        deps[alias]={"path":relative,"version":selected}
    valid_config(updated)
    vendor=root/"vendor"
    require(not vendor.is_symlink() and (not vendor.exists() or vendor.is_dir()),"invalid vendor directory")
    old=None
    if vendor.exists() and any(vendor.iterdir()):
        old=verify_managed(vendor,cache,resolver)
        require(managed_source(old["packages"])==source,"signed package edit requires same verified repository; no local or different-trust migration")
    else:
        require(not config.get("dependencies"),"existing dependencies require a verified managed snapshot")
    originals={name:safe_read(root,name,limit) for name,limit in
               (("moraine.json",MAX_MANIFEST),("moraine.lock",MAX_LOCK))}
    stage=work/"project";stage.mkdir(mode=0o700)
    (stage/"moraine.json").write_text(json.dumps(updated,indent=2,ensure_ascii=False)+"\n")
    (stage/"moraine.lock").write_bytes(originals["moraine.lock"])
    for path in graph.source_hashes:
        if graph.root_for(path)==root:
            target=stage/path.relative_to(root);target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(graph.read_source(path))
    if deps:
        result=resolve(stage,args.cache,True,args.trust)
        require(managed_source(result["packages"])==source,"repository provenance changed")
    else:
        (stage/"vendor").mkdir()
        result={"packages":[]}
    if old:
        current={row["path"]:row for row in result["packages"]}
        for row in old["packages"]:
            if args.action!="add" and (row["path"]==relative or row["path"].startswith(relative+"/")):
                continue
            require(current.get(row["path"])==row,"edit would change an unrelated dependency")
    cli("project","lock","--project",stage)
    checked=resolve_project(stage/"moraine.json",updated,locked=True)
    # Native entry must still compile and new imports require explicit project capabilities.
    cli("project","check","--project",stage,"--locked")
    if args.action!="add":
        from moraine_frontends import FRONTENDS
        for frontend,suffix in FRONTENDS.items():
            entry_path=Path(config["entry"]).with_suffix(suffix)
            if os.path.lexists(root/entry_path):
                (stage/entry_path).write_bytes(safe_read(root,entry_path,65536))
                cli(frontend,"diagnose","--project",stage,"--locked",stage/entry_path)
    if not remove:describe(alias,checked.project.dependencies[alias],updated)
    if args.dry_run:
        print("Preview only, no project changes: signed "+args.action)
        return
    resolve_project(root/"moraine.json",config,locked=True)
    for filename,raw in originals.items():
        require(safe_read(root,filename,MAX_LOCK)==raw,"project changed during signed edit")
    latest=load_cache(directory(args.cache),trust=args.trust)
    require(source_for_trust(args.trust)==source,"trust changed during signed edit")
    latest_resolver=Resolver(latest)
    require(not deps or verify_managed(stage/"vendor",latest,latest_resolver)["packages"]==result["packages"],
            "signed cache changed during edit")
    if old:
        require(verify_managed(vendor,latest,latest_resolver)==old,"vendor changed during signed edit")
    else:
        require(not vendor.exists() or (vendor.is_dir() and not any(vendor.iterdir())),"vendor changed")
    backup=Path(tempfile.mkdtemp(dir=root,prefix=".moraine-backup-"))
    undo=[]
    try:
        def move(src,dst):
            os.replace(src,dst);undo.append((dst,src))
        if vendor.exists():move(vendor,backup/"vendor")
        move(stage/"vendor",vendor)
        for filename in ("moraine.json","moraine.lock"):
            move(root/filename,backup/filename)
            move(stage/filename,root/filename)
    except BaseException:
        try:
            for src,dst in reversed(undo):os.replace(src,dst)
        finally:
            if any(backup.iterdir()):print("Recovery files retained at "+str(backup),file=sys.stderr)
            else:backup.rmdir()
        raise
    shutil.rmtree(backup)
    print(("Removed: " if remove else "Import: pkg:")+alias)


def edit(args, root, config, work):
    require("capabilities" in config, "declare project capabilities explicitly before editing packages")
    graph = resolve_project(root/"moraine.json", config, locked=True)
    vendor = root/"vendor"
    require(not vendor.is_symlink() and (not vendor.exists() or vendor.is_dir()), "invalid vendor directory")
    require(not (vendor/".moraine-resolution.json").exists(), "managed snapshots use package resolve")
    originals = {name: safe_read(root, name, limit) for name, limit in
                 (("moraine.json", MAX_MANIFEST), ("moraine.lock", MAX_LOCK))}
    updated = dict(config)
    deps = updated["dependencies"] = dict(config.get("dependencies", {}))
    adding = args.action == "add"
    updating = args.action == "update"
    if updating:
        alias, sep, version = args.package.partition("@")
        require(alias in deps, "unknown dependency: " + alias)
        require(not sep or VERSION.fullmatch(version), "expected alias or alias@x.y.z")
        old = graph.project.dependencies[alias]
        relative = deps[alias]["path"]
        args.package = old.config["name"] + sep + version
        package, paths = archives(args, work)
        before, after = old.config["package_version"], package["package_version"]
        require(version_tuple(after) >= version_tuple(before), "update cannot downgrade " + alias)
        deps[alias] = {"path": relative, "version": after}
    elif adding:
        package, paths = archives(args, work)
        alias = args.alias or package["name"]
        require(alias not in deps, "alias already declared: " + alias)
        relative = "vendor/" + package["name"]
        require(not (root/relative).exists() and not (root/relative).is_symlink(),
                "package destination already exists: " + relative)
        deps[alias] = {"path": relative, "version": package["package_version"]}
    else:
        alias = args.alias
        require(alias in deps, "unknown dependency: " + alias)
        relative = deps.pop(alias)["path"]
        if not deps:
            del updated["dependencies"]
    valid_config(updated)
    stage = work/"project"
    stage.mkdir(mode=0o700)
    (stage/"moraine.json").write_text(json.dumps(updated, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
    for path in graph.source_hashes:
        if graph.root_for(path) == root:
            target = stage/path.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(graph.read_source(path))
    (stage/"vendor").mkdir()
    for key, child in graph.project.dependencies.items():
        tree = snapshot_tree(graph, child)
        if not adding and key == alias:
            verify_tree(child.root, tree)
        else:
            populate(stage/child.root.relative_to(root), tree)
    if adding or updating:
        install(stage, alias, paths)
    cli("project", "lock", "--project", stage)
    checked = resolve_project(stage/"moraine.json", updated, locked=True)
    if not adding:
        from moraine_frontends import FRONTENDS
        for name, suffix in FRONTENDS.items():
            source = Path(config["entry"]).with_suffix(suffix)
            if (root/source).exists() or (root/source).is_symlink():
                (stage/source).write_bytes(safe_read(root, source, 65536))
                cli(name, "diagnose", "--project", stage, "--locked", stage/source)
    resolve_project(root/"moraine.json", config, locked=True)
    for filename, raw in originals.items():
        require(safe_read(root, filename, MAX_LOCK) == raw, "project changed during package edit")
    if not adding:
        child = graph.project.dependencies[alias]
        verify_tree(child.root, snapshot_tree(graph, child))
    if updating:
        candidate = checked.project.dependencies[alias]
        if before == after:
            require(old.digest == candidate.digest, "same-version package content conflict")
            print(f"Already current: {alias} -> {after}")
            return
        print(f"{alias}: {before} -> {after}")
    if args.dry_run:
        print("Preview only, no project changes: " + args.action)
        describe(alias, (checked if adding or updating else graph).project.dependencies[alias], config)
        return
    backup = Path(tempfile.mkdtemp(dir=root, prefix=".moraine-backup-"))
    try:
        apply_edit(root, stage, relative, args.action, backup)
    except BaseException:
        if any(backup.iterdir()):
            print("Recovery files retained at " + str(backup), file=sys.stderr)
        else:
            backup.rmdir()
        raise
    shutil.rmtree(backup)
    if adding or updating:
        describe(alias, checked.project.dependencies[alias], updated)
        print("Import: pkg:" + alias)
    else:
        print("Removed: " + alias)


def main(argv):
    parser = argparse.ArgumentParser(prog="moraine", description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    add = sub.add_parser("add", help="add an SDK package, local archive or cached package")
    add.add_argument("package", help="name[@version] or path.morpkg")
    add.add_argument("--alias")
    add.add_argument("--dependency", type=Path, action="append", default=[])
    add.add_argument("--cache", type=Path)
    add.add_argument("--trust", type=Path, help="verify signed cache, retain repository provenance")
    update = sub.add_parser("update", help="upgrade a direct dependency by alias, preserving its import")
    update.add_argument("package", help="alias or alias@x.y.z")
    update.add_argument("--cache", type=Path)
    update.set_defaults(dependency=[])
    find = sub.add_parser("search", help="search bundled or cached packages")
    find.add_argument("query", nargs="?", default="")
    find.add_argument("--cache", type=Path)
    find.add_argument("--trust", type=Path)
    find.add_argument("--json", action="store_true")
    publish = sub.add_parser("publish", help="check and pack a project into an explicit local cache")
    publish.add_argument("--cache", type=Path, required=True)
    remove = sub.add_parser("remove")
    remove.add_argument("alias")
    for cmd in (add, update, remove, publish):
        cmd.add_argument("--dry-run", action="store_true", help="validate and preview without publishing changes")
    listing = sub.add_parser("list")
    for cmd in (add, update, remove, listing, publish):
        cmd.add_argument("--project", type=Path, default=Path("."))
    for command in (update, remove):
        command.add_argument("--trust", type=Path)
        command.add_argument("--online", action="store_true")
        command.set_defaults(bundled=False,dependency=[])
    remove.add_argument("--cache", type=Path)
    for command in (find, add):
        sources = command.add_mutually_exclusive_group()
        sources.add_argument("--online", action="store_true", help="sync signed channel before use")
        sources.add_argument("--bundled", action="store_true", help="use bundled SDK examples")
    args = parser.parse_args(argv)
    try:
        if args.action in ("search", "add"):
            from moraine_online import defaults
            defaults(args)
        if args.action == "search":
            search(args)
            return 0
        require(not args.project.is_symlink(), "linked project root")
        root, config = project_config(args.project)
        if args.action in ("update","remove"):
            if args.online or os.path.lexists(root/"vendor/.moraine-resolution.json"):
                from moraine_online import defaults
                defaults(args)
            require(not args.trust or args.cache, "--trust requires a verified cache")
        if args.action == "publish":
            publish_package(args, root, config)
            return 0
        if args.action == "list":
            graph = resolve_project(root/"moraine.json", config, locked=True)
            print(config["name"] + " (locked)")
            for alias, package in graph.project.dependencies.items():
                describe(alias, package, config)
            return 0
        lock = root/".moraine-resolve-lock"
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
            lock.mkdir()
            try:
                with tempfile.TemporaryDirectory(dir=root, prefix=".moraine-edit-") as work:
                    if getattr(args,"trust",None):
                        signed_edit(args,root,config,Path(work))
                    else:
                        edit(args, root, config, Path(work))
            finally:
                lock.rmdir()
        finally:
            os.close(directory)
        return 0
    except (ValueError, OSError, ImportError, SyntaxError, RecursionError, subprocess.TimeoutExpired) as exc:
        print("moraine " + args.action + ": " + str(exc), file=sys.stderr)
        return 1
