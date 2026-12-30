"""Check source release inventory against Git without changing the worktree or index."""
import argparse
import pathlib
import subprocess
import sys

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import moraine_release as release

# These are repository-only files, not distributed SDK inputs.
REPO_ONLY={'tools/portable.sh','tools/portable_macos.py','tools/portable-path.sh','tools/install-intel.sh','.gitattributes','.gitignore','.github/workflows/ci.yml','.github/workflows/release-artifacts.yml'}

# The Workshop profile is generated separately from the signed default Web package.
REPO_ONLY.update({
    'examples/web/response/README.md', 'examples/web/response/profile.cjs',
    'examples/web/response/response.mor.in', 'examples/web/response/responses.json',
    'examples/web/response/setup.cjs', 'tests/test_web_response.py', 'tests/web_response.test.cjs',
})

def git_paths(root,*args):
    return set(subprocess.check_output(['git','-C',str(root),'ls-files','-z',*args]).decode('utf-8').split('\0'))-{''}

def inspect(root,tracked_only):
    root=pathlib.Path(root).resolve(strict=True)
    required=release.REQUIRED|REPO_ONLY|{p for p in release.OPTIONAL if (root/p).exists()}
    tracked=git_paths(root)
    eligible=tracked if tracked_only else tracked|git_paths(root,'--others','--exclude-standard')
    absent=sorted(required-eligible)
    invalid=[]
    for path in sorted(required):
        try:release.read_file(root,path,release.MAX_FILE)
        except (OSError,ValueError):invalid.append(path)
    return required,absent,invalid

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--tracked',action='store_true')
    modes.add_argument('--eligible',action='store_true')
    parser.add_argument('--root',type=pathlib.Path,default=ROOT)
    args=parser.parse_args(argv)
    try:
        required,absent,invalid=inspect(args.root,args.tracked)
        for path in absent:print('not '+('tracked' if args.tracked else 'Git eligible')+': '+path,file=sys.stderr)
        for path in invalid:print('missing or invalid source: '+path,file=sys.stderr)
        # A clean release checkout must not accidentally track private or generated extras.
        unexpected=sorted(git_paths(args.root)-required) if args.tracked else []
        for path in unexpected:print('tracked path outside release allowlist: '+path,file=sys.stderr)
        if absent or invalid or unexpected:return 1
        print(f'Release preflight: {len(required)} repository inputs '+('tracked' if args.tracked else 'tracked or eligible')+'; no index changes')
        return 0
    except (OSError,ValueError,subprocess.CalledProcessError) as error:
        print('release preflight: '+str(error),file=sys.stderr)
        return 1
if __name__=='__main__':raise SystemExit(main())
