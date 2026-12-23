// Nova join (linux-themer profile "graphite-nova")
//
// Makes one window of several. Super+G gathers the windows of the app you're in, on this
// workspace, into the one in front. And a window that's dragged by its title bar to the right
// edge of another one, where the tabs live, becomes tabs there.
//
// Moving the tabs is the app's business: Nova's tab module (dev/tabs/nova-tabs.c) gives each
// window with tabs two actions, and this calls them over the session bus. A window without them
// is left alone. The app closes a window that has no tabs left.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const TAKE = 'nova-take', EXPECT = 'nova-expect';

const NEAR = 96;            // this close to the other window's right edge, inside it …
const OUTSIDE = 14;         // … or just past it
const TITLE_BAR = 48;       // the top is for the window's buttons
const LIST = 290;           // once the list is out, all of it holds the window
const SCREEN_EDGE = 17;     // here a dragged window is tiled
const REST_MS = 280;        // passing by isn't meant

const SHRINK_MS = 230, GROW_MS = 200, FLY_MS = 260;
const CARD_WIDTH = 220;
const PATIENCE_MS = 900;    // a window that's still there by then stays: the app had a reason

const {EASE_OUT_QUAD, EASE_OUT_CUBIC, EASE_IN_CUBIC} = Clutter.AnimationMode;
const HELD = Clutter.ModifierType.BUTTON1_MASK | Clutter.ModifierType.BUTTON2_MASK | Clutter.ModifierType.BUTTON3_MASK;
// with these held, Ubuntu's tiling does something of its own with the window
const TILING = Clutter.ModifierType.CONTROL_MASK | Clutter.ModifierType.MOD1_MASK;
const UNCONSTRAINED = 1024; // a flag that can come with any grab

// --- the app's side --------------------------------------------------------------------------

function ask(window, method, args, reply = null) {
    return new Promise((resolve, reject) => {
        Gio.DBus.session.call(window.get_gtk_unique_bus_name(), window.get_gtk_window_object_path(),
            'org.gtk.Actions', method, args, reply && new GLib.VariantType(reply),
            Gio.DBusCallFlags.NO_AUTO_START, 2000, null, (bus, result) => {
                try {
                    resolve(bus.call_finish(result));
                } catch (e) {
                    reject(e);
                }
            });
    });
}

async function takesTabs(window) {
    try {
        await ask(window, 'Describe', new GLib.Variant('(s)', [TAKE]), '((bgav))');
        return true;
    } catch {
        return false;           // another kind of app or window, or Nova's tabs aren't in it
    }
}

const act = (window, action, parameter) =>
    ask(window, 'Activate', new GLib.Variant('(sava{sv})', [action, [parameter], {}]));

const idOf = window => parseInt(window.get_gtk_window_object_path().split('/').pop());

// --- windows ---------------------------------------------------------------------------------

function appWindow(window) {
    while (window?.get_transient_for())
        window = window.get_transient_for();
    return window?.get_window_type() === Meta.WindowType.NORMAL &&
        window.get_gtk_unique_bus_name() && window.get_gtk_window_object_path() ? window : null;
}

// The other windows of the same running app that are on this workspace, the oldest first
function siblings(window) {
    const workspace = global.workspace_manager.get_active_workspace();
    return global.get_window_actors().map(actor => actor.meta_window).filter(other =>
        other !== window && appWindow(other) === other &&
        other.get_gtk_unique_bus_name() === window.get_gtk_unique_bus_name() &&
        other.get_gtk_application_object_path() === window.get_gtk_application_object_path() &&
        other.located_on_workspace(workspace))
        .sort((a, b) => a.get_stable_sequence() - b.get_stable_sequence());
}

function restore(actor, ms = GROW_MS) {
    actor.remove_all_transitions();
    actor.ease({
        scale_x: 1, scale_y: 1, translation_x: 0, translation_y: 0, opacity: 255,
        duration: ms, mode: EASE_OUT_CUBIC,
        onComplete: () => actor.set_pivot_point(0, 0),
    });
}

// --- a window being dragged --------------------------------------------------------------------

class Drag {
    constructor(window, others, onOver) {
        this._window = window;
        this._actor = window.get_compositor_private();
        this._takers = new Set();
        this._cursor = global.backend.get_cursor_tracker();
        this._near = null;          // the window the pointer rests at
        this._over = null;          // the one that has opened its list
        this._restId = 0;
        this._ended = false;

        takesTabs(window).then(ok => ok && Promise.all(others.map(async other => {
            if (!await takesTabs(other) || this._ended)
                return;
            this._takers.add(other);
            other.connectObject('unmanaging', () => {
                this._takers.delete(other);
                this._follow();
            }, this);
        }))).then(() => this._follow()).catch(logError);
        this._cursor.connectObject('position-invalidated', () => this._follow(), this);
        window.connectObject('unmanaging', () => {
            this._actor = null;     // GNOME's from here on
            onOver();
        }, this);
    }

