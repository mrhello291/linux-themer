// The notch's short messages: volume and brightness, the charger, Bluetooth devices, and
// whatever the other Nova parts have to say. A pill of its own, so it can appear while a
// notification or the media card is open (then it sits below that card).

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as BarLevel from 'resource:///org/gnome/shell/ui/barLevel.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const LEVEL_MS = 1400;
const MESSAGE_MS = 2600;
const OPEN_MS = 220;
const CLOSE_MS = 160;

export class NotchFlash {
    // place() → {y, attached}: where the notch is right now
    constructor(place) {
        this._place = place;
        this._hideId = 0;
        this._open = false;

        this.actor = new St.BoxLayout({
            style_class: 'graphite-notch-surface nova-flash',
            visible: false,
            opacity: 0,
        });
        this.actor.set_pivot_point(0.5, 0);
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
        Main.layoutManager.addTopChrome(this.actor);
        this.actor.connect('notify::width', () => this._centre());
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
        const {y, attached} = this._place();
        this.actor[attached ? 'add_style_class_name' : 'remove_style_class_name']('notch-attached');
        this.actor[attached ? 'remove_style_class_name' : 'add_style_class_name']('notch-floating');
        this.actor.y = y;
        this._centre();
        if (!this._open) {
            this._open = true;
            this.actor.remove_all_transitions();
            this.actor.set({opacity: 0, scale_x: 0.86, scale_y: 0.8, translation_y: -10});
            this.actor.show();
            this.actor.get_parent().set_child_above_sibling(this.actor, null);
            global.compositor.disable_unredirect();
            this.actor.ease({
                opacity: 255, scale_x: 1, scale_y: 1, translation_y: 0,
                duration: OPEN_MS, mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
            });
        }
        this._cancelHide();
        this._hideId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            this._hideId = 0;
            this._hide();
            return GLib.SOURCE_REMOVE;
        });
    }

    _centre() {
        const m = Main.layoutManager.primaryMonitor;
        if (m)
            this.actor.x = m.x + Math.round((m.width - this.actor.width) / 2);
    }

    _hide() {
        if (!this._open)
            return;
        this._open = false;
        global.compositor.enable_unredirect();
        this.actor.ease({
            opacity: 0, scale_x: 0.92, scale_y: 0.86, translation_y: -8,
            duration: CLOSE_MS, mode: Clutter.AnimationMode.EASE_IN_QUAD,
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
            global.compositor.enable_unredirect();
        this._open = false;
        this.actor.destroy();
        this.actor = null;
    }
}
