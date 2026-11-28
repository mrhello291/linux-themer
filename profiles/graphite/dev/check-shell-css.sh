#!/usr/bin/env bash
# Validate shell-theme CSS with St (the parser GNOME Shell uses).
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
LD_LIBRARY_PATH=/usr/lib/gnome-shell:/usr/lib/x86_64-linux-gnu/mutter-18 \
GI_TYPELIB_PATH=/usr/lib/gnome-shell:/usr/lib/x86_64-linux-gnu/mutter-18 \
  gjs "$here/dev/check-shell-css.js" "$here/shell/Graphite/gnome-shell/gnome-shell.css" 2>&1
