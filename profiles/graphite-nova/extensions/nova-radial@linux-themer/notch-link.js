// Talks to the notch when it's there. Without it these do nothing (flash() says so, so the
// caller can show a normal notification instead).

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const NOTCH = 'graphite-notch@linux-themer';
const ACTIVE = 1;       // ExtensionState.ACTIVE

function notch() {
    const ext = Main.extensionManager.lookup(NOTCH);
    return ext?.state === ACTIVE ? ext.stateObj : null;
}

// Something that goes on for a while (a timer): {icon, endsAt} beside the clock; null ends it.
export function setActivity(id, info) {
    notch()?.setActivity?.(id, info);
}

// A short message in the notch: {icon, title, subtitle, level, swatch}. True when it was shown.
export function flash(info) {
    return notch()?.flash?.(info) ?? false;
}
