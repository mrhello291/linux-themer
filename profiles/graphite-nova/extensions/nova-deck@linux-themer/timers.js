// Timers that keep going when the deck is closed, the screen is locked or GNOME restarts the
// extension: what's stored is when each one ends, not how long is left.

import GLib from 'gi://GLib';

import * as MessageTray from 'resource:///org/gnome/shell/ui/messageTray.js';

import {setActivity} from './notch-link.js';

const nowS = () => Math.floor(Date.now() / 1000);

export function clock(seconds) {
    const s = Math.max(0, seconds);
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    const two = n => `${n}`.padStart(2, '0');
    return h ? `${h}:${two(m)}:${two(s % 60)}` : `${m}:${two(s % 60)}`;
}

export class Timers {
    constructor(settings, onChanged, activate) {
        this._settings = settings;
        this._activate = activate;
        this._onChanged = onChanged;
        this._timeout = 0;
        this.list = settings.get_value('timers').deepUnpack()
            .map(([label, ends]) => ({label, ends: Number(ends)}));
        this._sync();
    }

    add(minutes) {
        this.list.push({label: `${minutes} min`, ends: nowS() + minutes * 60});
        this._store();
    }

    remove(timer) {
        this.list = this.list.filter(t => t !== timer);
        this._store();
    }

    left(timer) {
        return timer.ends - nowS();
    }

    _store() {
        this.list.sort((a, b) => a.ends - b.ends);
        this._settings.set_value('timers',
            new GLib.Variant('a(sx)', this.list.map(t => [t.label, t.ends])));
        this._sync();
        this._onChanged();
    }

    // Ring what's over and wait for the next one. Checked at least once a minute, since a
    // timeout doesn't count the time the computer was asleep.
    _sync() {
        this._stop();
        const over = this.list.filter(t => this.left(t) <= 0);
        if (over.length) {
            this.list = this.list.filter(t => !over.includes(t));
            over.forEach(t => this._ring(t));
            this._store();
            return;
        }
        const next = this.list[0];
        setActivity('timer', next ? {
            icon: 'alarm-symbolic', endsAt: next.ends, activate: this._activate,
        } : null);
        if (next) {
            this._timeout = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT,
                Math.min(60, Math.max(1, this.left(next))), () => {
                    this._timeout = 0;
                    this._sync();
                    return GLib.SOURCE_REMOVE;
                });
        }
    }

    _ring(timer) {
        const source = MessageTray.getSystemSource();
        source.addNotification(new MessageTray.Notification({
            source,
            title: 'Time’s up',
            body: `Your ${timer.label} timer is done`,
            gicon: null,
            iconName: 'alarm-symbolic',
            urgency: MessageTray.Urgency.CRITICAL,
            sound: new MessageTray.Sound(null, 'complete'),
        }));
    }

    _stop() {
        if (this._timeout)
            GLib.source_remove(this._timeout);
        this._timeout = 0;
    }

    destroy() {
        this._stop();
        setActivity('timer', null);
    }
}
