#!/usr/bin/env bash
# Run any command in a sandbox: its own HOME (.sandbox/dev-home, kept between
# runs) and its own D-Bus session, so its own dconf. themer is installed there
# (linked to this checkout) on first use. For trying things by hand:
#
#   tests/sandbox/shell.sh themer apply graphite -y --offline
#   tests/sandbox/shell.sh themer show
#   tests/sandbox/shell.sh --fresh bash        # start from an empty home
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
ROOT="${THEMER_SANDBOX_ROOT:-$REPO/.sandbox}"
DEV="$ROOT/dev-home"
source "$REPO/tests/sandbox/env.sh"
if [[ "${1:-}" == "--fresh" ]]; then
  sandbox_wipe "$DEV"; shift
fi
[[ $# -gt 0 ]] || set -- bash
mkdir -p "$DEV/.config" "$ROOT/cache"
sandbox_env "$DEV" "$REPO" "$ROOT"
[[ "$HOME" == */dev-home ]] || { echo "refusing: HOME=$HOME"; exit 1; }
if [[ ! -x "$HOME/.local/bin/themer" ]]; then
  "$REPO/install.sh" --dev >/dev/null
fi
exec dbus-run-session -- "$@"
