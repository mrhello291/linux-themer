// The top bar as three drops of frosted glass, one behind each of its boxes: the workspaces
// on the left, the clock in the middle, tray and system icons on the right. The outer two come
// out of the corners of the screen and hang from its sides as well as from its top.
//
// None of them is there until the pointer comes near, or until it has something to show. On
// the bare desktop coming close to the top edge is enough. With a window there the middle one
// waits for a touch of the edge itself and the sides for a push against it.
//
// Its shortcut calls out all three for a moment, wherever the pointer is.
//
// A part is out for as long as something holds it ('pointer', 'menu', 'overview', ...).
// The bar takes no room from windows: they use the full height of the screen.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import * as Layout from 'resource:///org/gnome/shell/ui/layout.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {OFF} from './liquid.js';

export const HEIGHT = 36;       // of a part that's out; the buttons in it are as tall (stylesheet)
export const BEYOND = 60;       // how far the glass of the outer two goes on outside the screen
const RADIUS = 18;              // half the height: no straight side is left, so nothing has a corner
const ROUND = 44;               // of the outer two while they swell out of their corner
const PAD = 6;
const SLACK = 6;                // the clock's width changes by a pixel or two every second
const NEAR = 40;                // how close to the edge calls a part out on the bare desktop
const TOUCH = 4;                // and with a window there
const LEAVE_MS = 320;
const SUMMON_MS = 4000;         // how long the shortcut keeps it: a look, or the way there with the pointer
const DEBOUNCE_MS = 70;
const PRESSURE = 36;
const PRESSURE_MS = 450;
const SIDE = 0.3;               // of the screen's width belongs to each side

const WINDOWS = new Set([
    Meta.WindowType.NORMAL, Meta.WindowType.DIALOG, Meta.WindowType.MODAL_DIALOG,
    Meta.WindowType.TOOLBAR, Meta.WindowType.UTILITY, Meta.WindowType.SPLASHSCREEN,
]);

class Part {
    constructor(name, box, drop) {
        this.name = name;
        this.box = box;
        this.drop = drop;
        this.holds = new Set();
        this.width = 0;         // of what's in it, padding included
        this.out = null;        // unknown at first, so the first look at it always acts
    }
}

export class Bar {
    constructor(injections, liquid, {onCentre} = {}) {
        this._injections = injections;
        this._liquid = liquid;
        this._onCentre = onCentre ?? (() => {});
        this._guest = null;
        this._quiet = false;        // the notch goes back empty after a message, without the clock
        this._covered = {left: false, centre: false, right: false};
        this._windows = new Map();
        this._leaveId = 0;
        this._lookId = 0;
        this._summonId = 0;
        this._cursor = global.backend.get_cursor_tracker();
        this._pointed = null;       // a button lit up by the glass next to it
        this._mixing = false;       // windows are always drawn together with what's above them

        const {panel} = Main;
        this.left = new Part('left', panel._leftBox, liquid.drop());
        this.centre = new Part('centre', panel._centerBox, liquid.drop());
        this.right = new Part('right', panel._rightBox, liquid.drop());
        this.parts = [this.left, this.centre, this.right];
    }

    get monitor() {
        return Main.layoutManager.primaryMonitor;
    }

    // -- What the rest of the notch uses ------------------------------------------------

    hold(part, reason, on) {
        if (on === part.holds.has(reason))
            return;
        part.holds[on ? 'add' : 'delete'](reason);
        this._sync(part);
        this._shine();
    }

    partOf(actor) {
        return this.parts.find(part => part.box.contains(actor)) ?? null;
    }

    // Something else to show in the notch instead of the clock: {actor, width}, or null
    wear(guest) {
        this._quiet = !guest && !!this._guest;
        this._guest = guest;
        this.hold(this.centre, 'guest', !!guest);
        this._sync(this.centre, true);
    }

