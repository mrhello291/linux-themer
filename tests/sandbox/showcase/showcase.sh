#!/usr/bin/env bash
# Screenshots and a demo video of a profile, made in a sandbox: a real headless GNOME Shell
# in its own HOME (.sandbox/showcase-home) and its own D-Bus session, so its own dconf.
# The real desktop, its apps and its files never appear.
#
#   tests/sandbox/showcase/showcase.sh shots [--docs]   the README's screenshots
#   tests/sandbox/showcase/showcase.sh clips [--docs]   short loops, for a profile that has some
#   tests/sandbox/showcase/showcase.sh video            apply, log out, delete the folder, remove
#   tests/sandbox/showcase/showcase.sh all [--docs]
#   --profile <id>   another profile in profiles/ (default: graphite)
#   --docs           also write them as WebP: the profile's into its own images/, and the ones
#                    in themer's README into docs/images/
#
# A profile with parts of its own brings its own scenes: dev/showcase/scenes.sh in its folder is
# read last, so it can replace shots, clips and video, and scene_home adds to the sandbox home.
#
# Output goes to .sandbox/showcase-shots/: full-size PNGs and themer-demo.mp4.
# Needs ffmpeg, and the apps in the scenes: Files, Text Editor, Ptyxis.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../../.." && pwd)"
ROOT="${THEMER_SANDBOX_ROOT:-$REPO/.sandbox}"
WHAT=shots DOCS=0 PROFILE=graphite
while [[ $# -gt 0 ]]; do
  case "$1" in
    shots|clips|video|all) WHAT=$1 ;;
    --docs) DOCS=1 ;;
    --profile) PROFILE=$2; shift ;;
    *) echo "usage: $0 [shots|clips|video|all] [--docs] [--profile <id>]" >&2; exit 2 ;;
  esac
  shift
done
PROF="$REPO/profiles/$PROFILE"
[[ -f "$PROF/theme.toml" ]] || { echo "no profile at $PROF" >&2; exit 2; }
for tool in ffmpeg gnome-shell ptyxis nautilus gnome-text-editor; do
  command -v "$tool" > /dev/null || { echo "showcase needs $tool" >&2; exit 2; }
done

RUN="$ROOT/showcase"                # the bus, the shell's log, the video's parts
SHOTS="$ROOT/showcase-shots"
mkdir -p "$RUN" "$SHOTS" "$ROOT/cache" "$ROOT/showcase-home/.config"
source "$REPO/tests/sandbox/env.sh"
sandbox_env "$ROOT/showcase-home" "$REPO" "$ROOT"
[[ "$HOME" == */showcase-home && "$THEMER_SANDBOX" == 1 ]] || { echo "refusing: HOME=$HOME" >&2; exit 1; }
export WAYLAND_DISPLAY=themer-showcase-$$ GDK_BACKEND=wayland XDG_SESSION_TYPE=wayland
export XDG_CURRENT_DESKTOP=ubuntu:GNOME GNOME_SHELL_SESSION_MODE=ubuntu
export GIO_USE_VOLUME_MONITOR=unix  # Files and the dock list no real partitions
source "$HERE/lib.sh"
trap 'shell_stop; bus_stop' EXIT

NAME=$(python3 -c 'import sys, tomllib; print(tomllib.load(open(sys.argv[1], "rb"))["theme"]["name"])' "$PROF/theme.toml")
DISTRO=$(. /etc/os-release && echo "$NAME $VERSION_ID")

# The apps the app grid shows, in this order: what Ubuntu ships. Every other launcher on this
# machine is hidden in the sandbox (Hidden=true in its ~/.local/share/applications), so the
# app grid, the search and themer's output never name the apps you installed.
APPS=(org.gnome.Nautilus org.gnome.TextEditor org.gnome.Ptyxis org.gnome.Settings firefox_firefox
      thunderbird_thunderbird org.gnome.Calendar org.gnome.clocks org.gnome.Calculator org.gnome.Maps
      org.gnome.Loupe org.gnome.Papers org.gnome.Showtime org.gnome.Rhythmbox3 org.gnome.Snapshot
      org.gnome.Characters libreoffice-writer libreoffice-calc libreoffice-impress snap-store_snap-store
      org.gnome.SystemMonitor org.gnome.DiskUtility org.gnome.baobab org.gnome.font-viewer
      org.gnome.Extensions)

