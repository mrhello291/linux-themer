#!/usr/bin/env bash
# A real login, in a sandbox: does what waited for it go in before GNOME Shell starts, and
# does the desktop still start when that goes wrong?
#
#   tests/sandbox/login.sh                     every part, side by side
#   tests/sandbox/login.sh switch breaks       just these (login.py lists them)
#
# Each part gets its own HOME, its own systemd user manager and its own D-Bus. The manager sees
# only the units linked in login.py (GNOME's own session targets and GNOME Shell, headless): none
# of the services that would act on this computer (power, radios, colour) can start.
# Logs: .sandbox/login/<part>.log
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
ROOT="${THEMER_SANDBOX_ROOT:-$REPO/.sandbox}"
OUT="$ROOT/login"
source "$REPO/tests/sandbox/env.sh"

if [[ "${1:-}" == "--part" ]]; then
  part="$2"
  sandbox_wipe "$OUT/$part"
  mkdir -p "$OUT/$part/home/.config" "$OUT/$part/out" "$OUT/$part/cache" "$ROOT/cache"
  cp -r "$ROOT/cache/." "$OUT/$part/cache/"       # its own: uninstalling deletes it
  run="$(mktemp -d "${XDG_RUNTIME_DIR:-/tmp}/themer-login-XXXXXX")"     # short: sockets have a length limit
  sandbox_env "$OUT/$part/home" "$REPO" "$OUT/$part"
  unset QT_QPA_PLATFORM                           # the real desktop's
  export XDG_RUNTIME_DIR="$run" THEMER_OUT="$OUT/$part/out" THEMER_SANDBOX_SYSTEMD=1
  rc=0
  python3 "$REPO/tests/sandbox/login.py" "$part" || rc=$?
  chmod -R u+rwX "$run" 2>/dev/null || true       # systemd keeps an unreadable folder in it
  rm -rf "$run"
  exit "$rc"
fi

parts=("$@")
[[ ${#parts[@]} -gt 0 ]] || mapfile -t parts < <(python3 "$REPO/tests/sandbox/login.py" --list)
mkdir -p "$OUT"
pids=()
for p in "${parts[@]}"; do      # a scope of its own: systemd needs a cgroup it may divide
  systemd-run --user --scope --quiet -p Delegate=yes "$0" --part "$p" > "$OUT/$p.log" 2>&1 &
  pids+=($!)
done
rc=0
for i in "${!parts[@]}"; do
  if wait "${pids[$i]}"; then word=PASS; else word=FAIL; rc=1; fi
  echo "== ${parts[$i]}: $word"
  grep -E "^  (PASS|FAIL) |^  time |Traceback|Error" "$OUT/${parts[$i]}.log" || true
done
exit "$rc"
