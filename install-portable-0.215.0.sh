#!/bin/sh
# Moraine portable developer preview: Intel macOS 13+; fixed publisher-verified inputs.
set -eu
umask 077
PATH=/usr/bin:/bin:/usr/sbin:/sbin
export PATH
site='https://bayon2025.github.io/moraine-lang'
version='0.215.0'
archive="moraine-0.161.0-darwin-x86_64-portable.tar.gz"
archive_sha='4a24f6966f98f86bda7d67f92fc32b33be97b8d7622ed9a84c8d97b2ac08b061'
bootstrap_sha='0246e42793187b38d016e0fcf02fff5ada295f8120e22765693bdefca2c69915'
publisher_fp='6bc91c2a0a6e3f4fad95b88240bb59997509e26e2b07f4315b21cea31cd83de5'
local_source=''
die() { printf '%s\n' "Moraine: $*" >&2; exit 1; }
if [ "$#" -ne 0 ]; then
 [ "$#" -eq 2 ] && [ "$1" = '--local-directory' ] || die 'usage: install-portable-intel.sh [--local-directory /absolute/path]'
 case "$2" in /*) local_source=$2;; *) die 'local directory must be absolute';; esac
 [ -d "$local_source" ] || die 'local directory not found'
fi
[ "$(uname -s)-$(uname -m)" = 'Darwin-x86_64' ] || die 'This portable preview is for Intel Mac only; use the source SDK on other supported platforms.'
major=$(sw_vers -productVersion | awk -F. '{print $1}')
[ "$major" -ge 13 ] || die 'macOS 13 or later is required.'
case "${HOME-}" in /*) ;; *) die 'HOME must be an absolute path';; esac
root="$HOME/.local/share/moraine/portable"
dest="$root/$version"
mkdir -p "$root"
[ ! -L "$root" ] || die 'portable root must not be a symlink'
if [ -e "$dest" ] || [ -L "$dest" ]; then
 printf 'Moraine: a portable directory already exists: %s\nNo files were overwritten. Run its bin/moraine versions --verify or choose a clean HOME.\n' "$dest/sdk" >&2
 exit 1
fi
work=$(mktemp -d "$root/.stage.XXXXXXXX")
cleanup() { rm -rf "$work"; }
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
fetch() {
  if [ -n "$local_source" ]; then
    [ -f "$local_source/$1" ] || die "missing file: $1"
    cp "$local_source/$1" "$work/$1"
  else
    curl -qfS --proto '=https' --tlsv1.2 --max-time 600 --max-filesize 100000000 "$site/$1" -o "$work/$1"
  fi
}
check_sha() {
 actual=$(shasum -a 256 "$work/$1" | awk '{print $1}')
 [ "$actual" = "$2" ] || die "SHA-256 mismatch: $1"
}
printf '%s\n' '[1/4] 获取并核验独立工具链（约 75 MB）'
fetch "$archive"
[ "$(wc -c < "$work/$archive" | tr -d '[:space:]')" = '73637275' ] || die 'portable archive size mismatch'
check_sha "$archive" "$archive_sha"
fetch "$archive.sig"
[ "$(wc -c < "$work/$archive.sig" | tr -d '[:space:]')" = 64 ] || die 'invalid signature length'
tar -xzf "$work/$archive" -C "$work"
base="$work/moraine-0.161.0"
[ -d "$base" ] || die 'missing verified archive root'
# Only now execute the digest-pinned bundled tools. No external developer tools.
fp=$("$base/engine/bin/openssl" pkey -pubin -in "$base/trust/sdk.pem" -outform DER | shasum -a 256 | awk '{print $1}')
[ "$fp" = "$publisher_fp" ] || die 'publisher fingerprint mismatch'
"$base/engine/bin/openssl" pkeyutl -verify -rawin -pubin -inkey "$base/trust/sdk.pem" -in "$work/$archive" -sigfile "$work/$archive.sig"
"$base/python/bin/python3.12" -I -S -B - "$base" <<'PY'
import pathlib,hashlib,json,sys
root=pathlib.Path(sys.argv[1]);m=json.loads((root/'MANIFEST.json').read_text())
assert m['format']==1
seen=set()
for entry in m['entries']:
 p=root/entry['path'];assert p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root.resolve()),p
 assert p.stat().st_size==entry['size'],p
 with p.open('rb') as f: assert hashlib.file_digest(f,'sha256').hexdigest()==entry['sha256'],p
 assert entry['path'] not in seen;seen.add(entry['path'])
actual={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}-{'MANIFEST.json'}
assert actual==seen
assert not any(p.is_symlink() for p in root.rglob('*'))
print('Portable file manifest verified:',len(seen))
PY
printf '%s\n' '[2/4] 获取已固定摘要的官方 SDK 安装器'
fetch install-0.215.0.pyz
check_sha install-0.215.0.pyz "$bootstrap_sha"
export PATH="$base/engine/bin:/usr/bin:/bin:/usr/sbin:/sbin"
unset SDKROOT ZIG_LIB_DIR ZIG_LIBC MORAINE_LLVM_LIBRARY MORAINE_TEST_CA PYTHONHOME PYTHONPATH PYTHONSTARTUP PYTHONPYCACHEPREFIX
if [ -r /etc/ssl/cert.pem ]; then export SSL_CERT_FILE=/etc/ssl/cert.pem; fi
printf '%s\n' '[3/4] 安装签名 SDK、中文前端和扩展仓库'
"$base/python/bin/python3.12" -I -S -B -X pycache_prefix=/dev/null "$work/install-0.215.0.pyz" --root "$base/managed"
cat > "$base/bin/moraine" <<'LAUNCH'
#!/bin/sh
set -eu
base=$(CDPATH= cd -P "${0%/*}/.." && pwd)
export PATH="$base/engine/bin${PATH:+:$PATH}"
if [ -r /etc/ssl/cert.pem ]; then export SSL_CERT_FILE=/etc/ssl/cert.pem; fi
unset SDKROOT ZIG_LIB_DIR ZIG_LIBC MORAINE_LLVM_LIBRARY
exec "$base/python/bin/python3.12" -E -s -S -B -X pycache_prefix=/dev/null "$base/managed/current/moraine.py" "$@"
LAUNCH
chmod 700 "$base/bin/moraine"
"$base/bin/moraine" versions --verify
[ "$("$base/bin/moraine" --version)" = 'Moraine 0.215.0' ] || die 'installed version differs'
# Only after signed native self-test and receipt verification, publish without replacing old directories.
printf '%s\n' '[4/4] 安装完成，正在写入私有工具链目录'
mkdir "$dest" || die 'another installation created the target'
if ! mv "$base" "$dest/sdk"; then rmdir "$dest" 2>/dev/null || true; die 'cannot activate portable toolchain'; fi
"$dest/sdk/bin/moraine" versions --verify
printf '\nMoraine %s 独立安装完成（Intel Mac）。\n' "$version"
printf '当前终端执行：\nexport PATH="$HOME/.local/share/moraine/portable/%s/sdk/bin:$PATH"\n' "$version"
printf 'moraine --version\nmoraine new hello --zh\ncd hello && moraine run\n'
