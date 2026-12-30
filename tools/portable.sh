#!/bin/sh
# Use independently authenticated digests for both bootstrap inputs.
set -eu
umask 077
[ "$#" = 4 ] || exit 2
url=$1
version=$2
case "$url" in https://*) ;; *) exit 2 ;; esac
case "$version" in ''|*[!0-9.]*|.*) exit 2 ;; esac
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) host=darwin-arm64 ;;
  Darwin-x86_64) host=darwin-x86_64 ;;
  Linux-x86_64) host=linux-x86_64 ;;
  *) exit 2 ;;
esac
root=$HOME/.local/share/moraine/portable
mkdir -p "$root"
work=$(mktemp -d "$root/.stage.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
fetch() {
  curl -qfsS --proto '=https' --max-time 600 "$url/$1" -o "$work/$1"
  if command -v sha256sum >/dev/null; then
    sum=$(sha256sum < "$work/$1")
  else
    sum=$(shasum -a 256 < "$work/$1")
  fi
  [ "${sum%% *}" = "$2" ] || { echo "SHA-256 mismatch: $1" >&2; exit 1; }
}
archive=moraine-$version-$host-portable.tar.gz
fetch "$archive" "$3"
fetch install.pyz "$4"
tar -xzf "$work/$archive" -C "$work"
base=$work/moraine-$version
export PATH="$base/engine/bin:$PATH"
if [ -r /etc/ssl/cert.pem ]; then export SSL_CERT_FILE=/etc/ssl/cert.pem; fi
unset SDKROOT ZIG_LIB_DIR ZIG_LIBC MORAINE_LLVM_LIBRARY
set --
if [ -n "${MORAINE_TEST_CA:-}" ]; then set -- --allow-loopback --ca-file "$MORAINE_TEST_CA"; fi
"$base/python/bin/python3.12" -I -S -B "$work/install.pyz" --root "$base/managed" "$@"
cat > "$base/bin/moraine" <<'LAUNCH'
#!/bin/sh
set -eu
base=$(CDPATH= cd -P "${0%/*}/.." && pwd)
export PATH="$base/engine/bin:$PATH"
if [ -r /etc/ssl/cert.pem ]; then export SSL_CERT_FILE=/etc/ssl/cert.pem; fi
unset SDKROOT ZIG_LIB_DIR ZIG_LIBC MORAINE_LLVM_LIBRARY
exec "$base/python/bin/python3.12" -E -s -S -B -X pycache_prefix=/dev/null "$base/managed/current/moraine.py" "$@"
LAUNCH
"$base/bin/moraine" versions --verify
mkdir "$root/$version"
mv "$base" "$root/$version/sdk"
echo "Installed in $root/$version/sdk/bin"
