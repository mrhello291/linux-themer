#!/usr/bin/env bash
# Full sandbox test: install themer, apply → check → remove a real profile in an
# isolated HOME with its own D-Bus session (so its own dconf), run a headless
# GNOME Shell on the result and screenshot it, and prove nothing outside the
# sandbox changed.
#
#   tests/sandbox/run.sh [profile]        (default: graphite)
#
# Output (screenshots, report, logs) goes to .sandbox/out/.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
ROOT="${THEMER_SANDBOX_ROOT:-$REPO/.sandbox}"
REAL_HOME="$HOME"
REAL_BUS="${DBUS_SESSION_BUS_ADDRESS:-}"

# --- safety net: record the real desktop before ------------------------------
mkdir -p "$ROOT"
STAMP="$ROOT/.stamp"
touch "$STAMP"
dconf dump / > "$ROOT/real-dconf-before.ini"

# --- the sandbox ------------------------------------------------------------
rm -rf "$ROOT/home" "$ROOT/out"
mkdir -p "$ROOT/home/.config" "$ROOT/out" "$ROOT/cache"
export HOME="$ROOT/home"
export XDG_CONFIG_HOME="$HOME/.config" XDG_DATA_HOME="$HOME/.local/share"
export XDG_STATE_HOME="$HOME/.local/state" XDG_CACHE_HOME="$HOME/.cache"
export THEMER_CACHE="$ROOT/cache"      # downloads survive between runs
export THEMER_SANDBOX=1 THEMER_REPO="$REPO" THEMER_OUT="$ROOT/out"
export PATH="$HOME/.local/bin:$PATH"
# XDG_CONFIG_HOME must be set before dbus-run-session: the private bus's
# dconf-service reads it at start, otherwise it writes the REAL ~/.config/dconf.
unset DBUS_SESSION_BUS_ADDRESS DISPLAY WAYLAND_DISPLAY SESSION_MANAGER GNOME_SETUP_DISPLAY

set +e
dbus-run-session -- python3 "$REPO/tests/sandbox/scenario.py" "${@:-graphite}" 2>&1 | tee "$ROOT/out/log.txt"
rc=${PIPESTATUS[0]}
set -e

# --- safety net: the real desktop after ----------------------------------------
export HOME="$REAL_HOME" DBUS_SESSION_BUS_ADDRESS="$REAL_BUS"
unset XDG_CONFIG_HOME XDG_DATA_HOME XDG_STATE_HOME XDG_CACHE_HOME THEMER_SANDBOX
dconf dump / > "$ROOT/real-dconf-after.ini"
echo
python3 - "$ROOT" <<'PY' || rc=1
# Fail only if a key themer wrote in the sandbox changed in the REAL dconf.
# Other apps on the live desktop keep writing their own keys meanwhile; those are listed, not failed.
import configparser, sys
from pathlib import Path
root = Path(sys.argv[1])
def load(f):
    cp = configparser.RawConfigParser(strict=False, delimiters=("=",)); cp.optionxform = str
    cp.read(f)
    return {f"/{s}/{k}": v for s in cp.sections() for k, v in cp[s].items()}
a, b = load(root / "real-dconf-before.ini"), load(root / "real-dconf-after.ini")
changed = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
touched_file = root / "out" / "touched-keys.txt"
touched = set(touched_file.read_text().split()) if touched_file.exists() else set()
bad = [k for k in changed if k in touched or any(k.startswith(t.rsplit("/", 1)[0] + "/") and t.endswith("/") for t in touched)]
if bad:
    print("real dconf: keys themer manages CHANGED:", *bad, sep="\n  "); sys.exit(1)
print(f"real dconf: none of the {len(touched)} keys themer wrote changed"
      + (f" ({len(changed)} unrelated change(s) by other apps: {', '.join(changed[:3])})" if changed else ""))
PY
touched=$(find "$REAL_HOME/.themes" "$REAL_HOME/.icons" "$REAL_HOME/.config/gtk-3.0" "$REAL_HOME/.config/gtk-4.0" \
  "$REAL_HOME/.config/environment.d" "$REAL_HOME/.config/fontconfig" "$REAL_HOME/.config/themer" \
  "$REAL_HOME/.config/systemd/user" "$REAL_HOME/.local/share/themer" "$REAL_HOME/.local/state/themer" \
  "$REAL_HOME/.local/share/gnome-shell/extensions" "$REAL_HOME/.local/share/fonts" \
  "$REAL_HOME/.local/share/flatpak/overrides" "$REAL_HOME/.local/bin" \
  -maxdepth 2 -newer "$STAMP" 2>/dev/null | head -20 || true)
if [[ -z "$touched" ]]; then
  echo "real home: nothing themer could own was touched"
else
  echo "real home CHANGED:"; echo "$touched"; rc=1
fi
exit "$rc"