# --- the sandbox home -----------------------------------------------------------------------
seed_home() {
  [[ -x "$HOME/.local/bin/themer" ]] || "$REPO/install.sh" --dev > /dev/null
  cd "$HOME"
  mkdir -p Desktop Documents/Notes Downloads Music Pictures/Wallpapers Public Templates Videos \
           Projects/my-look Projects/website Projects/linux-themer .config .local/bin
  touch "Documents/Budget 2026.ods" "Documents/Reading list.md" Documents/Notes/ideas.md \
        Downloads/look.tar.gz Projects/website/index.html
  cp "$PROF/theme.toml" Projects/my-look/theme.toml
  local pic; pic=$(find "$PROF/wallpapers" -type f \( -name '*.jpg' -o -name '*.png' \) 2>/dev/null | sort | head -1 || true)
  [[ -n "$pic" ]] && cp "$pic" Pictures/Wallpapers/
  cat > .config/user-dirs.dirs <<'EOF'
XDG_DESKTOP_DIR="$HOME/Desktop"
XDG_DOWNLOAD_DIR="$HOME/Downloads"
XDG_TEMPLATES_DIR="$HOME/Templates"
XDG_PUBLICSHARE_DIR="$HOME/Public"
XDG_DOCUMENTS_DIR="$HOME/Documents"
XDG_MUSIC_DIR="$HOME/Music"
XDG_PICTURES_DIR="$HOME/Pictures"
XDG_VIDEOS_DIR="$HOME/Videos"
EOF
  # the prompt and the terminal's title: the folder, never user@host
  cat > .bashrc <<'EOF'
PS1='\[\e[1;38;5;110m\]\w\[\e[0m\] \[\e[38;5;245m\]$\[\e[0m\] '
alias ls='ls --color=auto'
PROMPT_COMMAND='printf "\e]0;%s\a" "${PWD/#$HOME/\~}"'
EOF
  # demo 'cmd' …: each command after a prompt like the real one, then a shell
  cat > .local/bin/demo <<'EOF'
#!/bin/bash
p() { printf '\e[1;38;5;110m~\e[0m \e[38;5;245m$\e[0m %s\n' "$*"; eval "$*"; echo; }
clear; printf "\e]0;~\a"
for c in "$@"; do p "$c"; done
exec bash
EOF
  chmod +x .local/bin/demo
  hide_apps
  local ext="$HOME/.local/share/gnome-shell/extensions"
  rm -rf "$ext/driver@themer-showcase" "$ext/unsafe@themer-showcase"
  mkdir -p "$ext" && cp -r "$HERE/driver@themer-showcase" "$ext/"
}

hide_apps() {
  python3 - "$HOME/.local/share/applications" "${APPS[@]}" <<'PY'
import os, sys
from pathlib import Path
dest, keep = Path(sys.argv[1]), {a + ".desktop" for a in sys.argv[2:]}
dirs = [Path(d) / "applications" for d in os.environ.get("XDG_DATA_DIRS", "/usr/share").split(":") if d]
dirs += [Path("/var/lib/flatpak/exports/share/applications"), Path("/var/lib/snapd/desktop/applications")]
dest.mkdir(parents=True, exist_ok=True)
HIDE = "[Desktop Entry]\nHidden=true\n"
for d in dirs:
    for f in d.glob("*.desktop") if d.is_dir() else ():
        mine = dest / f.name
        if f.name in keep:
            if mine.exists() and mine.read_text().startswith(HIDE):
                mine.unlink()                  # hidden by an older run
        elif not mine.exists():
            mine.write_text(HIDE)
PY
}