    // The window whose tabs are where the pointer is, if nothing else lies over that spot
    _target(x, y) {
        const area = Main.layoutManager.getWorkAreaForMonitor(global.display.get_current_monitor());
        if (x >= area.x + area.width - SCREEN_EDGE || y <= area.y + SCREEN_EDGE || y >= area.y + area.height - SCREEN_EDGE)
            return null;
        for (const actor of global.get_window_actors().reverse()) {
            const window = actor.meta_window;
            if (window === this._window || !actor.visible || window.minimized || window.is_override_redirect())
                continue;
            const frame = window.get_frame_rect(), right = frame.x + frame.width;
            if (y < frame.y || y >= frame.y + frame.height || x < frame.x || x >= right + OUTSIDE)
                continue;
            const width = window === this._over ? LIST : Math.min(NEAR, frame.width / 3);
            if (this._takers.has(window) && x >= right - width && y >= frame.y + TITLE_BAR)
                return window;
            if (x < right)
                return null;
        }
        return null;
    }

    _follow() {
        if (this._ended || !this._takers.size && !this._near)
            return;
        const [x, y, modifiers] = global.get_pointer();
        const target = modifiers & TILING ? null : this._target(x, y);
        this._card?.set_position(...this._cardAt(x, y));
        if (target === this._near)
            return;
        this._near = target;
        this._rest(false);
        this._leave();
        if (target)
            this._rest(true);
    }

    _rest(on) {
        if (this._restId)
            GLib.source_remove(this._restId);
        this._restId = !on ? 0 : GLib.timeout_add(GLib.PRIORITY_DEFAULT, REST_MS, () => {
            this._restId = 0;
            this._arrive();
            return GLib.SOURCE_REMOVE;
        });
    }

    // The other window makes room, and this one turns into a card
    _arrive() {
        this._over = this._near;
        act(this._over, EXPECT, new GLib.Variant('b', true)).catch(logError);

        const [x, y] = global.get_pointer(), actor = this._actor;
        const small = Math.min(1, CARD_WIDTH / actor.width);
        actor.remove_all_transitions();
        actor.set_pivot_point((x - actor.x) / actor.width, (y - actor.y) / actor.height);
        actor.ease({scale_x: small, scale_y: small, opacity: 0, duration: SHRINK_MS, mode: EASE_OUT_CUBIC});

        this._dropCard();
        const app = Shell.WindowTracker.get_default().get_window_app(this._window);
        this._card = new St.BoxLayout({style_class: 'nova-join-card', opacity: 0, scale_x: 1.25, scale_y: 1.25});
        this._card.set_pivot_point(0.5, 0.5);
        if (app)
            this._card.add_child(new St.Icon({gicon: app.get_icon(), y_align: Clutter.ActorAlign.CENTER}));
        this._card.add_child(new St.Label({text: this._window.title ?? '', y_align: Clutter.ActorAlign.CENTER}));
        Main.layoutManager.uiGroup.add_child(this._card);
        this._card.set_position(...this._cardAt(x, y));
        this._card.ease({opacity: 255, scale_x: 1, scale_y: 1, duration: SHRINK_MS, mode: EASE_OUT_CUBIC});
    }

    _cardAt(x, y) {
        const [, width] = this._card.get_preferred_width(-1);
        const [, height] = this._card.get_preferred_height(-1);
        return [Math.round(x - Math.min(width / 2, 90)), Math.round(y - height / 2)];
    }

    _dropCard(way = {}) {
        const card = this._card;
        this._card = null;
        card?.remove_all_transitions();
        card?.ease({opacity: 0, scale_x: 0.9, scale_y: 0.9, duration: 150, mode: EASE_OUT_QUAD, ...way,
            onStopped: () => card.destroy()});
    }

    // Moved on: it's a window again
    _leave() {
        if (!this._over)
            return;
        if (this._takers.has(this._over))
            act(this._over, EXPECT, new GLib.Variant('b', false)).catch(logError);
        this._over = null;
        this._dropCard();
        if (this._actor)
            restore(this._actor);
    }

