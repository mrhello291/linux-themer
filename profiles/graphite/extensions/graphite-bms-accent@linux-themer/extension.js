// Graphite slate for Blur My Shell (linux-themer profile "graphite")
//
// No code: GNOME Shell loads stylesheet.css while this extension is enabled.
// St ranks extension stylesheets above the shell theme whatever the
// specificity, so where Blur My Shell paints widgets with the system accent,
// only another extension stylesheet can put Graphite's slate back. It keeps
// the "unlock-dialog" session mode because Blur My Shell runs on the lock
// screen too (its quick settings open there).

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

export default class GraphiteBmsAccent extends Extension {
    enable() {}
    disable() {}
}
