// Nova motion (linux-themer profile "graphite-nova")
//
// GNOME opens a window by growing it from a dot at its bottom edge, and closes it by
// shrinking it to 80%. This replaces both with a short lift: the window comes in from
// slightly smaller and lower, and leaves the same way. Minimising is left alone.
//
// GNOME's window manager decides which windows are animated, and does everything else a
// window appearing involves. This only takes over the motion, for windows it has already
// started one for: it runs right after GNOME's own handler, takes the window off GNOME's
// list (so GNOME's motion ending means nothing), and reports back when its own is done.

import Clutter from 'gi://Clutter';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const OPEN = {scale: 0.94, lower: 18, ms: 250, mode: Clutter.AnimationMode.EASE_OUT_QUINT};
const CLOSE = {scale: 0.95, lower: 12, ms: 170, mode: Clutter.AnimationMode.EASE_IN_CUBIC};

export default class NovaMotion extends Extension {
    enable() {
        this._opening = new Set();
        this._closing = new Set();
        global.window_manager.connectObject(
            'map', (wm, actor) => this._open(wm, actor).catch(logError),
            'destroy', (wm, actor) => this._close(wm, actor),
            'kill-window-effects', (wm, actor) => {
                this._opened(wm, actor);
                this._closed(wm, actor);
            }, this);
    }

    disable() {
        global.window_manager.disconnectObject(this);
        // a window left half open or half closed would stay that way
        for (const actor of [...this._opening])
            this._opened(global.window_manager, actor);
        for (const actor of [...this._closing])
            this._closed(global.window_manager, actor);
        this._opening = null;
        this._closing = null;
    }

    async _open(wm, actor) {
        if (!Main.wm._mapping.delete(actor))
            return;                             // GNOME isn't animating this one
        this._opening.add(actor);
        actor.set_pivot_point(0.5, 0.5);
        actor.set({scale_x: OPEN.scale, scale_y: OPEN.scale, translation_y: OPEN.lower, opacity: 0});
        // GNOME waits for the overview to close here, then starts its motion; ours has to
        // start after that to replace it
        await Main.wm._waitForOverviewToHide();
        await null;
        if (!this._opening?.has(actor))
            return;
        actor.ease({
            scale_x: 1, scale_y: 1, translation_y: 0, opacity: 255,
            duration: OPEN.ms, mode: OPEN.mode,
            onStopped: () => this._opened(wm, actor),
        });
    }

    _opened(wm, actor) {
        if (!this._opening?.delete(actor))
            return;
        actor.remove_all_transitions();
        actor.set_pivot_point(0, 0);
        actor.set({scale_x: 1, scale_y: 1, translation_y: 0, opacity: 255});
        wm.completed_map(actor);
    }

    _close(wm, actor) {
        if (!Main.wm._destroying.delete(actor))
            return;
        this._closing.add(actor);
        // GNOME ends an attached dialog's motion when its window goes; so does this
        const parent = actor.meta_window.is_attached_dialog() ? actor.meta_window.get_transient_for() : null;
        parent?.disconnectObject(actor);
        parent?.connectObject('unmanaged', () => this._closed(wm, actor), actor);
        actor.remove_all_transitions();
        actor.set_pivot_point(0.5, 0.5);
        actor.ease({
            scale_x: CLOSE.scale, scale_y: CLOSE.scale, translation_y: CLOSE.lower, opacity: 0,
            duration: CLOSE.ms, mode: CLOSE.mode,
            onStopped: () => this._closed(wm, actor),
        });
    }

    _closed(wm, actor) {
        if (!this._closing?.delete(actor))
            return;
        actor.remove_all_transitions();
        actor.meta_window?.get_transient_for()?.disconnectObject(actor);
        wm.completed_destroy(actor);
    }
}
