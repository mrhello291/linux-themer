#!/usr/bin/env bash
# Install themer for this user.
#
#   ./install.sh          copy the engine to ~/.local/share/themer/engine
#   ./install.sh --dev    link the engine to this clone instead (edits are live)
#
# The engine is copied out of the clone so `themer remove` keeps working even
# after the clone is deleted. `themer` goes in ~/.local/bin, and this clone's
# profiles/ folder is added to the profile search path. Graphite, the example in
# it, is a repository of its own (a git submodule): it's fetched when it's missing.
# Undo with: themer self-uninstall
set -euo pipefail

REPO="$(cd "$(dirname "$0")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/themer"
BIN="$HOME/.local/bin"
MODE="${1:-}"

die() { echo "install.sh: $*" >&2; exit 1; }

[[ $EUID -ne 0 ]] || die "run as your user, not root: themer changes your own desktop"
command -v python3 >/dev/null || die "python3 is missing"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || die "python 3.11 or newer is needed"
python3 -c 'import gi; from gi.repository import GLib, Gio' 2>/dev/null \
  || die "PyGObject is missing: sudo apt install python3-gi"
for cmd in dconf gsettings; do
  command -v "$cmd" >/dev/null || die "$cmd is missing (sudo apt install dconf-cli libglib2.0-bin)"
done

mkdir -p "$DATA/engine" "$BIN"
rm -rf "$DATA/engine/themer"
if [[ "$MODE" == "--dev" ]]; then
  ln -s "$REPO/themer" "$DATA/engine/themer"
  echo "engine   linked to $REPO/themer"
else
  cp -r "$REPO/themer" "$DATA/engine/themer"
  find "$DATA/engine" -name __pycache__ -prune -exec rm -rf {} +
  echo "engine   copied to $DATA/engine"
fi

cat > "$BIN/themer" <<EOF
#!/bin/sh
# linux-themer (installed by $REPO/install.sh)
PYTHONPATH='$DATA/engine' exec python3 -P -m themer "\$@"
EOF
chmod 0755 "$BIN/themer"
echo "command  $BIN/themer"

"$BIN/themer" -q path add "$REPO/profiles"
echo "profiles $REPO/profiles"
if [[ ! -f "$REPO/profiles/graphite/theme.toml" ]]; then      # a plain git clone leaves it empty
  if [[ -e "$REPO/.git" ]] && command -v git >/dev/null \
      && git -C "$REPO" submodule --quiet update --init profiles/graphite; then
    echo "example  $REPO/profiles/graphite"
  else
    echo "example  Graphite isn't here yet. Get it with: themer add https://github.com/mrhello291/graphite"
  fi
fi

case ":$PATH:" in
  *":$BIN:"*) ;;
  *) echo; echo "Note: $BIN isn't on your PATH yet. Log out and back in, or add it to your shell profile." ;;
esac
echo
echo "Next: themer list, then themer apply <profile> (try --dry-run first)."