    // The window was let go, or the move given up. Gives the window to become part of, if any
    end(givenUp) {
        const over = givenUp || !this._actor ? null : this._over;
        this._rest(false);
        if (over)
            this._dropCard({scale_x: 1, scale_y: 1});
        else
            this._leave();
        this._ended = true;
        this._window.disconnectObject(this);
        this._cursor.disconnectObject(this);
        for (const other of this._takers)
            other.disconnectObject(this);
        return over;
    }
}

// --- the extension --------------------------------------------------------------------------------

export default class NovaJoin extends Extension {
    enable() {
        this._drag = null;
        this._waiting = new Map();      // windows on their way into another one, by their actor
        this._gathering = false;
        global.display.connectObject(
            'grab-op-begin', (_, window, op) => this._begin(window, op),
            'grab-op-end', () => this._end(), this);
        Main.wm.addKeybinding('gather-windows', this.getSettings(), Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
            Shell.ActionMode.NORMAL, () => this._gather().catch(logError));
    }

    disable() {
        Main.wm.removeKeybinding('gather-windows');
        global.display.disconnectObject(this);
        this._drag?.end(true);
        this._drag = null;
        for (const window of [...this._waiting.keys()])
            this._stay(window);
        this._waiting = null;
    }

    _begin(window, op) {
        this._drag?.end(true);
        this._drag = null;
        if ((op & ~UNCONSTRAINED) !== Meta.GrabOp.MOVING || appWindow(window) !== window || this._waiting.has(window))
            return;
        const others = siblings(window).filter(other => !other.minimized && !this._waiting.has(other));
        if (others.length)
            this._drag = new Drag(window, others, () => {
                this._drag?.end(true);
                this._drag = null;
            });
    }

    _end() {
        const drag = this._drag;
        this._drag = null;
        if (!drag)
            return;
        // Escape ends a move as well, with the button still down
        const over = drag.end((global.get_pointer()[2] & HELD) !== 0);
        if (over)
            this._join([drag._window], over, true).catch(logError);
    }

    async _gather() {
        const front = appWindow(global.display.focus_window);
        if (!front || this._gathering || this._drag)
            return;
        this._gathering = true;
        try {
            const others = siblings(front).filter(other => !this._waiting.has(other));
            if (!others.length || !await takesTabs(front))
                return;
            const able = await Promise.all(others.map(takesTabs));
            const coming = others.filter((other, i) => able[i] && other.get_compositor_private());
            if (coming.length && this._waiting) {
                await Promise.all(coming.map(window => this._fly(window, front)));
                await this._join(coming, front, false);
            }
        } finally {
            this._gathering = false;
        }
    }

    // Towards the edge where the tabs are
    _fly(window, front) {
        const actor = window.get_compositor_private();
        if (!actor.visible || window.minimized)
            return Promise.resolve();
        const from = window.get_frame_rect(), to = front.get_frame_rect();
        this._wait(window);
        actor.remove_all_transitions();
        actor.set_pivot_point(0.5, 0.5);
        return new Promise(resolve => actor.ease({
            translation_x: to.x + to.width - CARD_WIDTH / 2 - (from.x + from.width / 2),
            translation_y: to.y + to.height / 2 - (from.y + from.height / 2),
            scale_x: CARD_WIDTH / actor.width, scale_y: CARD_WIDTH / actor.width, opacity: 0,
            duration: FLY_MS, mode: EASE_IN_CUBIC,
            onStopped: () => resolve(),
        }));
    }

    async _join(windows, front, follow) {
        windows.forEach(window => this._wait(window));
        if (follow)
            front.activate(global.get_current_time());
        try {
            await act(front, TAKE, new GLib.Variant('(aub)', [windows.map(idOf), follow]));
        } catch (e) {
            logError(e);
        }
        for (const window of windows) {
            const waiting = this._waiting?.get(window);
            if (waiting)
                waiting.id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, PATIENCE_MS, () => {
                    waiting.id = 0;
                    this._stay(window);
                    return GLib.SOURCE_REMOVE;
                });
        }
    }

    // Until the app closes it
    _wait(window) {
        if (this._waiting.has(window))
            return;
        this._waiting.set(window, {id: 0});
        window.connectObject('unmanaging', () => this._forget(window), this);
    }

    _forget(window) {
        const waiting = this._waiting?.get(window);
        if (waiting?.id)
            GLib.source_remove(waiting.id);
        this._waiting?.delete(window);
        window.disconnectObject(this);
    }

    // It wasn't closed after all, so it has to be seen again
    _stay(window) {
        this._forget(window);
        const actor = window.get_compositor_private();
        if (actor)
            restore(actor);
    }
}
