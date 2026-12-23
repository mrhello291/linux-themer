// Nova motion (linux-themer profile "graphite-nova")
//
// One feel for everything that comes and goes: it rises a little into place, and leaves the
// same way. Windows are in windows.js, menus, Alt+Tab and the shell's dialogs in popups.js,
// the lock screen in lock.js. All of them keep GNOME's own bookkeeping and only change what's
// seen, so an app, a password or a click never waits for a motion of ours.
//
// It stays on while the screen is locked (metadata.json): the way out of the lock screen is
// one of its motions.

import {Extension, InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';

import {Lock} from './lock.js';
import {Popups} from './popups.js';
import {Windows} from './windows.js';

export default class NovaMotion extends Extension {
    enable() {
        this._injections = new InjectionManager();
        this._parts = [new Windows(), new Popups(this._injections), new Lock()];
    }

    disable() {
        this._injections.clear();
        this._parts.forEach(part => part.destroy());
        this._injections = this._parts = null;
    }
}