    // The shortcut: all of it for a moment, or away again when pressed once more. What the pointer
    // is on or a menu hangs from by then stays.
    summon() {
        const on = !this._summonId;
        if (on && this.monitor?.inFullscreen)
            return;
        if (this._summonId)
            GLib.source_remove(this._summonId);
        this._summonId = on ? GLib.timeout_add(GLib.PRIORITY_DEFAULT, SUMMON_MS, () => {
            this._summonId = 0;
            this._holdAll('summon', false);
            return GLib.SOURCE_REMOVE;
        }) : 0;
        this._holdAll('summon', on);
    }

    // Where the notch ends, once it's still
    get bottom() {
        return this.centre.out ? HEIGHT : 0;
    }

    get span() {
        return this.centre.out ? this._shape(this.centre).width : 0;
    }

    // No window where the notch comes out
    get bare() {
        return !this._covered.centre;
    }

    // What's in a part, centred on its ink
    get rest() {
        return Math.round((HEIGHT - Main.panel.height) / 2);
    }

    // -- On and off ---------------------------------------------------------------------

    enable() {
        const {layoutManager, overview, panel} = Main;
        layoutManager.removeChrome(layoutManager.panelBox);
        layoutManager.addChrome(layoutManager.panelBox, {affectsStruts: false, trackFullscreen: true});
        layoutManager.uiGroup.set_child_above_sibling(layoutManager.panelBox, this._liquid.actor);
        panel.add_style_class_name('nova-ink-bar');
        panel.reactive = false;                 // what isn't ink belongs to the window below

        for (const part of this.parts) {
            part.drop.moved = () => this._carry(part);
            part.box.connectObject('notify::allocation', () => {
                this._measure(part);
                this._shine();          // the button under the pointer may have moved
            }, this);
        }
        this._sensors = Object.fromEntries(this.parts.map(part => {
            const sensor = new Clutter.Actor({name: `nova-touch-${part.name}`, reactive: true});
            const press = (_actor, event) => this._press(part, event);
            const point = (_actor, event) => this._point(this._nearest(part, event));
            sensor.connect('enter-event', (actor, event) => {
                this._touched(part);
                point(actor, event);
                return Clutter.EVENT_PROPAGATE;
            });
            sensor.connect('motion-event', point);
            sensor.connect('leave-event', () => this._point(null));
            sensor.connect('button-press-event', press);
            sensor.connect('touch-event', (actor, event) =>
                event.type() === Clutter.EventType.TOUCH_BEGIN ? press(actor, event) : Clutter.EVENT_PROPAGATE);
            layoutManager.addChrome(sensor, {trackFullscreen: true});
            layoutManager.uiGroup.set_child_below_sibling(sensor, this._liquid.actor);
            return [part.name, sensor];
        }));

        // While the screen is recorded or shared, its button stays in sight
        for (const role of ['screenRecording', 'screenSharing']) {
            const button = panel.statusArea[role];
            const sync = () => this.hold(this.right, role, button.visible);
            button?.connectObject('notify::visible', sync, this);
            if (button)
                sync();
        }

        // The shortcuts for the menus call out the part they hang from
        for (const [method, part] of [['toggleQuickSettings', this.right], ['toggleCalendar', this.centre]]) {
            const bar = this;
            this._injections.overrideMethod(panel.constructor.prototype, method, original => function () {
                bar.hold(part, 'shortcut', true);
                original.call(this);
                bar.hold(part, 'shortcut', false);
            });
        }
        // Ctrl+Alt+Tab to the top bar: all of it, for as long as the keyboard is in it
        const group = Main.ctrlAltTabManager._items.find(item => item.root === panel);
        if (group) {
            group.focusCallback = () => {
                this._holdAll('focus', true);
                panel.navigate_focus(null, 0, false);
            };
            this._group = group;
        }
        global.stage.connectObject('notify::key-focus', () => {
            if (!this.parts.some(part => part.holds.has('focus')))
                return;
            const focus = global.stage.key_focus;
            if (!focus || !panel.contains(focus))
                this._holdAll('focus', false);
            this._shine();
        }, this);

        overview.connectObject(
            'showing', () => this._holdAll('overview', true),
            'hidden', () => {
                this._holdAll('overview', false);
                this._lookSoon(0);
            }, this);
        global.display.connectObject(
            'window-created', (_d, window) => {
                this._follow(window);
                this._lookSoon();
            },
            'restacked', () => this._lookSoon(),
            'in-fullscreen-changed', () => this._mix(!this.monitor?.inFullscreen), this);
        global.workspace_manager.connectObject('active-workspace-changed', () => this._lookSoon(), this);
        layoutManager.connectObject('monitors-changed', () => {
            this._barrierOff();
            this._barrierOn();
            this.parts.forEach(part => this._sync(part, true));
            this._mix(!this.monitor?.inFullscreen);
            this._lookSoon();
        }, this);

        global.get_window_actors().forEach(actor => this._follow(actor.meta_window));
        this._barrierOn();
        this._mix(!this.monitor?.inFullscreen);
        if (overview.visible)
            this._holdAll('overview', true);
        this._look();
        this.parts.forEach(part => this._sync(part, true));
    }

