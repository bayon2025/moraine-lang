#!/bin/sh
moraine_install() (
  for tool in curl python3 clang openssl; do
    command -v "$tool" >/dev/null || { echo "Moraine: missing $tool" >&2; exit 1; }
  done
  python3 -I -S -c 'import sys; sys.exit(sys.version_info[:2] not in ((3,11),(3,12)))' ||
    { echo "Moraine: Python 3.11 or 3.12 required" >&2; exit 1; }
  d=$(mktemp -d) || exit 1
  trap 'rm -rf "$d"' EXIT
  cd "$d" || exit 1
  curl -q -fsS --proto '=https' --max-time 90 https://bayon2025.github.io/moraine-lang/install-0.215.0.pyz -o install.pyz &&
  python3 -I -S -c 'import hashlib,sys; sys.exit(hashlib.sha256(open("install.pyz","rb").read()).hexdigest() != "0246e42793187b38d016e0fcf02fff5ada295f8120e22765693bdefca2c69915")' ||
    { echo "Moraine: download or SHA-256 verification failed" >&2; exit 1; }
  python3 -E -s -S -B -X pycache_prefix=/dev/null install.pyz
)
moraine_install
