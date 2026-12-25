# Sourced by showcase.sh: start, stop and drive the showcase's headless GNOME Shell.
#
# Everything acts on the sandbox only. The session bus is the showcase's own (its address
# is in $RUN/bus), and processes are only ever stopped by PID after checking that their
# HOME is the sandbox's: a name-based pkill would also hit the real desktop's apps.

SC_DISPLAY=$WAYLAND_DISPLAY       # one per run, so runs with a sandbox root each can go side by side

# ours PID: is that process running in this sandbox?
ours() { [[ -r /proc/$1/environ ]] && tr '\0' '\n' < "/proc/$1/environ" | grep -qxF "HOME=$HOME"; }

# --- the session bus ------------------------------------------------------------------------
bus_start() {
  if [[ -f "$RUN/bus.pid" ]] && ours "$(cat "$RUN/bus.pid")"; then
    export DBUS_SESSION_BUS_ADDRESS="$(cat "$RUN/bus")"
    return
  fi
  # started after sandbox_env: the bus's dconf-service writes the sandbox's dconf, and the
  # services it starts inherit GIO_USE_VOLUME_MONITOR (no real partitions in Files or the dock)
  local out
  out=$(dbus-daemon --session --fork --print-address=1 --print-pid=1)
  head -1 <<<"$out" > "$RUN/bus"
  sed -n 2p <<<"$out" > "$RUN/bus.pid"
  export DBUS_SESSION_BUS_ADDRESS="$(cat "$RUN/bus")"
}

bus_stop() {
  local p
  p=$(cat "$RUN/bus.pid" 2>/dev/null) || return 0
  ours "$p" && kill "$p"
  rm -f "$RUN/bus" "$RUN/bus.pid"
}

# --- the shell ------------------------------------------------------------------------------
ev() { gdbus call --session --dest org.gnome.Shell --object-path /org/gnome/Shell --method org.gnome.Shell.Eval "$1"; }

shell_pids() {
  local p
  for p in $(pgrep -f -- '--wayland-display=themer-' || true); do ours "$p" && echo "$p"; done
}

shell_start() {
  (cd "$HOME" && setsid gnome-shell --headless --virtual-monitor 1920x1080 --no-x11 --mode=ubuntu \
     --wayland-display="$SC_DISPLAY" > "$RUN/shell.log" 2>&1 < /dev/null &)
  local i
  for i in $(seq 60); do
    sleep 0.5
    [[ "$(ev '"up"' 2>/dev/null)" == *up* ]] && break
  done
  [[ "$(ev '"up"' 2>/dev/null)" == *up* ]] || { echo "the showcase shell didn't start: see $RUN/shell.log" >&2; return 1; }
  sleep 4                        # extensions, the dock and the wallpaper settle
  clear_notifications
}

shell_stop() {
  local p i
  for p in $(shell_pids); do kill "$p"; done
  for i in $(seq 30); do [[ -z "$(shell_pids)" ]] && break; sleep 0.5; done
}

# relogin: what logging out and back in does here. themer's login step puts in place what
# waited (systemd starts it at a real login), then a new shell loads the new extensions.
relogin() {
  shell_stop
  if [[ -f "$HOME/.config/systemd/user/themer-login.service" ]]; then themer at-login > /dev/null; fi
  shell_start
}

clear_notifications() { ev 'Main.messageTray.getSources().forEach(s => s.destroy()); "x"' > /dev/null; }

# --- apps and windows -----------------------------------------------------------------------
launch() { (cd "$HOME" && setsid "$@" > /dev/null 2>&1 < /dev/null &); }

# place WM_CLASS X Y W H: move and resize a window, then raise it
place() {
  ev "const w = global.get_window_actors().map(a => a.meta_window).find(w => w.get_wm_class() == '$1');
      if (w.maximized_horizontally) w.unmaximize(Meta.MaximizeFlags.BOTH);
      w.move_resize_frame(false, $2, $3, $4, $5); w.activate(global.get_current_time()); 'ok'" > /dev/null
}

close_all() {
  ev "global.get_window_actors().map(a => a.meta_window).forEach(w => w.delete(global.get_current_time())); 'ok'" > /dev/null
  sleep 2
}

# --- screenshots ----------------------------------------------------------------------------
# shot NAME: the whole screen, through the shell's Screenshot service
shot() {
  gdbus call --session --dest org.gnome.Shell --object-path /org/gnome/Shell/Screenshot \
    --method org.gnome.Shell.Screenshot.Screenshot false false "$SHOTS/$1.png" > /dev/null
}

# inshot NAME: taken inside the shell; works while locked, where the D-Bus one is refused
inshot() {
  ev "const {Gio, Shell} = imports.gi;
      const st = Gio.File.new_for_path('$SHOTS/$1.png').replace(null, false, Gio.FileCreateFlags.NONE, null);
      new Shell.Screenshot().screenshot_area(0, 0, global.stage.width, global.stage.height, st,
          (o, r) => { o.screenshot_area_finish(r); st.close(null); }); 'ok'" > /dev/null
  sleep 2
}

