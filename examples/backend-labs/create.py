"""Create either independent Chinese backend lab from the installed SDK."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

LABS=Path(__file__).resolve().parent
SDK=LABS.parents[1]
CLI=SDK/"moraine"
SCAFFOLD=SDK/"examples/web/admin/moraine.json"

def create(lab,target,workers=2):
    if type(workers) is not int or not 1<=workers<=8:raise ValueError("workers must be 1–8")
    target=target.absolute()
    if target.exists() or target.is_symlink():
        raise ValueError("target must not exist")
    parent=target.parent.resolve(strict=True)
    target=parent/target.name
    models=json.loads((LABS/(lab+".json")).read_text())
    manifest=json.loads(SCAFFOLD.read_text())
    manifest["name"]=lab
    manifest["dependencies"]["orm"]["version"]=models["version"]
    tables=[m["table"] for m in models["models"]]
    with tempfile.TemporaryDirectory(prefix=".moraine-lab-",dir=parent) as directory:
        work=Path(directory);project=work/"project";project.mkdir(mode=0o700)
        def cli(*args):
            result=subprocess.run([CLI,*args],cwd=project,check=True,capture_output=True,timeout=120)
            return result.stdout
        (project/"moraine.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n")
        shutil.copyfile(LABS/(lab+".json"),project/"models.json")
        (project/"routes.json").write_text("[]\n")
        # Install independently generated, exact packages; no modification of SDK.
        cli("quickstart","export","web",work/"web")
        cli("orm","generate","models.json","-o",work/"models")
        cli("package","install","--alias","web",work/"web/web.morpkg")
        cli("package","install","--alias","orm",work/"models/orm.morpkg")
        shutil.copyfile(work/"models/schema.sql",project/"schema.sql")
        scaffold=(LABS/"service.zh").read_text()
        for marker,replacement in [("__BUSINESS_ROUTES__",(LABS/(lab+".zh")).read_text()),
                                   ("__FIRST_TABLE__",tables[0]),("__SECOND_TABLE__",tables[1]),("__WORKERS__",str(workers))]:
            if scaffold.count(marker)!=1:raise ValueError("lab scaffold marker mismatch")
            scaffold=scaffold.replace(marker,replacement)
        (project/"main.zh").write_text(scaffold)
        # An explicitly initial, source-only empty entry lets routes --write
        # diagnose the generated overlay against the installed dependency lock.
        (project/"main.mor").write_text("export fn main()->i32{return 0;}\n")
        cli("project","lock")
        cli("web","routes","--write")
        cli("zh","prepare","--project",".","--locked","main.zh")
        cli("web","routes","--check")
        cli("project","check","--locked")
        target.mkdir(mode=0o700)
        try:os.replace(project,target)
        except BaseException:
            target.rmdir();raise
    print("Ready: "+str(target))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab",choices=("tickets","budget"))
    parser.add_argument("target",type=Path)
    parser.add_argument("--workers",type=int,default=2,help="maximum admitted isolated business workers (1–8, default 2)")
    args=parser.parse_args()
    try:create(args.lab,args.target,args.workers)
    except (ValueError,OSError,subprocess.SubprocessError) as exc:
        if isinstance(exc,subprocess.CalledProcessError):
            print(exc.stderr.decode(errors="replace"),file=sys.stderr)
        else:print(str(exc),file=sys.stderr)
        return 1
    return 0

if __name__=="__main__":
    raise SystemExit(main())
