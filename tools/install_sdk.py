"""Install the bundled Moraine SDK into a new user-owned directory."""
import argparse
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import zipfile

from moraine_release import MAX_GZIP, normalized_mode, verified_payload


def install(destination, managed=None):
    with zipfile.ZipFile(sys.argv[0]) as bundle:
        with bundle.open("sdk.tar.gz") as archive:
            data = archive.read(MAX_GZIP + 1)
    if managed is not None:
        from moraine_sdk import offline
        return offline(managed,data)
    summary, files = verified_payload(data)
    version = summary["version"]
    target = destination or Path.home() / ".local/share/moraine" / version
    target = target.expanduser().absolute()
    if target.exists() or target.is_symlink():
        raise ValueError(f"destination already exists: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".moraine-install-") as work:
        stage = Path(work) / "sdk"
        stage.mkdir(mode=0o700)
        for name, content in files.items():
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            path.chmod(normalized_mode(name))
        # Test actual linking and execution before exposing this version on PATH.
        probe = subprocess.run([stage / "moraine", "zh", "run", stage / "examples/chinese/sum.zh"],
                               cwd=work, capture_output=True, timeout=90)
        if probe.returncode or probe.stdout.strip() != b"55":
            raise ValueError("SDK native self-test failed. Check Python and Clang.\n" +
                             probe.stderr.decode(errors="replace"))
        target.mkdir(mode=0o700)
        try:
            os.replace(stage, target)
        except OSError:
            target.rmdir()
            raise
    print(f"Moraine {version} installed in {target}")
    print('export PATH=' + shlex.quote(str(target)) + ':"$PATH"')
    print("moraine new hello --zh")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--managed", type=Path, nargs="?", const=Path.home()/".local/share/moraine/offline",
                       help="install under a version manager root (default ~/.local/share/moraine/offline)")
    group.add_argument("--prefix", type=Path, help="new SDK directory (default ~/.local/share/moraine/VERSION)")
    args = parser.parse_args()
    try:
        install(args.prefix,args.managed)
    except (ValueError, OSError, zipfile.BadZipFile, KeyError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"moraine installer: {exc}\n")


if __name__ == "__main__":
    main()
