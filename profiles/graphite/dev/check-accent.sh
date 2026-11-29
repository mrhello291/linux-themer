#!/usr/bin/env bash
# Graphite's colours must not depend on the system accent.
#
# Blur My Shell's transparent popup style colours some widgets with
# -st-accent-color, and its stylesheet outranks the shell theme. The
# graphite-bms-accent extension puts slate back. This resolves those widgets with St (GNOME Shell's
# CSS engine) under several system accents. The accent is set in a throwaway
# GSettings keyfile, so the desktop's own settings aren't read or changed.
#
#   dev/check-accent.sh            [BMS_DIR=<blur-my-shell extension folder>]
#
# Passes when every widget resolves to the same colours under every accent,
# and shows that without graphite-bms-accent they would change.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
bms="${BMS_DIR:-$HOME/.local/share/gnome-shell/extensions/blur-my-shell@aunetx}/stylesheet.css"
accent_fix="$here/extensions/graphite-bms-accent@linux-themer/stylesheet.css"
[ -f "$bms" ] || { echo "Blur My Shell's stylesheet not found: $bms (set BMS_DIR)"; exit 2; }

ui="stage|#uiGroup.bms-popup-background-transparent"
qs="$ui|.quick-settings"
cal="$ui|.datemenu-popover|.calendar"
chains=(
    "$qs|.quick-toggle@checked"
    "$qs|.quick-toggle@checked:hover"
    "$qs|.quick-toggle@checked:active"
    "$qs|.quick-toggle@checked:focus"
    "$qs|.quick-toggle@focus"
    "$qs|.quick-toggle-has-menu@checked|.quick-toggle-menu-button@checked"
    "$qs|.quick-toggle-has-menu@checked|.quick-toggle-menu-button@checked:hover"
    "$qs|.quick-toggle-has-menu@checked|.quick-toggle-menu-button@checked:active"
    "$qs|.quick-toggle-has-menu@checked|.quick-toggle-menu-button@checked:focus"
    "$qs|.quick-toggle-has-menu@checked|.quick-toggle-separator"
    "$qs|.icon-button@focus"
    "$qs|.quick-settings-system-item|.power-item@focus"
    "$qs|.quick-slider@focus"
    "$cal|.calendar-day.calendar-today"
    "$cal|.calendar-day.calendar-today@hover"
    "$cal|.calendar-day.calendar-today@active"
    "$cal|.calendar-day.calendar-today@focus"
    "$cal|.calendar-day.calendar-today@selected"
    "$cal|.calendar-day.calendar-today@selected:focus"
    "$cal|.calendar-day@focus"
    "$cal|.calendar-day@selected:focus"
    "$ui|.datemenu-today-button@focus"
    "$ui|.events-button@focus"
    "$ui|.weather-button@focus"
    "$ui|.message-list-controls|.message-list-clear-button@focus"
    "$ui|.modal-dialog|.button@focus"
    "$ui|.screenshot-ui-type-button@focus"
    "$ui|.keyboard-key@checked"
    "$ui|.keyboard-key.default-key@latched"
)

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

resolve() {   # resolve <accent> <extra css> → colour lines, one per chain
    local cfg="$tmp/$1"
    mkdir -p "$cfg/glib-2.0/settings"
    printf "[org/gnome/desktop/interface]\naccent-color='%s'\n" "$1" > "$cfg/glib-2.0/settings/keyfile"
    GSETTINGS_BACKEND=keyfile XDG_CONFIG_HOME="$cfg" ST_EXTRA_CSS="$2" \
        "$here/dev/st-query.sh" "${chains[@]}" | grep -E '^\s+bg ' || true
}

accents=(slate blue red yellow)
resolve slate "$bms:$accent_fix" > "$tmp/want"
[ "$(wc -l < "$tmp/want")" -eq "${#chains[@]}" ] || { echo "st-query failed"; cat "$tmp/want"; exit 2; }

fail=0
for accent in "${accents[@]:1}"; do
    resolve "$accent" "$bms:$accent_fix" > "$tmp/got"
    while IFS= read -r i; do
        echo "FAIL ${chains[$i]} follows the accent ($accent):"
        echo "     slate:$(sed -n "$((i + 1))p" "$tmp/want")"
        echo "     $accent:$(sed -n "$((i + 1))p" "$tmp/got")"
        fail=1
    done < <(paste -d'\n' "$tmp/want" "$tmp/got" | awk 'NR%2{a=$0; next} a!=$0{print (NR/2)-1}')
done

# Without graphite-bms-accent, the same widgets should follow the accent (so this check means something).
resolve slate "$bms" > "$tmp/bare-slate"
resolve red "$bms" > "$tmp/bare-red"
moved=$(paste -d'\n' "$tmp/bare-slate" "$tmp/bare-red" | awk 'NR%2{a=$0; next} a!=$0{n++} END{print n+0}')

echo "${#chains[@]} widgets resolved under ${#accents[@]} accents; $moved of them follow the accent without graphite-bms-accent"
paste -d' ' <(printf '%s\n' "${chains[@]#"$ui|"}") "$tmp/want" | awk '{c=$1; $1=""; printf "  %-70s%s\n", c, $0}'
[ "$fail" -eq 0 ] && echo "OK: Graphite's colours don't depend on the system accent" || exit 1
