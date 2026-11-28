#!/usr/bin/env bash
here="$(cd "$(dirname "$0")/.." && pwd)"
LD_LIBRARY_PATH=/usr/lib/gnome-shell:/usr/lib/x86_64-linux-gnu/mutter-18 \
GI_TYPELIB_PATH=/usr/lib/gnome-shell:/usr/lib/x86_64-linux-gnu/mutter-18 \
  gjs "$here/dev/st-query.js" "$here/shell/Graphite/gnome-shell/gnome-shell.css" "$@" 2>&1 | grep -v -i "warning\|^$"