    disable() {
        for (const id of [this._leaveId, this._lookId, this._summonId]) {
            if (id)
                GLib.source_remove(id);
        }
        this._leaveId = this._lookId = this._summonId = 0;
        this._watch(false);
        this._barrierOff();
        this._mix(false);
        const {layoutManager, overview, panel} = Main;
        for (const source of [global.stage, global.display, global.workspace_manager, layoutManager, overview])
            source.disconnectObject(this);
        for (const role of ['screenRecording', 'screenSharing'])
            panel.statusArea[role]?.disconnectObject(this);
        for (const window of [...this._windows.keys()])
            this._unfollow(window);
        if (this._group)
            delete this._group.focusCallback;
        this._group = null;
        this._liquid.shine(null);
        this._point(null);
        for (const sensor of Object.values(this._sensors)) {
            layoutManager.removeChrome(sensor);
            sensor.destroy();
        }
        for (const {box, drop} of this.parts) {
            drop.moved = null;
            box.disconnectObject(this);
            box.remove_all_transitions();
            box.set({opacity: 255, translation_y: 0});
            box.show();
        }
        panel.remove_style_class_name('nova-ink-bar');
        panel.reactive = true;
        layoutManager.removeChrome(layoutManager.panelBox);
        layoutManager.addChrome(layoutManager.panelBox, {affectsStruts: true, trackFullscreen: true});
    }

    _holdAll(reason, on) {
        this.parts.forEach(part => this.hold(part, reason, on));
    }

    // -- The shapes ---------------------------------------------------------------------

    _measure(part) {
        if (!part.box.visible)
            return;
        const width = part.box.get_preferred_width(-1)[1];
        if (Math.abs(width - part.width) <= SLACK && part.width)
            return;
        part.width = width;
        this._sync(part, true);
    }

    // The part when it's out
    _shape(part) {
        const screen = this.monitor?.width ?? 0;
        if (part === this.centre) {
            const width = this._guest?.width ?? part.width + 2 * PAD;
            return {middle: screen / 2, width: Math.ceil(width / 2) * 2};
        }
        return this._corner(part, part.width + PAD);
    }

    // Glass out of the corner of the screen, so far along its top
    _corner(part, far) {
        const width = far + BEYOND, middle = (far - BEYOND) / 2;
        return {width, middle: part === this.left ? middle : (this.monitor?.width ?? 0) - middle};
    }

