#!/bin/sh
# Moraine Intel portable bootstrap plus zsh PATH setup. Original signed installer remains immutable.
set -eu
umask 077
PATH=/usr/bin:/bin:/usr/sbin:/sbin
export PATH
[ "$#" = 0 ] || { echo "Usage: install-intel.sh (no arguments)" >&2; exit 2; }
[ "$(uname -s)-$(uname -m)" = Darwin-x86_64 ] || { echo "Intel Mac only" >&2; exit 1; }
[ "$(sw_vers -productVersion | cut -d. -f1)" -ge 13 ] || { echo "macOS 13+ required" >&2; exit 1; }
version=0.215.0
root=$HOME/.local/share/moraine/portable
dest=$root/$version/sdk
install_base() (
    work=$(mktemp -d)
    trap 'rm -rf "$work"' EXIT
    trap 'exit 1' HUP INT TERM
    curl -qfsS --proto '=https' --tlsv1.2 --max-time 90 --max-filesize 65536 https://bayon2025.github.io/moraine-lang/install-portable-0.215.0.sh -o "$work/install.sh"
    hash=$(shasum -a 256 "$work/install.sh" | awk '{print $1}')
    [ "$hash" = f174e4238be276dde58551da98924fd9d5c80f54ef1368632e71bccc16a2ff70 ] || { echo "Signed base installer digest mismatch" >&2; exit 1; }
    /bin/sh "$work/install.sh"
)
if [ ! -x "$dest/bin/moraine" ]; then install_base; fi
set -- "$version"

# Configure the stable public Moraine command for the user's zsh, without copying the SDK.
set -eu
umask 077
PATH=/usr/bin:/bin:/usr/sbin:/sbin
export PATH
[ "$#" = 1 ] || { echo "Usage: setup-terminal VERSION" >&2; exit 2; }
version=$1
case "$version" in ''|*[!0-9.]*|.*|*..*|*.) exit 2 ;; esac
root=$HOME/.local/share/moraine/portable
target=$version/sdk
cli=$root/$target/bin/moraine
[ -f "$cli" ] && [ -x "$cli" ] && [ ! -L "$cli" ] || { echo "Moraine SDK not installed" >&2; exit 1; }
"$cli" versions --verify >/dev/null
current=$root/current
if [ -L "$current" ]; then
  previous=$(readlink "$current")
  [ "$previous" = "$target" ] || [ "$previous" = "0.161.0/sdk" ] || [ "$previous" = "0.162.0/sdk" ] || [ "$previous" = "0.163.0/sdk" ] || [ "$previous" = "0.195.0/sdk" ] || [ "$previous" = "0.197.0/sdk" ] || [ "$previous" = "0.198.0/sdk" ] || [ "$previous" = "0.200.0/sdk" ] || { echo "Another portable SDK is selected; no change made." >&2; exit 1; }
elif [ -e "$current" ]; then
  echo "Existing portable/current is not a Moraine link; no change made." >&2; exit 1
fi
# Preflight both startup files before any change. Never follow symlinks or write hard-linked files.
zdot=${ZDOTDIR:-$HOME}
[ -d "$zdot" ] && [ ! -L "$zdot" ] || { echo "Custom ZDOTDIR requires manual PATH configuration." >&2; exit 1; }
begin='# >>> Moraine portable PATH >>>'
end='# <<< Moraine portable PATH <<<'
block='# >>> Moraine portable PATH >>>
case ":$PATH:" in
  *":$HOME/.local/share/moraine/portable/current/bin:"*) ;;
  *) export PATH="$HOME/.local/share/moraine/portable/current/bin:$PATH" ;;
esac
# <<< Moraine portable PATH <<<'
for config in "$zdot/.zprofile" "$zdot/.zshrc"; do
  if [ -L "$config" ]; then echo "Startup file is a symlink: $config" >&2; exit 1; fi
  if [ -e "$config" ]; then
    [ -f "$config" ] && [ -O "$config" ] && [ "$(stat -f %l "$config")" = 1 ] || { echo "Unsafe startup file: $config" >&2; exit 1; }
    if grep -Fq "$begin" "$config" || grep -Fq "$end" "$config"; then
      existing=$(awk -v a="$begin" -v b="$end" '$0==a{p=1} p{print} $0==b{p=0}' "$config")
      [ "$existing" = "$block" ] || { echo "Conflicting Moraine PATH block: $config" >&2; exit 1; }
    fi
  fi
done
if [ -n "${previous:-}" ] && [ "$previous" != "$target" ]; then
  switch=$(mktemp -d "$root/.switch.XXXXXXXX")
  trap 'rm -rf "$switch"' EXIT
  ln -s "$target" "$switch/current"
  mv -fh "$switch/current" "$current"
elif [ ! -L "$current" ]; then
  ln -sh "$target" "$current"
fi
for config in "$zdot/.zprofile" "$zdot/.zshrc"; do
  if [ -f "$config" ] && grep -Fqx "$begin" "$config"; then continue; fi
  printf '\n%s\n' "$block" >> "$config"
done
printf '%s\n' 'Moraine terminal configured. Open a new terminal or run:'
printf '%s\n' 'export PATH="$HOME/.local/share/moraine/portable/current/bin:$PATH"'
