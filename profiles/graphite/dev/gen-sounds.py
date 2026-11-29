#!/usr/bin/env python3
"""Regenerate Graphite's sound sets (sounds/<Set>/) from their upstream sources.

    dev/gen-sounds.py [cache-dir]       # default: ~/.cache/themer-dev/sounds

Each source is cloned at a pinned release tag (a branch where there are none). The files are renamed to the names GNOME
plays them by (or <name>-<variant> for a second option of one event, see
themer/modules/sounds.py), loudness-matched (RMS -22 dBFS, peaks under -1 dBFS) and
written as Ogg Vorbis. Every set gets a CREDITS file. Needs git and ffmpeg.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

PROFILE = Path(__file__).resolve().parent.parent
OUT = PROFILE / "sounds"
RMS, PEAK = -22.0, -1.0

SOURCES = {
    "ocean": ("https://invent.kde.org/plasma/ocean-sound-theme.git", "v6.8.3"),
    "deepin": ("https://github.com/linuxdeepin/deepin-sound-theme.git", "15.10.6"),
    "elementary": ("https://github.com/elementary/sound-theme.git", "1.1.0"),
    "yaru": ("https://github.com/ubuntu/yaru.git", "27.04.0ubuntu"),
    "uts": ("https://github.com/ubports/ubuntu-touch-sounds.git", "master"),
    "freedesktop": ("https://gitlab.freedesktop.org/xdg/xdg-sound-theme.git", "0.8"),
}

# set folder: (Name=, Comment=, source, credits, {file written: file in the source})
SETS = {
    "Ocean": ("Ocean", "KDE Plasma's sound theme: soft, designed as one set", "ocean",
              "Ocean Sound Theme by Guilherme Marçal Silva (2023-2026), KDE Plasma. CC BY-SA 4.0",
              {"bell": "ocean/stereo/bell-window-system.oga",
               "message-new-instant": "ocean/stereo/message-new-instant.oga",
               "message-new-email": "ocean/stereo/message-new-email.oga",
               "message-new-instant-email": "ocean/stereo/message-new-email.oga",
               "audio-volume-change": "ocean/stereo/audio-volume-change.oga",
               "desktop-login": "ocean/stereo/desktop-login.oga",
               "desktop-login-service-login": "ocean/stereo/service-login.oga",
               "device-added": "ocean/stereo/device-added.oga",
               "device-removed": "ocean/stereo/device-removed.oga",
               "power-plug": "ocean/stereo/power-plug.oga",
               "power-unplug": "ocean/stereo/power-unplug.oga",
               "battery-low": "ocean/stereo/battery-low.oga",
               "battery-caution": "ocean/stereo/battery-caution.oga",
               "complete": "ocean/stereo/completion-success.oga",
               "complete-outcome": "ocean/stereo/outcome-success.oga",
               "dialog-warning": "ocean/stereo/dialog-warning.oga",
               # not one of the events themer lists: used when Ocean is the set for everything else
               "dialog-error": "ocean/stereo/dialog-error.oga",
               "dialog-information": "ocean/stereo/dialog-information.oga",
               "dialog-question": "ocean/stereo/dialog-question.oga",
               "trash-empty": "ocean/stereo/trash-empty.oga",
               "desktop-logout": "ocean/stereo/desktop-logout.oga",
               "service-login": "ocean/stereo/service-login.oga",
               "service-logout": "ocean/stereo/service-logout.oga",
               "alarm-clock-elapsed": "ocean/stereo/alarm-clock-elapsed.oga",
               "phone-incoming-call": "ocean/stereo/phone-incoming-call.oga"}),
    "Deepin": ("Deepin", "deepin desktop's sounds: short and bright", "deepin",
               "deepin-sound-theme, UnionTech Software Technology Co., Ltd. GPL-3.0-or-later",
               {"bell": "stereo/dialog-error.wav",
                "message-new-instant": "stereo/message.wav",
                "audio-volume-change": "stereo/audio-volume-change.wav",
                "screen-capture": "stereo/screen-capture.wav",
                "screen-capture-shutter": "stereo/camera-shutter.wav",
                "screen-capture-complete": "stereo/screen-capture-complete.wav",
                "desktop-login": "stereo/desktop-login.wav",
                "device-added": "stereo/device-added.wav",
                "device-removed": "stereo/device-removed.wav",
                "power-plug": "stereo/power-plug.wav",
                "power-unplug": "stereo/power-unplug.wav",
                "battery-low": "stereo/power-unplug-battery-low.wav",
                "complete": "stereo/complete-copy.wav",
                "dialog-error": "stereo/dialog-error.wav",
                "trash-empty": "stereo/trash-empty.wav"}),
    "elementary": ("elementary", "elementary OS: light, natural sounds", "elementary",
                   "elementary sound theme. bell, audio-volume-change, dialog-information: CC0 (freesound.org "
                   "Adam_N, ianslattery; archive.org slack_sfx). dialog-warning: CC BY 4.0, notificationsounds.com",
                   {"bell": "elementary/stereo/bell.wav",
                    "audio-volume-change": "elementary/stereo/audio-volume-change.wav",
                    "message-new-instant": "elementary/stereo/dialog-information.oga",
                    "complete": "elementary/stereo/dialog-information.oga",
                    "dialog-warning": "elementary/stereo/dialog-warning.ogg"}),
    "Yaru": ("Yaru", "Ubuntu's own sounds", "yaru",
             "Yaru sounds by Mads Rosendahl (2018), Ubuntu. CC BY-SA 4.0",
             {n: f"sounds/src/stereo/{n}.oga" for n in (
                 "bell", "message-new-instant", "message-new-email", "audio-volume-change", "desktop-login",
                 "device-added", "device-removed", "power-plug", "power-unplug", "battery-low", "complete",
                 "dialog-warning", "dialog-error", "dialog-question", "trash-empty")}),
    "Ubuntu-Touch": ("Ubuntu Touch", "UBports' notification tones", "uts",
                     "ubuntu-touch-sounds (UBports): Slick, Rhodes, Amsterdam, Xylo by Canonical Ltd. (2013). "
                     "CC BY-SA 3.0",
                     {"bell-slick": "share/sounds/ubports/notifications/Slick.ogg",
                      "message-new-instant-rhodes": "share/sounds/ubports/notifications/Rhodes.ogg",
                      "message-new-instant-amsterdam": "share/sounds/ubports/notifications/Amsterdam.ogg",
                      "message-new-instant-xylo": "share/sounds/ubports/notifications/Xylo.ogg"}),
    "Freedesktop": ("Freedesktop", "The freedesktop.org default sounds", "freedesktop",
                    "freedesktop.org sound theme (xdg-sound-theme). CC BY 3.0 / CC BY-SA 3.0 / GPL-2; "
                    "see its CREDITS file for each sound",
                    {"bell": "stereo/bell.oga", "message-new-instant": "stereo/message-new-instant.oga",
                     "audio-volume-change": "stereo/audio-volume-change.oga",
                     "screen-capture": "stereo/screen-capture.oga", "desktop-login": "stereo/service-login.oga",
                     "device-added": "stereo/device-added.oga", "device-removed": "stereo/device-removed.oga",
                     "power-plug": "stereo/power-plug.oga", "power-unplug": "stereo/power-unplug.oga",
                     "complete": "stereo/complete.oga", "dialog-warning": "stereo/dialog-warning.oga"}),
}


def fetch(cache: Path, key: str) -> Path:
    url, ref = SOURCES[key]
    repo = cache / key
    if not (repo / ".git").exists():
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", url], check=True)
    subprocess.run(["git", "-C", str(repo), "fetch", "-q", "--depth", "1", "origin", ref], check=True)
    subprocess.run(["git", "-C", str(repo), "checkout", "-q", "FETCH_HEAD"], check=True)
    return repo


def levels(src: Path) -> tuple[float, float]:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(src), "-af",
                          "astats=measure_perchannel=none", "-f", "null", "-"], capture_output=True, text=True).stderr
    rms = float(re.search(r"RMS level dB: (-?[\d.]+|-inf)", out).group(1))
    peak = float(re.search(r"Peak level dB: (-?[\d.]+|-inf)", out).group(1))
    return rms, peak


def convert(src: Path, dest: Path) -> None:
    rms, peak = levels(src)
    gain = min(RMS - rms, PEAK - peak)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-af", f"volume={gain:.2f}dB",
                    "-ac", "2", "-ar", "48000", "-c:a", "libvorbis", "-q:a", "5", "-map_metadata", "-1", str(dest)],
                   check=True)


def main() -> int:
    cache = Path(sys.argv[1] if len(sys.argv) > 1 else Path.home() / ".cache/themer-dev/sounds").expanduser()
    cache.mkdir(parents=True, exist_ok=True)
    for folder, (name, comment, key, credit, files) in SETS.items():
        repo = fetch(cache, key)
        dest = OUT / folder
        shutil.rmtree(dest, ignore_errors=True)
        (dest / "stereo").mkdir(parents=True)
        (dest / "index.theme").write_text(
            f"[Sound Theme]\nName={name}\nComment={comment}\nInherits=freedesktop\nDirectories=stereo\n\n"
            "[stereo]\nOutputProfile=stereo\n")
        url, ref = SOURCES[key]
        lines = [f"{name}: {credit}", "", f"From {url} at {ref}, loudness-matched and converted to Ogg Vorbis",
                 "by dev/gen-sounds.py.", ""]
        for out_name, rel in files.items():
            convert(repo / rel, dest / "stereo" / f"{out_name}.oga")
            lines.append(f"stereo/{out_name}.oga  ←  {rel}")
        (dest / "CREDITS").write_text("\n".join(lines) + "\n")
        print(f"{folder}: {len(files)} sounds")
    return 0


if __name__ == "__main__":
    sys.exit(main())