    _sync(part, always = false) {
        const out = part.holds.size > 0;
        if (!this.monitor || (out === part.out && !always))
            return;
        const turned = out !== part.out;
        part.out = out;
        if (out) {
            part.box.show();
            part.width = part.box.get_preferred_width(-1)[1];
            if (part === this.centre)
                this._quiet = false;
        }

        const {drop} = part, shape = this._shape(part), centre = part === this.centre;
        if (out) {
            // it starts as a small drop behind the edge, or behind the corner, and widens as it
            // comes down
            if (!drop.on) {
                const start = centre ? {middle: shape.middle, width: 90, radius: RADIUS}
                    : {...this._corner(part, 0), radius: ROUND};
                drop.place({...start, top: OFF - 40, bottom: OFF, melt: 28});
            }
            drop.flow({radius: RADIUS}, {speed: 9, damping: 1});
            drop.flow(shape, centre ? {speed: 18, damping: 0.68} : {speed: 16, damping: 0.74});
            drop.flow({bottom: HEIGHT}, centre ? {speed: 20, damping: 0.6} : {speed: 21, damping: 0.58});
        } else if (drop.on) {
            drop.flow(centre ? {width: shape.width * 0.55} : {...this._corner(part, part.width * 0.4), radius: ROUND},
                {speed: 14, damping: 1});
            drop.flow({bottom: OFF}, {speed: 17, damping: 1, leaves: true, arrived: () => {
                drop.off();
                part.box.hide();
            }});
        } else {
            part.box.hide();
        }
        if (centre && turned)
            this._onCentre();
        this._watch(this.parts.some(p => p.out));
        this._shine();
        this._place();
    }

    // Every frame: what's in a part goes where its ink goes, and is only seen on ink
    _carry(part) {
        const {box, drop} = part;
        const missing = Math.max(HEIGHT - drop.bottom.value, 0);
        let opacity = Math.max(0, 1 - missing / 16) * drop.veil;
        if (part === this.centre) {
            const room = Math.max(0, 1 - Math.max(0, this._shape(part).width - drop.width.value) / 90);
            opacity *= room;
            if (this._guest)
                this._guest.actor.set({opacity: 255 * opacity, translation_y: drop.bottom.value - HEIGHT});
            if (this._guest || this._quiet)
                opacity = 0;
        } else {
            const [near, far] = part === this.left ? [drop.right, part.width] : [-drop.left, part.width - this.monitor.width];
            opacity *= Math.max(0, 1 - Math.max(0, far - near) / 60);
        }
        box.set({opacity: Math.round(255 * opacity), translation_y: this.rest + drop.bottom.value - HEIGHT});
    }

    // What the pointer or the keyboard is on lights up: in the corners one button, as far as it
    // takes clicks, and the whole of the notch, which is one thing. It's the glass that gets
    // lighter, from the top edge down, and not a box around an icon. With something hanging from
    // a part the two are one piece, and it stays as it is.
    _shine() {
        const [x, y] = global.get_pointer(), focus = global.stage.key_focus;
        const keys = part => part.holds.has('focus') && focus;
        const lit = this.monitor && this.parts.find(part => part.out &&
            !part.holds.has('menu') && !part.holds.has('media') && !(part === this.centre && this._guest) &&
            (keys(part) ? part.box.contains(focus) : this._on(part, x, y)));
        const place = lit && this._stretch(lit, keys(lit) ? button => button.contains(focus) : x);
        this._liquid.shine(place || null, HEIGHT);
    }

    // The stretch of a part's glass that belongs to one of its buttons: half way to the next one
    // on either side, and to the end of the glass where there's none
    _stretch(part, which) {
        const {middle, width} = this._shape(part);
        const all = {from: middle - width / 2 - 30, to: middle + width / 2 + 30};
        if (part === this.centre)
            return all;
        const buttons = this._buttons(part);
        const at = typeof which === 'function' ? buttons.findIndex(({button}) => which(button)) : this._closest(buttons, which);
        if (at < 0)
            return null;
        const {left, right} = buttons[at], {x} = this.monitor, before = buttons[at - 1], after = buttons[at + 1];
        return {
            from: before ? (before.right + left) / 2 - x : all.from,
            to: after ? (right + after.left) / 2 - x : all.to,
        };
    }

    _on(part, x, y) {
        const {middle, width} = this._shape(part), {monitor} = this;
        return y >= monitor.y && y < monitor.y + HEIGHT && Math.abs(x - monitor.x - middle) <= width / 2 + PAD;
    }

    // -- Who touches it -----------------------------------------------------------------