# Settings of a first login, in the sandbox's own dconf: no welcome tour, the app grid in
# the order above, Ubuntu's desktop icons off, the driver on.
settings() {
  local layout
  layout=$(python3 - "${APPS[@]}" <<'PY'
import os, sys
from pathlib import Path
dirs = [Path(d) / "applications" for d in os.environ.get("XDG_DATA_DIRS", "/usr/share").split(":") if d]
dirs += [Path("/var/lib/snapd/desktop/applications")]
have = [a for a in sys.argv[1:] if any((d / f"{a}.desktop").exists() for d in dirs)]
items = [f"'{a}.desktop'" for a in have] + ["'Utilities'", "'System'"]
print("[{" + ", ".join(f"{k}: <{{'position': <{i}>}}>" for i, k in enumerate(items)) + "}]")
PY
)
  dconf write /org/gnome/shell/app-picker-layout "$layout"
  dconf write /org/gnome/shell/welcome-dialog-last-shown-version "'999'"
  dconf write /org/gnome/shell/disabled-extensions "['ding@rastersoft.com']"
  dconf write /org/gnome/shell/enabled-extensions "['driver@themer-showcase']"
  dconf write /org/gnome/Ptyxis/restore-session false
  dconf write /org/gnome/Ptyxis/use-system-font true
}

prepare() {
  seed_home
  bus_start
  # start from stock: no profile applied, no choices left in an overlay from an earlier run
  if [[ "$(themer status 2> /dev/null)" != "No profile applied." ]]; then
    themer remove < /dev/null > "$RUN/remove.log"
  fi
  rm -f "$HOME/.config/themer/overlay/$PROFILE/overlay.toml" "$HOME/.local/state/themer/extension-failures.json"
  rm -rf "$HOME/themes"               # the video's copy, if a run stopped half way
  settings
}

# --- the screenshots ------------------------------------------------------------------------
# The same windows with the profile and without: Files, Text Editor on the profile's
# theme.toml, and a terminal running a few commands.
scene() {
  launch ptyxis --new-window -d "$HOME" -- "$HOME/.local/bin/demo" "$@"
  launch nautilus --new-window "$HOME"
  launch gnome-text-editor "$HOME/Projects/my-look/theme.toml"
  sleep 8
  place org.gnome.TextEditor 1045 70 800 730
  place org.gnome.Nautilus 80 92 920 610
  place org.gnome.Ptyxis 470 500 880 450
  clear_notifications
  sleep 2
}