# --- the keyboard ---------------------------------------------------------------------------
KB="const {Clutter, GLib} = imports.gi; const kb = Clutter.get_default_backend().get_default_seat().create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE); const t = () => GLib.get_monotonic_time();"

# keys Down Down Return …: key presses (Clutter key names without KEY_) into the focused window,
# one at a time: a terminal app reading keys drops some that arrive together
keys() {
  local k
  for k in "$@"; do
    ev "$KB kb.notify_keyval(t(), Clutter.KEY_$k, Clutter.KeyState.PRESSED);
        kb.notify_keyval(t(), Clutter.KEY_$k, Clutter.KeyState.RELEASED); 'ok'" > /dev/null
    sleep 0.4
  done
  sleep 0.6
}

# combo Super_L c: held down together, then let go
combo() {
  local k js=$KB
  for k in "$@"; do js+="kb.notify_keyval(t(), Clutter.KEY_$k, Clutter.KeyState.PRESSED);"; done
  for k in $(printf '%s\n' "$@" | tac); do js+="kb.notify_keyval(t(), Clutter.KEY_$k, Clutter.KeyState.RELEASED);"; done
  ev "$js 'ok'" > /dev/null
}

# typ 'text': typed like a person, then Return (no single quotes in text)
typ() {
  ev "$KB const s = '$1'; let i = 0;
      GLib.timeout_add(GLib.PRIORITY_DEFAULT, 65, () => {
          const k = i < s.length ? Clutter.unicode_to_keysym(s.charCodeAt(i)) : Clutter.KEY_Return;
          kb.notify_keyval(t(), k, Clutter.KeyState.PRESSED); kb.notify_keyval(t(), k, Clutter.KeyState.RELEASED);
          return ++i <= s.length; }); 'ok'" > /dev/null
  sleep "$(python3 -c "print(${#1} * 0.065 + 0.4)")"
}

# --- the pointer ----------------------------------------------------------------------------
PTR="const {Clutter, GLib} = imports.gi; const now = () => GLib.get_monotonic_time();
     const ptr = global.__showcasePointer ??= Clutter.get_default_backend().get_default_seat().create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);"

# point X Y [MS]: glide there like a hand, in MS milliseconds (0: at once)
point() {
  ev "$PTR const [x0, y0] = global.get_pointer(), t0 = now(), ms = ${3:-0};
      if (ms) GLib.timeout_add(GLib.PRIORITY_DEFAULT, 8, () => {
          const n = Math.min(1, (now() - t0) / 1000 / ms), e = n * n * (3 - 2 * n);
          ptr.notify_absolute_motion(now(), x0 + ($1 - x0) * e, y0 + ($2 - y0) * e);
          return n < 1; });
      else ptr.notify_absolute_motion(now(), $1, $2); 'ok'" > /dev/null
  sleep "$(python3 -c "print(${3:-0} / 1000 + 0.05)")"
}

# button PRIMARY 1|0: down or up. click [PRIMARY]: both
button() { ev "$PTR ptr.notify_button(now(), Clutter.BUTTON_$1, $2); 'ok'" > /dev/null; }
click() { button "${1:-PRIMARY}" 1; sleep 0.06; button "${1:-PRIMARY}" 0; }

# --- recording ------------------------------------------------------------------------------
# The Screencast service stops when the program that asked for it leaves the bus, so the
# shell asks it itself. The recording dot and unsafe mode's icon stay out of the picture,
# and so do notification banners, unless SHOW_BANNERS is set. SHOW_POINTER records the pointer.
rec_start() {
  ev "const {Gio, GLib} = imports.gi;
      Gio.DBus.session.call('org.gnome.Shell.Screencast', '/org/gnome/Shell/Screencast', 'org.gnome.Shell.Screencast',
          'Screencast', new GLib.Variant('(sa{sv})', ['$1', {framerate: new GLib.Variant('i', 30),
          'draw-cursor': new GLib.Variant('b', ${SHOW_POINTER:-false})}]), null, 0, -1, null, null); 'ok'" > /dev/null
  sleep 0.5
  ev 'Main.messageTray.bannerBlocked = '"${SHOW_BANNERS:+false && }"'true;
      const q = Main.panel.statusArea.quickSettings;
      [q._remoteAccess, q._unsafeMode].forEach(i => { i.hide(); i.connect("notify::visible", c => { if (c.visible) c.hide(); }); });
      "x"' > /dev/null
}

# rec_stop NAME: stop, and wait until NAME.mp4 (the service adds .mp4) is written out
rec_stop() {
  ev "const {Gio} = imports.gi;
      Gio.DBus.session.call('org.gnome.Shell.Screencast', '/org/gnome/Shell/Screencast', 'org.gnome.Shell.Screencast',
          'StopScreencast', null, null, 0, -1, null, null); 'ok'" > /dev/null
  local i now size=-1
  for i in $(seq 20); do
    sleep 0.5
    now=$(stat -c %s "$1.mp4" 2>/dev/null || echo 0)
    [[ "$now" -gt 0 && "$now" == "$size" ]] && return 0
    size=$now
  done
  echo "the recording $1.mp4 didn't finish" >&2
  return 1
}