    // The stretch of the top edge that belongs to a part, and how close to it counts
    _zone(part) {
        const {width} = this.monitor, side = width * SIDE;
        const depth = this._covered[part.name] ? TOUCH : NEAR;
        if (part === this.left)
            return {from: 0, to: side, depth};
        if (part === this.right)
            return {from: width - side, to: width, depth};
        // over a window only where the notch is going to be: the rest is somebody's tabs
        const half = this._covered.centre ? Math.max(this._shape(part).width / 2, 90) : width / 2 - side;
        return {from: width / 2 - half, to: width / 2 + half, depth};
    }

    _place() {
        const {monitor, _sensors: sensors} = this;
        if (!monitor || !sensors)
            return;
        for (const part of this.parts) {
            const sensor = sensors[part.name];
            if (part.out) {             // all of its glass, for what misses the buttons on it
                const {middle, width} = this._shape(part);
                const from = Math.max(0, middle - width / 2), to = Math.min(monitor.width, middle + width / 2);
                sensor.set_position(monitor.x + from, monitor.y);
                sensor.set_size(to - from, HEIGHT);
                continue;
            }
            const {from, to, depth} = this._zone(part);
            // Under a window's title bar the sides wait for a push against the edge instead (the
            // barrier): a touch there is more often meant for the window's tabs or buttons.
            const on = part === this.centre || !this._covered[part.name];
            sensor.set_position(monitor.x + Math.round(from), monitor.y);
            sensor.set_size(on ? Math.round(to - from) : 0, on ? depth : 0);
        }
    }

    // The buttons on a part, from left to right
    _buttons(part) {
        return part.box.get_children().map(container => container.child)
            .filter(button => button?.reactive && button.mapped && button.width > 0)
            .map(button => {
                const [left] = button.get_transformed_position();
                return {button, left, right: left + button.width};
            })
            .sort((a, b) => a.left - b.left);
    }

    // The one at a place, or the nearest. On the pixel two of them share, a click may go to either
    _closest(buttons, x) {
        const off = ({left, right}) => Math.max(left - x, x - right, 0);
        return buttons.reduce((best, button, i) => best < 0 || off(button) <= off(buttons[best]) ? i : best, -1);
    }

    // What's on a part's glass but not on a button is meant for the nearest one: right in the
    // corner of the screen, or above them while the glass still wobbles
    _nearest(part, event) {
        if (!part.out || part === this.centre && this._guest)
            return null;
        const buttons = this._buttons(part);
        return buttons[this._closest(buttons, event.get_coords()[0])]?.button ?? null;
    }

    _point(button) {
        if (button !== this._pointed) {
            this._pointed?.set_hover(false);
            this._pointed?.disconnectObject(this);
            this._pointed = button;
            button?.connectObject('destroy', () => (this._pointed = null), this);
            button?.set_hover(true);
        }
        return Clutter.EVENT_PROPAGATE;
    }

    _press(part, event) {
        const button = this._nearest(part, event);
        if (!button || button.event(event, false))
            return Clutter.EVENT_STOP;
        if (button !== Main.panel.statusArea.activities)
            button.menu?.toggle();
        else if (Main.overview.shouldToggleByCornerOrButton())
            Main.overview.toggle();
        return Clutter.EVENT_STOP;
    }

    _touched(part) {
        if (this.monitor?.inFullscreen || Main.modalCount > 0 && !Main.overview.visible)
            return;
        this.hold(part, 'pointer', true);
    }

    _watch(on) {
        if (on && !this._cursorId) {
            this._cursorId = this._cursor.connect('position-invalidated', () => this._onPointer());
        } else if (!on && this._cursorId) {
            this._cursor.disconnect(this._cursorId);
            this._cursorId = 0;
        }
    }

    _near(part) {
        const [x, y] = global.get_pointer(), {monitor} = this;
        if (!monitor || y > monitor.y + HEIGHT + 14 || y < monitor.y)
            return false;
        const {middle, width} = this._shape(part), at = x - monitor.x;
        if (Math.abs(at - middle) < width / 2 + 36)
            return true;
        // still along the edge where it was called out, on the way to it
        const {from, to, depth} = this._zone(part);
        return y < monitor.y + depth + 10 && at >= from - 2 && at <= to + 2;
    }