shots() {
  shell_start
  themer apply "$PROFILE" -y > "$RUN/apply.log"
  relogin                                  # fonts and extensions change at login
  scene 'themer fonts which' 'themer icons which firefox'
  shot "$PROFILE-desktop"
  # quick settings, without the Wi-Fi network's name
  ev 'const qs = Main.panel.statusArea.quickSettings; qs.menu.open(); const all = [];
      const walk = a => { all.push(a); a.get_children().forEach(walk); }; walk(qs.menu.box);
      all.filter(a => a.title === "Wi-Fi").forEach(a => a.subtitle = null); "x"' > /dev/null
  sleep 2; shot "$PROFILE-quick-settings"
  ev 'Main.panel.statusArea.quickSettings.menu.close(); "x"' > /dev/null
  notify-send -a "Text Editor" -i org.gnome.TextEditor "Saved theme.toml" "~/Projects/my-look"
  notify-send -a Files -i org.gnome.Nautilus "Copied 12 wallpapers" "to Pictures/Wallpapers"
  sleep 7
  ev 'Main.panel.statusArea.dateMenu.menu.open(); "x"' > /dev/null
  sleep 2; shot "$PROFILE-calendar"
  ev 'Main.panel.statusArea.dateMenu.menu.close(); "x"' > /dev/null
  clear_notifications; sleep 2
  ev 'Main.overview.show(); "x"' > /dev/null; sleep 3; shot "$PROFILE-overview"
  ev 'Main.overview.hide(); "x"' > /dev/null; sleep 2
  ev 'Main.overview.showApps(); "x"' > /dev/null; sleep 4; shot "$PROFILE-app-grid"
  ev 'Main.overview.hide(); "x"' > /dev/null; sleep 2
  # the lock screen's clock view (the unlock dialog would show the user's name)
  ev 'Main.screenShield.lock(false); "x"' > /dev/null; sleep 5
  ev 'const s = Main.screenShield; s._longLightbox.hide(); s._shortLightbox.hide(); "x"' > /dev/null
  sleep 2; inshot "$PROFILE-lock-screen"
  ev 'Main.screenShield.deactivate(false); "x"' > /dev/null; sleep 3
  # themer ui, on the Fonts area
  close_all
  launch ptyxis --new-window -d "$HOME" -- themer ui
  sleep 4
  place org.gnome.Ptyxis 190 90 1540 860
  sleep 2
  keys Down Down Down Down Down Right    # the Fonts area, its first item
  sleep 1; shot themer-ui
  keys q
  # and without the profile
  themer remove < /dev/null > "$RUN/remove.log"
  close_all
  relogin
  scene 'themer status' 'gsettings get org.gnome.desktop.interface gtk-theme' \
        'gsettings get org.gnome.desktop.interface icon-theme'
  shot stock-ubuntu
  shell_stop

  # the README's crops are 1:1 parts of the screen
  crop "$PROFILE-calendar" 960:600:480:0
  crop "$PROFILE-quick-settings" 960:600:960:0
  crop themer-ui 1560:880:180:80
  if (( DOCS )); then
    local f
    mkdir -p "$PROF/images"
    for f in desktop quick-settings calendar overview app-grid lock-screen; do
      webp "$PROFILE-$f" "$PROF/images/$f.webp"
    done
    echo "wrote ${PROF#"$REPO/"}/images/*.webp"
    if [[ $PROFILE == graphite ]]; then
      for f in graphite-desktop stock-ubuntu themer-ui; do webp "$f" "$REPO/docs/images/$f.webp"; done
      echo "wrote docs/images/*.webp"
    fi
  fi
  echo "screenshots in $SHOTS"
}

webp() { ffmpeg -v error -y -i "$SHOTS/$1.png" -c:v libwebp -quality "${WEBP_QUALITY:-82}" -compression_level 6 "$2"; }
crop() { ffmpeg -v error -y -i "$SHOTS/$1.png" -vf "crop=$2" "$RUN/crop.png" && mv "$RUN/crop.png" "$SHOTS/$1.png"; }

# --- the video ------------------------------------------------------------------------------
# A copy of the profile in ~/themes, so the video can delete it. A bigger terminal font so
# the commands read on a phone. Two takes, because extensions need a login in between.
open_windows() {
  launch nautilus --new-window "$HOME/Documents"
  launch ptyxis --new-window -d "$HOME/themes"
  sleep 4
  place org.gnome.Nautilus 70 100 880 600
  place org.gnome.Ptyxis 640 280 1180 650   # clear of the dock, or it hides
  sleep 2
  clear_notifications
}

wait_for() {                                # wait_for 'applied' | 'removed'
  local i
  for i in $(seq 80); do
    sleep 0.5
    case "$1:$(themer status 2> /dev/null)" in
      applied:*applied*|removed:"No profile applied.") return 0 ;;
    esac
  done
  echo "themer didn't finish in time" >&2
  return 1
}

video() {
  rm -rf "$HOME/themes" "$RUN"/take*.mp4
  mkdir -p "$HOME/themes"
  cp -r "$PROF" "$HOME/themes/$PROFILE"
  rm -rf "$HOME/themes/$PROFILE"/{.git,build,dev,docs,images}      # what a profile needs none of
  dconf write /org/gnome/Ptyxis/use-system-font false
  dconf write /org/gnome/Ptyxis/font-name "'Ubuntu Sans Mono 15'"   # not "Monospace": profiles remap it

  shell_start
  open_windows
  rec_start "$RUN/take1"; sleep 2
  typ "themer apply ./$PROFILE -y"
  wait_for applied; sleep 4
  rec_stop "$RUN/take1"
  close_all

  relogin
  open_windows
  rec_start "$RUN/take2"; sleep 3
  ev 'Main.overview.show(); "x"' > /dev/null; sleep 2.5
  ev 'Main.overview.hide(); "x"' > /dev/null; sleep 1.5
  typ "rm -rf $PROFILE"; sleep 1.5
  typ 'themer remove'
  wait_for removed; sleep 5
  rec_stop "$RUN/take2"
  shell_stop
  rm -rf "$HOME/themes"
  dconf write /org/gnome/Ptyxis/use-system-font true
  edit_video
}

