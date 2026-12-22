// Nova radial menu (linux-themer profile "graphite-nova")
//
// Super+X opens two rings around the pointer: your pinned apps outside, five actions inside.
// Point and click, or use the arrow keys (left and right go round, up and down change ring),
// 1 to 9 for the apps, Enter, Escape.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as AppFavorites from 'resource:///org/gnome/shell/ui/appFavorites.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as Screenshot from 'resource:///org/gnome/shell/ui/screenshot.js';
import * as SystemActions from 'resource:///org/gnome/shell/misc/systemActions.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

import {GlassLayer, bindKey, unbindKey} from './layer.js';
import {flash} from './notch-link.js';

const MAX_APPS = 12;
const APP_SIZE = 68, ACTION_SIZE = 52, HUB = 104;
const ACTION_RADIUS = 98;
const POP_MS = 230;
const CAFFEINE = 'caffeine@patapon.info';
const ACTIVE = 1;                       // ExtensionState.ACTIVE
const INHIBIT_IDLE = 8;                 // GSM_INHIBITOR_FLAG_IDLE

function say(info) {
    if (!flash(info))
        Main.notify(info.title, info.subtitle ?? null);
}

export default class NovaRadial extends Extension {
    enable() {
        this._settings = this.getSettings();
        this._awake = 0;
        this._layer = new GlassLayer({
            styleClass: 'nova-radial-layer',
            onOpen: layer => this._build(layer.actor),
            onKey: symbol => this._key(symbol),
            onClosed: () => {
                this._rings = null;
                this._hub = null;
            },
        });
        bindKey(this._settings, 'toggle-radial', () => this._layer.toggle());
    }

    disable() {
        unbindKey('toggle-radial');
        this._layer?.destroy();
        this._layer = null;
        if (this._laterId)
            GLib.source_remove(this._laterId);
        this._laterId = 0;
        this._allowSleep();
        this._settings = null;
    }

    // -- the rings --------------------------------------------------------------------------

    _apps() {
        return AppFavorites.getAppFavorites().getFavorites().slice(0, MAX_APPS).map(app => ({
            name: app.get_name(),
            icon: app.create_icon_texture(44),
            run: newWindow => {
                if (newWindow && app.can_open_new_window())
                    app.open_new_window(-1);
                else
                    app.activate();
            },
        }));
    }

    _actions() {
        const icon = name => new St.Icon({icon_name: name, icon_size: 20});
        return [
            {name: 'Screenshot', icon: icon('camera-photo-symbolic'), run: () => Screenshot.showScreenshotUI()},
            {name: 'Record', icon: icon('media-record-symbolic'), run: () => Screenshot.showScreenRecordingUI()},
            {name: 'Pick a colour', icon: icon('color-select-symbolic'), run: () => this._pickColour()},
            {name: this._isAwake() ? 'Let it sleep' : 'Stay awake',
                icon: icon(this._isAwake() ? 'my-caffeine-on-symbolic' : 'my-caffeine-off-symbolic'),
                fallback: 'preferences-desktop-display-symbolic',
                on: this._isAwake(), run: () => this._toggleAwake()},
            {name: 'Lock', icon: icon('system-lock-screen-symbolic'),
                run: () => SystemActions.getDefault().activateLockScreen()},
        ];
    }

    _build(parent) {
        const {scaleFactor: s} = St.ThemeContext.get_for_stage(global.stage);
        const apps = this._apps(), actions = this._actions();
        // far enough out that neighbours don't touch, however many apps are pinned
        const appRadius = Math.max(184, (APP_SIZE + 12) * apps.length / (2 * Math.PI)) * s;
        const reach = appRadius + (APP_SIZE / 2 + 16) * s;

        const monitor = Main.layoutManager.primaryMonitor;
        const [px, py] = global.get_pointer();
        const clamp = (v, size) => Math.min(size - reach, Math.max(reach, v));
        const cx = clamp(px - monitor.x, monitor.width), cy = clamp(py - monitor.y, monitor.height);

        const canvas = new St.Widget({x_expand: true, y_expand: true});
        parent.add_child(canvas);

        this._hub = new St.Label({
            style_class: 'nova-radial-hub',
            x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER,
        });
        this._hub.clutter_text.line_wrap = true;
        const hub = new St.Bin({style_class: 'nova-radial-hub-disc', child: this._hub});
        hub.set_position(cx - HUB * s / 2, cy - HUB * s / 2);
        hub.set_size(HUB * s, HUB * s);

        const ring = (items, radius, size, style) => items.map((item, i) => {
            const angle = -Math.PI / 2 + 2 * Math.PI * i / items.length;
            if (item.fallback)
                item.icon.fallback_icon_name = item.fallback;
            const button = new St.Button({
                style_class: `nova-radial-item ${style}${item.on ? ' on' : ''}`,
                child: item.icon,
                accessible_name: item.name,
                track_hover: true,
            });
            button.set_size(size * s, size * s);
            const x = cx + radius * Math.cos(angle) - size * s / 2;
            const y = cy + radius * Math.sin(angle) - size * s / 2;
            button.set_position(Math.round(x), Math.round(y));
            button.set_pivot_point(0.5, 0.5);
            button.connect('notify::hover', () => button.hover && this._select(button));
            button.connect('clicked', () => this._run(button));
            canvas.add_child(button);
            // out from the middle, one just after the other
            button.set({
                translation_x: -radius * 0.45 * Math.cos(angle),
                translation_y: -radius * 0.45 * Math.sin(angle),
                scale_x: 0.6, scale_y: 0.6, opacity: 0,
            });
            button.ease({
                translation_x: 0, translation_y: 0, scale_x: 1, scale_y: 1, opacity: 255,
                delay: i * 9, duration: POP_MS, mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
            });
            button._item = item;
            return button;
        });
        this._rings = [
            ring(actions, ACTION_RADIUS * s, ACTION_SIZE, 'action'),
            ring(apps, appRadius, APP_SIZE, 'app'),
        ].filter(r => r.length);
        canvas.add_child(hub);
        this._selected = null;
        this._hub.text = '';
    }