    _onPointer() {
        this._shine();
        const [x, y] = global.get_pointer();
        for (const part of this.parts) {        // out for another reason, and now looked at
            if (part.out && !part.holds.has('pointer') && this.monitor && this._on(part, x, y))
                this._touched(part);
        }
        const held = this.parts.filter(part => part.holds.has('pointer'));
        if (held.every(part => this._near(part))) {
            if (this._leaveId)
                GLib.source_remove(this._leaveId);
            this._leaveId = 0;
            return;
        }
        this._leaveId ||= GLib.timeout_add(GLib.PRIORITY_DEFAULT, LEAVE_MS, () => {
            this._leaveId = 0;
            for (const part of this.parts) {
                if (!this._near(part))
                    this.hold(part, 'pointer', false);
            }
            return GLib.SOURCE_REMOVE;
        });
    }

    _barrierOn() {
        const {monitor} = this;
        if (!monitor)
            return;
        this._pressure = new Layout.PressureBarrier(PRESSURE, PRESSURE_MS, Shell.ActionMode.NORMAL);
        this._pressure.connectObject('trigger', () => {
            const x = (global.get_pointer()[0] - monitor.x) / monitor.width;
            this._touched(x < SIDE ? this.left : x > 1 - SIDE ? this.right : this.centre);
        }, this);
        this._barrier = new Meta.Barrier({
            backend: global.backend,
            x1: monitor.x + 2, x2: monitor.x + monitor.width - 2,
            y1: monitor.y, y2: monitor.y,
            directions: Meta.BarrierDirection.POSITIVE_Y,
        });
        this._pressure.addBarrier(this._barrier);
    }

    _barrierOff() {
        if (!this._pressure)
            return;
        this._pressure.removeBarrier(this._barrier);
        this._barrier.destroy();
        this._pressure.disconnectObject(this);
        this._pressure.destroy();
        this._pressure = this._barrier = null;
    }

    // -- Windows below it ---------------------------------------------------------------

    // The bar takes no room, so a maximised window covers all of the screen. The compositor puts
    // a solid one (Chrome, for one) straight on the display and skips what's drawn above it: this
    // bar, messages, the dock. GNOME only expects that of full-screen windows, so only they get it.
    _mix(on) {
        if (on === this._mixing)
            return;
        this._mixing = on;
        global.compositor[on ? 'disable_unredirect' : 'enable_unredirect']();
    }

    _follow(window) {
        if (!window || this._windows.has(window) || !WINDOWS.has(window.window_type))
            return;
        this._windows.set(window, true);
        const look = () => this._lookSoon();
        window.connectObject(
            'position-changed', look, 'size-changed', look, 'workspace-changed', look,
            'notify::minimized', look, 'notify::fullscreen', look,
            'unmanaged', () => {
                this._unfollow(window);
                look();
            }, this);
    }

    _unfollow(window) {
        window.disconnectObject(this);
        this._windows.delete(window);
    }

    _lookSoon(ms = DEBOUNCE_MS) {
        this._lookId ||= GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            this._lookId = 0;
            this._look();
            return GLib.SOURCE_REMOVE;
        });
    }

    _look() {
        const {monitor} = this;
        if (!monitor)
            return;
        const side = monitor.width * SIDE, half = Math.max(this._shape(this.centre).width / 2, 90) + 20;
        const zones = {
            left: [0, side],
            centre: [monitor.width / 2 - half, monitor.width / 2 + half],
            right: [monitor.width - side, monitor.width],
        };
        const covered = {left: false, centre: false, right: false};
        for (const window of global.workspace_manager.get_active_workspace().list_windows()) {
            if (window.minimized || !WINDOWS.has(window.window_type) || window.get_monitor() !== monitor.index)
                continue;
            const rect = window.get_frame_rect(), x = rect.x - monitor.x;
            if (rect.y - monitor.y >= NEAR)
                continue;
            for (const [name, [from, to]] of Object.entries(zones))
                covered[name] ||= x < to && x + rect.width > from;
        }
        this._covered = covered;
        this._place();
    }
}
