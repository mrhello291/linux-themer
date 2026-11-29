// Graphite lock screen (linux-themer profile "graphite")
//
// No code: GNOME Shell loads stylesheet.css while this extension is enabled.
// user-theme has no "unlock-dialog" session mode, so the shell theme is
// unloaded while the screen is locked and the lock screen falls back to stock
// Yaru. This extension declares that mode, so its stylesheet stays loaded there.
//
// The lock screen's background is the desktop wallpaper, blurred by Blur My
// Shell's "Graphite lock" pipeline (extensions.d/blur-my-shell-pipelines.toml).

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

export default class GraphiteLockScreen extends Extension {
    enable() {}
    disable() {}
}
