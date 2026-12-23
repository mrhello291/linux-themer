// The notch's short messages: volume and brightness, the charger, Bluetooth devices, and
// whatever the other Nova parts have to say. The notch widens and shows them instead of the
// clock; a notification below it can stay where it is.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as BarLevel from 'resource:///org/gnome/shell/ui/barLevel.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {HEIGHT} from './bar.js';

const LEVEL_MS = 1400;
const MESSAGE_MS = 2600;

export class NotchFlash {
    constructor(bar) {
        this._bar = bar;
        this._hideId = 0;
        this._open = false;

        this.actor = new St.BoxLayout({
            style_class: 'nova-flash',
            height: HEIGHT,
            visible: false,
            opacity: 0,
        });
        this._icon = new St.Icon({style_class: 'nova-flash-icon', y_align: Clutter.ActorAlign.CENTER});
        this._swatch = new St.Widget({style_class: 'nova-flash-swatch', visible: false,
            y_align: Clutter.ActorAlign.CENTER});
        this._title = new St.Label({style_class: 'nova-flash-title', y_align: Clutter.ActorAlign.CENTER});
        this._title.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        this._subtitle = new St.Label({style_class: 'nova-flash-subtitle', y_align: Clutter.ActorAlign.CENTER});
        this._level = new BarLevel.BarLevel({
            style_class: 'nova-flash-level', value: 0, y_align: Clutter.ActorAlign.CENTER,
        });
        for (const child of [this._icon, this._swatch, this._title, this._level, this._subtitle])
            this.actor.add_child(child);
        Main.layoutManager.addChrome(this.actor);
    }

    // {icon, title, subtitle, level, maxLevel, swatch}; icon is a name or a Gio.Icon
    show({icon, title, subtitle, level, maxLevel, swatch}) {
        const hasLevel = level !== undefined && level !== null;
        this._icon.gicon = typeof icon === 'string' ? new Gio.ThemedIcon({name: icon}) : icon ?? null;
        this._icon.visible = !!this._icon.gicon && !swatch;
        this._swatch.visible = !!swatch;
        if (swatch)
            this._swatch.set_style(`background-color: ${swatch};`);
        this._title.text = title ?? '';
        this._title.visible = !!title;
        this._level.visible = hasLevel;
        this._subtitle.text = subtitle ?? (hasLevel ? `${Math.round(level * 100)}` : '');
        this._subtitle.visible = !!this._subtitle.text;
        if (hasLevel) {
            this.actor.add_style_class_name('has-level');
            this._level.maximum_value = maxLevel > 0 ? maxLevel : 1;
            if (this._open)
                this._level.ease_property('value', level, {duration: 90, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
            else
                this._level.value = level;
        } else {
            this.actor.remove_style_class_name('has-level');
        }
        this._reveal(hasLevel ? LEVEL_MS : MESSAGE_MS);
    }

    _reveal(ms) {
        const {monitor} = this._bar;
        if (!monitor)
            return;
        this._open = true;
        this.actor.remove_all_transitions();
        this.actor.show();
        const width = this.actor.get_preferred_width(-1)[1];
        this.actor.set_position(monitor.x + Math.round((monitor.width - width) / 2), monitor.y);
        this._bar.wear({actor: this.actor, width});
        this._cancelHide();
        this._hideId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            this._hideId = 0;
            this._hide();
            return GLib.SOURCE_REMOVE;
        });
    }

    _hide() {
        if (!this._open)
            return;
        this._open = false;
        this._bar.wear(null);
        this.actor.ease({
            opacity: 0, duration: 110, mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            onStopped: finished => {
                if (finished && !this._open)
                    this.actor.hide();
            },
        });
    }

    _cancelHide() {
        if (this._hideId)
            GLib.source_remove(this._hideId);
        this._hideId = 0;
    }

    destroy() {
        this._cancelHide();
        if (this._open)
            this._bar.wear(null);
        this._open = false;
        this.actor.destroy();
        this.actor = null;
    }
}