# Captions, a card for the logout between the takes, and an end card.
edit_video() {
  local font txt="$RUN/txt" d1 d2
  font=$(fc-match -f '%{file}' 'Ubuntu Sans:medium')
  mkdir -p "$txt"
  printf '%s' "Stock $DISTRO" > "$txt/c1"
  printf '%s' "themer apply: one folder, the whole desktop" > "$txt/c2"
  printf '%s' "$NAME, after logging back in" > "$txt/c3"
  printf '%s' "Delete the profile folder..." > "$txt/c4"
  printf '%s' "...and themer remove still undoes all of it" > "$txt/c5"
  printf '%s' "Log out and back in" > "$txt/k1"
  printf '%s' "fonts and extensions change at login, and themer says so" > "$txt/k2"
  printf '%s' "linux-themer" > "$txt/e1"
  printf '%s' "github.com/mrhello291/linux-themer" > "$txt/e2"
  d1=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$RUN/take1.mp4")
  d2=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$RUN/take2.mp4")
  cap() { echo "drawtext=fontfile='$font':textfile=$txt/$1:fontsize=38:fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=20:x=100:y=h-130:enable='between(t,$2,$3)'"; }
  mid() { echo "drawtext=fontfile='$font':textfile=$txt/$1:fontsize=$2:fontcolor=$3:x=(w-text_w)/2:y=$4"; }
  # take 1: typing starts at 2.5 s; take 2: rm at ~7.7 s, remove at ~10.6 s (the sleeps in video())
  ffmpeg -v error -y -i "$RUN/take1.mp4" -i "$RUN/take2.mp4" -filter_complex "
    [0:v]fps=30,trim=0:$d1,setpts=PTS-STARTPTS,$(cap c1 0 2.5),$(cap c2 2.5 999),fade=out:st=$(echo "$d1 - 0.4" | bc):d=0.4,format=yuv420p[a];
    color=c=0x15171c:s=1920x1080:r=30:d=2.4,$(mid k1 64 white 470),$(mid k2 34 0xa0a6b0 570),fade=in:d=0.3,fade=out:st=2.1:d=0.3,format=yuv420p[b];
    [1:v]fps=30,trim=0:$d2,setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=1,$(cap c3 0 7.7),$(cap c4 7.7 10.6),$(cap c5 10.6 999),fade=in:d=0.4,fade=out:st=$(echo "$d2 + 0.6" | bc):d=0.4,format=yuv420p[c];
    color=c=0x15171c:s=1920x1080:r=30:d=3,$(mid e1 72 white 440),$(mid e2 40 0xa0a6b0 550),fade=in:d=0.4,format=yuv420p[d];
    [a][b][c][d]concat=n=4:v=1:a=0[v]" -map "[v]" -c:v libx264 -preset slow -crf 20 -pix_fmt yuv420p \
    -movflags +faststart "$SHOTS/themer-demo.mp4"
  echo "video: $SHOTS/themer-demo.mp4"
}

# --- the profile's own scenes ---------------------------------------------------------------
clips() { echo "$NAME has no clips: they'd be in ${PROF#"$REPO/"}/dev/showcase/scenes.sh"; }
scene_home() { :; }
if [[ -f "$PROF/dev/showcase/scenes.sh" ]]; then source "$PROF/dev/showcase/scenes.sh"; fi

prepare
scene_home
case "$WHAT" in
  shots) shots ;;
  clips) clips ;;
  video) video ;;
  all) shots; clips; video ;;
esac
