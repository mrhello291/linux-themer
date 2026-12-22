# Sourced by run.sh and shell.sh: point HOME and every XDG folder into a sandbox
# home, so themer (and dconf, once a private D-Bus session starts) can't reach
# the real desktop.
#   sandbox_env <home> <repo> <root>
sandbox_env() {
  export HOME="$1"
  export XDG_CONFIG_HOME="$HOME/.config" XDG_DATA_HOME="$HOME/.local/share"
  export XDG_STATE_HOME="$HOME/.local/state" XDG_CACHE_HOME="$HOME/.cache"
  export THEMER_CACHE="$3/cache"      # downloads survive between runs
  export THEMER_SANDBOX=1 THEMER_REPO="$2"
  export PATH="$HOME/.local/bin:$PATH"
  # XDG_CONFIG_HOME must be set before dbus-run-session: the private bus's
  # dconf-service reads it at start, otherwise it writes the REAL ~/.config/dconf.
  unset DBUS_SESSION_BUS_ADDRESS DISPLAY WAYLAND_DISPLAY SESSION_MANAGER GNOME_SETUP_DISPLAY
}

# themer keeps pinned extensions in read-only folders, which rm -rf can't empty
sandbox_wipe() {
  local d
  for d in "$@"; do
    [[ -d "$d" ]] || continue
    find "$d" -type d ! -perm -u+w -exec chmod u+w {} +
    rm -rf "$d"
  done
}
