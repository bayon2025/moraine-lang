#!/bin/sh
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
  [ "$(readlink "$current")" = "$target" ] || { echo "Another portable SDK is selected; no change made." >&2; exit 1; }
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
[ -L "$current" ] || ln -sh "$target" "$current"
for config in "$zdot/.zprofile" "$zdot/.zshrc"; do
  if [ -f "$config" ] && grep -Fqx "$begin" "$config"; then continue; fi
  printf '\n%s\n' "$block" >> "$config"
done
printf '%s\n' 'Moraine terminal configured. Open a new terminal or run:'
printf '%s\n' 'export PATH="$HOME/.local/share/moraine/portable/current/bin:$PATH"'
