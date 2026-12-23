// Nova power screen (linux-themer profile "graphite-nova")
//
// Super+E: lock, suspend, log out, restart, power off, over the blurred desktop. The last
// three end your session, so they ask for a second press. That takes the place of GNOME's
// own dialog with its 60 second countdown, but only when nothing stands in the way: if an
// app asks to wait (unsaved work) or an update is waiting to be installed, GNOME's dialog
// opens as always, since it's the one that lists them.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import St from 'gi://St';

import * as EndSessionDialog from 'resource:///org/gnome/shell/ui/endSessionDialog.js';
import * as SystemActions from 'resource:///org/gnome/shell/misc/systemActions.js';
import {Extension, InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';

import {Sheet} from './glass.js';
import {GlassLayer, bindKey, unbindKey} from './layer.js';

const CONFIRMED_FOR_S = 10;         // how long a second press stands in for GNOME's dialog
// GNOME's end-session dialog types, and the signal that says yes to each
const SIGNALS = ['ConfirmedLogout', 'ConfirmedShutdown', 'ConfirmedReboot'];

const CHOICES = [
    {key: 'l', name: 'Lock', icon: 'system-lock-screen-symbolic', can: a => a.canLockScreen, run: a => a.activateLockScreen()},
    {key: 's', name: 'Suspend', icon: 'weather-clear-night-symbolic', can: a => a.canSuspend, run: a => a.activateSuspend()},
    {key: 'o', name: 'Log out', icon: 'system-log-out-symbolic', can: a => a.canLogout, run: a => a.activateLogout(), ends: 0},
    {key: 'r', name: 'Restart', icon: 'system-reboot-symbolic', can: a => a.canRestart, run: a => a.activateRestart(), ends: 2},
    {key: 'p', name: 'Power off', icon: 'system-shutdown-symbolic', can: a => a.canPowerOff, run: a => a.activatePowerOff(), ends: 1},
];

export default class NovaPower extends Extension {
    enable() {
        this._settings = this.getSettings();
        this._confirmed = null;
        this._layer = new GlassLayer({
            blur: false,
            styleClass: 'nova-power-layer',
            onOpen: layer => this._build(layer.actor),
            onKey: symbol => this._key(symbol),
            onClosed: () => {
                this._buttons = null;
                this._armed = null;
            },
        });
        bindKey(this._settings, 'toggle-power', () => this._layer.toggle());

        const owner = this;
        this._injections = new InjectionManager();
        this._injections.overrideMethod(EndSessionDialog.EndSessionDialog.prototype, 'OpenAsync',
            original => async function (parameters, invocation) {
                const [type, , , inhibitors] = parameters;
                const yes = owner._takeConfirmation(type);
                if (yes && inhibitors.length === 0 && !await updateWaiting(this)) {
                    invocation.return_value(null);
                    this._dbusImpl.emit_signal(SIGNALS[type], null);
                    return;
                }
                await original.call(this, parameters, invocation);
            });
    }

    disable() {
        this._injections?.clear();
        this._injections = null;
        unbindKey('toggle-power');
        this._layer?.destroy();
        this._layer = null;
        this._confirmed = null;
        this._settings = null;
    }

    _takeConfirmation(type) {
        const c = this._confirmed;
        this._confirmed = null;
        return c !== null && c.type === type &&
            GLib.get_monotonic_time() - c.at < CONFIRMED_FOR_S * 1e6;
    }

    _build(parent) {
        const now = GLib.DateTime.new_now_local();
        const actions = SystemActions.getDefault();
        actions.forceUpdate();

        const column = new St.BoxLayout({
            style_class: 'nova-power',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true, y_expand: true,
            x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER,
        });
        column.add_child(new St.Label({
            style_class: 'nova-power-time', text: now.format('%H:%M'), x_align: Clutter.ActorAlign.CENTER,
        }));
        this._hint = new St.Label({style_class: 'nova-power-hint', x_align: Clutter.ActorAlign.CENTER});
        const row = new St.BoxLayout({style_class: 'nova-power-row', x_align: Clutter.ActorAlign.CENTER});
        this._buttons = CHOICES.filter(c => c.can(actions)).map((choice, i) => {
            const box = new St.BoxLayout({
                style_class: 'nova-power-choice', orientation: Clutter.Orientation.VERTICAL,
            });
            const button = new St.Button({
                style_class: 'nova-power-button',
                child: new St.Icon({icon_name: choice.icon}),
                can_focus: true, track_hover: true,
                accessible_name: choice.name,
                x_align: Clutter.ActorAlign.CENTER,
            });
            const name = new St.Label({
                style_class: 'nova-power-name', text: choice.name, x_align: Clutter.ActorAlign.CENTER,
            });
            const key = new St.Label({
                style_class: 'nova-power-key', text: choice.key.toUpperCase(), x_align: Clutter.ActorAlign.CENTER,
            });
            button.set_pivot_point(0.5, 0.5);
            button.connect('clicked', () => this._press(button));
            // the pointer moves the focus, so the mouse and the arrow keys light up one button, not two
            button.connect('notify::hover', () => button.hover && button.grab_key_focus());
            button.connect('key-focus-out', () => this._armed === button && this._arm(null));
            button._choice = choice;
            button._name = name;
            for (const c of [button, name, key])
                box.add_child(c);
            box.set({opacity: 0, translation_y: 26});
            box.ease({
                opacity: 255, translation_y: 0, delay: 40 + i * 28, duration: 260,
                mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
            });
            row.add_child(box);
            return button;
        });
        column.add_child(row);
        column.add_child(this._hint);
        parent.add_child(new Sheet());
        parent.add_child(column);
        this._arm(null);
    }

    _arm(button) {
        if (this._armed) {
            this._armed.remove_style_class_name('armed');
            this._armed._name.text = this._armed._choice.name;
        }
        this._armed = button;
        if (button) {
            button.add_style_class_name('armed');
            button._name.text = 'Press again';
            this._hint.text = `${button._choice.name}? Your apps will be closed. Press again to go ahead.`;
        } else {
            this._hint.text = 'Esc goes back';
        }
    }

    _press(button) {
        const choice = button._choice;
        const ends = choice.ends !== undefined;
        if (ends && this._armed !== button) {
            button.grab_key_focus();            // moving on to another button disarms it
            this._arm(button);
            return;
        }
        this._confirmed = ends ? {type: choice.ends, at: GLib.get_monotonic_time()} : null;
        this._layer.close(true);
        choice.run(SystemActions.getDefault());
    }

    _key(symbol) {
        const buttons = this._buttons;
        if (!buttons?.length)
            return false;
        const at = buttons.indexOf(global.stage.get_key_focus());
        if (symbol === Clutter.KEY_Left || symbol === Clutter.KEY_Right ||
            symbol === Clutter.KEY_Tab || symbol === Clutter.KEY_ISO_Left_Tab) {
            const back = symbol === Clutter.KEY_Left || symbol === Clutter.KEY_ISO_Left_Tab;
            const to = at < 0 ? (back ? buttons.length - 1 : 0) : at + (back ? -1 : 1);
            buttons[(to + buttons.length) % buttons.length].grab_key_focus();
            return true;
        }
        if (symbol === Clutter.KEY_Escape && this._armed) {
            this._arm(null);
            return true;
        }
        const typed = String.fromCharCode(Clutter.keysym_to_unicode(symbol)).toLowerCase();
        const button = buttons.find(b => b._choice.key === typed);
        if (button)
            this._press(button);
        return !!button;
    }
}

// Is an update staged for the next restart? GNOME's dialog asks whether to install it.
async function updateWaiting(dialog) {
    try {
        return await dialog._getUpdateState() === 'scheduled';
    } catch {
        return false;
    }
}