    _select(button) {
        this._selected?.remove_style_class_name('selected');
        this._selected = button;
        button.add_style_class_name('selected');
        this._hub.text = button._item.name;
    }

    _run(button) {
        const {run} = button._item;
        const newWindow = !!(global.get_pointer()[2] & Clutter.ModifierType.CONTROL_MASK);
        this._layer.close(true);
        // after the layer is gone, so a screenshot doesn't show it and the picker can grab
        this._laterId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 60, () => {
            this._laterId = 0;
            run(newWindow);
            return GLib.SOURCE_REMOVE;
        });
    }

    _key(symbol) {
        const rings = this._rings;
        if (!rings?.length)
            return false;
        const outer = rings.at(-1);
        if (symbol >= Clutter.KEY_1 && symbol <= Clutter.KEY_9) {
            const b = outer[symbol - Clutter.KEY_1];
            if (b)
                this._run(b);
            return true;
        }
        let r = rings.findIndex(ring => ring.includes(this._selected));
        const at = r < 0 ? -1 : rings[r].indexOf(this._selected);
        const go = (ring, i) => this._select(ring[(i + ring.length) % ring.length]);
        switch (symbol) {
        case Clutter.KEY_Right:
        case Clutter.KEY_Tab:
            go(rings[r] ?? outer, at + 1);
            return true;
        case Clutter.KEY_Left:
        case Clutter.KEY_ISO_Left_Tab:
            go(rings[r] ?? outer, r < 0 ? -1 : at - 1);
            return true;
        case Clutter.KEY_Up:
        case Clutter.KEY_Down: {
            if (r < 0) {
                go(outer, 0);
                return true;
            }
            const to = rings[Math.min(rings.length - 1, Math.max(0, r + (symbol === Clutter.KEY_Up ? 1 : -1)))];
            go(to, Math.round(at / rings[r].length * to.length));
            return true;
        }
        case Clutter.KEY_Return:
        case Clutter.KEY_KP_Enter:
        case Clutter.KEY_space:
            if (this._selected)
                this._run(this._selected);
            return true;
        }
        return false;
    }

    // -- the actions that are ours ----------------------------------------------------------

    async _pickColour() {
        try {
            const colour = await new Screenshot.PickPixel(new Shell.Screenshot()).pickAsync();
            if (!colour)
                return;
            const hex = `#${[colour.red, colour.green, colour.blue]
                .map(c => c.toString(16).padStart(2, '0')).join('')}`;
            St.Clipboard.get_default().set_text(St.ClipboardType.CLIPBOARD, hex);
            say({icon: 'color-select-symbolic', swatch: hex, title: hex, subtitle: 'Copied to the clipboard'});
        } catch (e) {
            if (!e.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED))
                logError(e, 'Nova radial menu: colour picker');
        }
    }

    // The Caffeine extension, when it's running, does this already: use its switch, so the
    // two never disagree. Without it, ask GNOME's session directly.
    _caffeine() {
        const ext = Main.extensionManager.lookup(CAFFEINE);
        return ext?.state === ACTIVE ? ext.stateObj?.getSettings?.() ?? null : null;
    }

    _isAwake() {
        return this._caffeine()?.get_boolean('cli-toggle') ?? this._awake !== 0;
    }

    _toggleAwake() {
        const caffeine = this._caffeine();
        if (caffeine) {
            caffeine.set_boolean('cli-toggle', !caffeine.get_boolean('cli-toggle'));
            return;
        }
        if (this._awake) {
            this._allowSleep();
            say({icon: 'weather-clear-night-symbolic', title: 'The screen can sleep again'});
            return;
        }
        Gio.DBus.session.call('org.gnome.SessionManager', '/org/gnome/SessionManager',
            'org.gnome.SessionManager', 'Inhibit',
            new GLib.Variant('(susu)', ['graphite-nova', 0, 'Kept awake from the radial menu', INHIBIT_IDLE]),
            new GLib.VariantType('(u)'), Gio.DBusCallFlags.NONE, -1, null, (bus, res) => {
                try {
                    [this._awake] = bus.call_finish(res).deepUnpack();
                    if (!this._settings)
                        this._allowSleep();             // switched off before the answer
                    else
                        say({icon: 'weather-clear-symbolic', title: 'The screen stays on'});
                } catch (e) {
                    logError(e, 'Nova radial menu: stay awake');
                }
            });
    }

    _allowSleep() {
        if (!this._awake)
            return;
        Gio.DBus.session.call('org.gnome.SessionManager', '/org/gnome/SessionManager',
            'org.gnome.SessionManager', 'Uninhibit', new GLib.Variant('(u)', [this._awake]),
            null, Gio.DBusCallFlags.NONE, -1, null, null);
        this._awake = 0;
    }
}
