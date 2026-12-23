// Nova shortcut sheet (linux-themer profile "graphite-nova")
//
// Super+/ shows the keyboard shortcuts on one card, as they're set right now. Type to
// filter; Escape clears the filter, then closes the sheet.

import Clutter from 'gi://Clutter';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

import {Sheet} from './glass.js';
import {GlassLayer, bindKey, unbindKey} from './layer.js';
import {shortcuts} from './shortcuts.js';

const COLUMN_WIDTH = 350;
const MAX_COLUMNS = 4;
const ROUND = 26;

export default class NovaKeys extends Extension {
    enable() {
        this._settings = this.getSettings();
        this._layer = new GlassLayer({
            styleClass: 'nova-keys-layer',
            onOpen: layer => this._build(layer.actor),
            onKey: symbol => this._key(symbol),
            onClosed: () => {
                this._groups = null;
                this._search = null;
                this._columns = null;
            },
        });
        bindKey(this._settings, 'toggle-keys', () => this._layer.toggle());
    }

    disable() {
        unbindKey('toggle-keys');
        this._layer?.destroy();
        this._layer = null;
        this._settings = null;
    }

    _build(parent) {
        const {scaleFactor: s} = St.ThemeContext.get_for_stage(global.stage);
        const monitor = Main.layoutManager.primaryMonitor;
        const fits = Math.floor((monitor.width - 200 * s) / (COLUMN_WIDTH * s));
        this._count = Math.max(1, Math.min(MAX_COLUMNS, fits));
        this._groups = shortcuts();

        const sheet = new St.Widget({
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
            x_expand: true, y_expand: true,
            x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER,
        });
        sheet.add_child(new Sheet({round: ROUND}));
        const card = new St.BoxLayout({style_class: 'nova-keys', orientation: Clutter.Orientation.VERTICAL});
        sheet.add_child(card);
        const head = new St.BoxLayout({style_class: 'nova-keys-head'});
        head.add_child(new St.Label({
            style_class: 'nova-keys-title', text: 'Keyboard shortcuts', x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        }));
        this._search = new St.Label({
            style_class: 'nova-keys-search', text: 'Type to filter', y_align: Clutter.ActorAlign.CENTER,
        });
        head.add_child(this._search);
        card.add_child(head);
        const scroll = this._scroll = new St.ScrollView({
            overlay_scrollbars: true,
            hscrollbar_policy: St.PolicyType.NEVER,
            vscrollbar_policy: St.PolicyType.AUTOMATIC,
            style: `max-height: ${Math.round(monitor.height / s - 250)}px;`,
        });
        this._columns = new St.BoxLayout({style_class: 'nova-keys-columns'});
        const holder = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL});
        holder.add_child(this._columns);
        scroll.set_child(holder);
        card.add_child(scroll);
        parent.add_child(sheet);
        this._query = '';
        this._fill();

        sheet.set_pivot_point(0.5, 0.5);
        sheet.set({scale_x: 0.96, scale_y: 0.96});
        sheet.ease({scale_x: 1, scale_y: 1, duration: 220, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
    }

    _fill() {
        const q = this._query.toLowerCase();
        const matches = item => !q || `${item.name} ${item.keys.join(' ')}`.toLowerCase().includes(q);
        const groups = this._groups.map(([name, items]) => [name, items.filter(matches)])
            .filter(([, items]) => items.length);

        this._columns.destroy_all_children();
        const columns = Array.from({length: this._count}, () => {
            const box = new St.BoxLayout({
                style_class: 'nova-keys-column', orientation: Clutter.Orientation.VERTICAL,
                y_align: Clutter.ActorAlign.START,
            });
            box.set_width(COLUMN_WIDTH * St.ThemeContext.get_for_stage(global.stage).scale_factor);
            this._columns.add_child(box);
            return {box, rows: 0};
        });
        // each group goes to the column with the least in it; a heading counts as two rows
        for (const [name, items] of groups) {
            const column = columns.reduce((a, b) => b.rows < a.rows ? b : a);
            column.rows += items.length + 2;
            const box = new St.BoxLayout({style_class: 'nova-keys-group', orientation: Clutter.Orientation.VERTICAL});
            box.add_child(new St.Label({style_class: 'nova-keys-group-title', text: name}));
            for (const item of items) {
                const row = new St.BoxLayout({style_class: 'nova-keys-row'});
                const label = new St.Label({
                    style_class: 'nova-keys-name', text: item.name, x_expand: true,
                    y_align: Clutter.ActorAlign.CENTER,
                });
                label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
                row.add_child(label);
                const caps = new St.BoxLayout({style_class: 'nova-keys-caps'});
                for (const key of item.keys)
                    caps.add_child(new St.Label({style_class: 'nova-key', text: key}));
                row.add_child(caps);
                box.add_child(row);
            }
            column.box.add_child(box);
        }
        if (!groups.length)
            columns[0].box.add_child(new St.Label({style_class: 'nova-keys-name', text: 'No shortcut matches that'}));
        this._search.text = this._query || 'Type to filter';
        if (this._query)
            this._search.add_style_class_name('typed');
        else
            this._search.remove_style_class_name('typed');
    }

    _key(symbol) {
        if (symbol === Clutter.KEY_Escape && this._query) {
            this._query = '';
        } else if (symbol === Clutter.KEY_BackSpace) {
            this._query = this._query.slice(0, -1);
        } else if (symbol === Clutter.KEY_Down || symbol === Clutter.KEY_Up) {
            const bar = this._scroll.vadjustment;
            bar.value += (symbol === Clutter.KEY_Down ? 1 : -1) * 80;
            return true;
        } else {
            const code = Clutter.keysym_to_unicode(symbol);
            if (code < 32 || code === 127 || symbol === Clutter.KEY_Escape)
                return false;
            this._query += String.fromCodePoint(code);
        }
        this._fill();
        return true;
    }
}
