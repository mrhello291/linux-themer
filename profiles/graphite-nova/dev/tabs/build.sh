#!/usr/bin/env bash
# Build libnova-tabs.so from nova-tabs.c, into apps/vertical-tabs/. Needs gcc and GTK's headers:
#   sudo apt install libgtk-4-dev
# or, without root, SYSROOT=<folder> with the -dev packages unpacked in it (apt-get download, dpkg-deb -x).
# CFLAGS and OUT can be set too, for a build to test with.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
out=${OUT:-$here/../../apps/vertical-tabs/home/.local/lib/graphite-nova/gtk/4.0.0/immodules}
arch=$(gcc -print-multiarch) inc=${SYSROOT:-}/usr/include lib=/usr/lib/$arch
[[ -d $inc/gtk-4.0 ]] || { echo "GTK 4's headers aren't in $inc: see the top of this script" >&2; exit 1; }

flags=(-std=gnu11 -Wall -Wextra -Wno-unused-parameter -Wno-cast-function-type -Wno-deprecated-declarations)
for d in gtk-4.0 glib-2.0 pango-1.0 cairo gdk-pixbuf-2.0 graphene-1.0 harfbuzz; do flags+=(-isystem "$inc/$d"); done
for d in glib-2.0 graphene-1.0; do flags+=(-isystem "${SYSROOT:-}$lib/$d/include"); done

# Written beside the old one and moved over it: running apps have the old one mapped.
mkdir -p "$out"
new=$(mktemp "$out/.build.XXXXXX")
trap 'rm -f "$new"' EXIT
# shellcheck disable=SC2086
gcc "${flags[@]}" ${CFLAGS:--O2 -s} -shared -fPIC -fvisibility=hidden -ffile-prefix-map="$here"=. "$here/nova-tabs.c" -o "$new" \
  -Wl,-z,now -Wl,-z,nodelete -Wl,--build-id=none -Wl,--as-needed \
  "$lib"/lib{gtk-4.so.1,gio-2.0.so.0,gobject-2.0.so.0,glib-2.0.so.0,graphene-1.0.so.0,pango-1.0.so.0} -lm
chmod 755 "$new"
mv "$new" "$out/libnova-tabs.so"
echo "wrote $(realpath --relative-to="$PWD" "$out")/libnova-tabs.so"
