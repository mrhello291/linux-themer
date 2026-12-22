// Something going on for a while, beside the clock: a running timer counts down here.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';

function clock(s) {
    const two = n => `${n}`.padStart(2, '0');
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    return h ? `${h}:${two(m)}:${two(s % 60)}` : `${m}:${two(s % 60)}`;
}

export class Activities {
    constructor(isPanelVisible) {
        this._isPanelVisible = isPanelVisible;
        this._all = new Map();
        this._tickId = 0;
        this._button = new PanelMenu.Button(0.5, 'Timer', true);
        this._button.add_style_class_name('graphite-notch-pill');
        const inner = new St.BoxLayout({
            style_class: 'graphite-notch-pill-inner nova-activity', y_align: Clutter.ActorAlign.CENTER,
        });
        this._icon = new St.Icon({style_class: 'nova-activity-icon', y_align: Clutter.ActorAlign.CENTER});
        this._label = new St.Label({style_class: 'graphite-notch-pill-label', y_align: Clutter.ActorAlign.CENTER});
        inner.add_child(this._icon);
        inner.add_child(this._label);
        this._button.add_child(inner);
        this._button.visible = false;
        this._button.connect('button-press-event', () => {
            this._current?.activate?.();
            return Clutter.EVENT_STOP;
        });
        Main.panel.addToStatusArea('graphite-notch-activity', this._button, 2, 'center');
    }

    // {icon, endsAt (Unix time), activate()}, or null when it's over
    set(id, info) {
        if (info)
            this._all.set(id, info);
        else
            this._all.delete(id);
        this.sync();
    }

    get _current() {
        return [...this._all.values()].sort((a, b) => a.endsAt - b.endsAt)[0] ?? null;
    }

    sync() {
        const now = this._current;
        this._button.visible = !!now;
        const ticking = !!now && this._isPanelVisible();
        if (now) {
            this._icon.icon_name = now.icon;
            this._tick();
        }
        if (ticking && !this._tickId) {
            this._tickId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 1, () => {
                this._tick();
                return GLib.SOURCE_CONTINUE;
            });
        } else if (!ticking) {
            this._stop();
        }
    }

    _tick() {
        const now = this._current;
        if (now)
            this._label.text = clock(Math.max(0, now.endsAt - Math.floor(Date.now() / 1000)));
    }

    _stop() {
        if (this._tickId)
            GLib.source_remove(this._tickId);
        this._tickId = 0;
    }

    destroy() {
        this._stop();
        this._all.clear();
        this._button.destroy();
    }
}
