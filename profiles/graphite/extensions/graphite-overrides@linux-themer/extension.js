// Graphite overrides (linux-themer profile "graphite")
//
// No code: GNOME Shell loads stylesheet.css while this extension is enabled.
// It carries the Graphite styles a shell theme can't deliver:
//
// - The lock screen. user-theme has no "unlock-dialog" session mode, so the
//   shell theme is unloaded while the screen is locked and the lock screen
//   falls back to stock Yaru. This extension declares that mode, so its
//   stylesheet stays loaded there.
// - The accent over other extensions. St ranks extension stylesheets above
//   the shell theme whatever the specificity, so where Blur My Shell paints
//   widgets with the system accent, only another extension stylesheet can
//   put Graphite's slate back.

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

export default class GraphiteOverrides extends Extension {
    enable() {}
    disable() {}
}
