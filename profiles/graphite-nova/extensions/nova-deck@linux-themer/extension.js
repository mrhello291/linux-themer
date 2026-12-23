// Nova deck (linux-themer profile "graphite-nova")
//
// A panel that slides in from the left with Super+C: system graphs, the apps using the most
// memory (with a button that asks one to quit, like its own close button would), timers,
// quick notes and the power mode. Everything here is read only while the deck is open; only
// a running timer goes on after it closes.
//
// "unlock-dialog" in its session modes is for the timers, so one still rings while the
// screen is locked. The deck itself never opens there.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

import {Battery, CHARGING, FULL} from './battery.js';
import {Sheet} from './glass.js';
import {GlassLayer, bindKey, unbindKey} from './layer.js';
import {Notes} from './notes.js';
import {SystemReader, appMemory, bytes} from './system.js';
import {Timers, clock} from './timers.js';

const SLIDE_MS = 300;
const POINTS = 60;                  // a minute of history
const APPS_SHOWN = 5;
const APPS_EVERY = 5;               // ticks (seconds) between looks at the apps

const PROFILES = [
    ['power-saver', 'Saver', 'power-profile-power-saver-symbolic'],
    ['balanced', 'Balanced', 'power-profile-balanced-symbolic'],
    ['performance', 'Performance', 'power-profile-performance-symbolic'],
];
const ProfilesProxy = Gio.DBusProxy.makeProxyWrapper(`<node>
  <interface name="org.freedesktop.UPower.PowerProfiles">
    <property name="ActiveProfile" type="s" access="readwrite"/>
    <property name="Profiles" type="aa{sv}" access="read"/>
  </interface></node>`);

const Graph = GObject.registerClass(
class NovaGraph extends St.DrawingArea {
    _init() {
        super._init({style_class: 'nova-graph', x_expand: true});
        this._points = [];
    }

    push(value) {
        this._points.push(value);
        if (this._points.length > POINTS)
            this._points.shift();
        this.queue_repaint();
    }

    vfunc_repaint() {
        const cr = this.get_context();
        const [w, h] = this.get_surface_size();
        const pts = this._points;
        const step = w / (POINTS - 1), pad = 2;
        const y = v => pad + (h - 2 * pad) * (1 - Math.min(1, Math.max(0, v)));
        cr.setLineWidth(1);
        cr.setSourceRGBA(1, 1, 1, 0.07);
        for (const v of [0, 0.5, 1]) {
            cr.moveTo(0, y(v));
            cr.lineTo(w, y(v));
        }
        cr.stroke();
        if (pts.length > 1) {
            const x0 = w - (pts.length - 1) * step;
            pts.forEach((v, i) => i ? cr.lineTo(x0 + i * step, y(v)) : cr.moveTo(x0, y(v)));
            cr.setLineWidth(2);
            cr.setLineJoin(1);
            cr.setSourceRGBA(0.659, 0.722, 0.792, 1);
            cr.strokePreserve();
            cr.lineTo(w, h);
            cr.lineTo(x0, h);
            cr.closePath();
            cr.setSourceRGBA(0.365, 0.443, 0.525, 0.30);
            cr.fill();
        }
        cr.$dispose();
    }
});

function column(style_class, props = {}) {
    return new St.BoxLayout({style_class, orientation: Clutter.Orientation.VERTICAL, ...props});
}

function text(style_class, value = '', props = {}) {
    const l = new St.Label({style_class, text: value, y_align: Clutter.ActorAlign.CENTER, ...props});
    l.clutter_text.ellipsize = Pango.EllipsizeMode.END;
    return l;
}

export default class NovaDeck extends Extension {
    enable() {
        this._settings = this.getSettings();
        this._timers = new Timers(this._settings, () => this._fillTimers(), () => this._layer?.toggle());
        this._layer = new GlassLayer({
            blur: false,
            styleClass: 'nova-deck-layer',
            onOpen: layer => this._build(layer.actor),
            onClosing: () => this._slideOut(),
            onClosed: () => this._clear(),
        });
        bindKey(this._settings, 'toggle-deck', () => this._layer.toggle());
        Main.sessionMode.connectObject('updated', () => {
            if (Main.sessionMode.isLocked)
                this._layer.close(true);
        }, this);
    }

    disable() {
        Main.sessionMode.disconnectObject(this);
        unbindKey('toggle-deck');
        this._layer?.destroy();
        this._layer = null;
        this._timers?.destroy();
        this._timers = null;
        this._settings = null;
    }

    // -- open and close ---------------------------------------------------------------------

    _build(parent) {
        const deck = this._deck = new St.Widget({
            style_class: 'nova-deck',
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
            x_expand: true, y_expand: true,
            x_align: Clutter.ActorAlign.START, y_align: Clutter.ActorAlign.FILL,
        });
        const glass = new Sheet();
        deck.add_child(glass);
        // the wallpaper in the glass stays put while the deck slides over it
        deck.connect('notify::translation-x', () => glass.align(deck.translation_x));
        const scroll = new St.ScrollView({
            style_class: 'nova-deck-scroll',
            overlay_scrollbars: true,
            hscrollbar_policy: St.PolicyType.NEVER,
            vscrollbar_policy: St.PolicyType.AUTOMATIC,
            x_expand: true, y_expand: true,
        });
        const body = column('nova-deck-body', {x_expand: true});
        scroll.set_child(body);
        deck.add_child(scroll);
        parent.add_child(deck);

        this._buildHeader(body);
        this._buildSystem(body);
        this._buildApps(body);
        this._buildTimers(body);
        this._buildNotes(body);
        this._buildPower(body);
        global.focus_manager.add_group(deck);

        this._reader = new SystemReader();
        this._ticks = 0;
        this._tick();
        this._tickId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 1, () => {
            this._tick();
            return GLib.SOURCE_CONTINUE;
        });

        const width = 392 * St.ThemeContext.get_for_stage(global.stage).scale_factor;
        deck.translation_x = -width;
        deck.ease({translation_x: 0, duration: SLIDE_MS, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
    }

    _slideOut() {
        this._stopReading();
        this._notes?.save();
        this._deck?.ease({
            translation_x: -this._deck.width,
            duration: SLIDE_MS * 0.7,
            mode: Clutter.AnimationMode.EASE_IN_CUBIC,
        });
    }

    _stopReading() {
        if (this._tickId)
            GLib.source_remove(this._tickId);
        this._tickId = 0;
        this._reader = null;
    }

    _clear() {
        this._stopReading();
        this._notes?.close();
        this._notes = null;
        this._battery?.destroy();
        this._battery = null;
        this._power?.disconnectObject(this);
        this._power = null;
        if (this._deck)
            global.focus_manager.remove_group(this._deck);
        this._deck = null;
        this._timerRows = null;
        this._appRows = null;
        this._stats = null;
    }

    _card(body, title, props = {}) {
        const card = column('nova-card', props);
        const head = new St.BoxLayout({style_class: 'nova-card-head'});
        head.add_child(text('nova-card-title', title, {x_expand: true}));
        card.add_child(head);
        body.add_child(card);
        return {card, head};
    }

    // -- the cards --------------------------------------------------------------------------

    _buildHeader(body) {
        const now = GLib.DateTime.new_now_local();
        const head = new St.BoxLayout({style_class: 'nova-deck-head'});
        const left = column('', {x_expand: true});
        left.add_child(text('nova-deck-day', now.format('%A')));
        left.add_child(text('nova-deck-date', now.format('%-d %B, week %-V')));
        head.add_child(left);
        const battery = text('nova-deck-battery', '', {visible: false});
        head.add_child(battery);
        body.add_child(head);
        this._battery = new Battery(b => {
            battery.visible = b.present;
            const left_ = b.timeLeft;
            battery.text = `${Math.round(b.level * 100)}%` + (b.state === FULL ? ' · full'
                : b.state === CHARGING ? (left_ ? ` · full in ${left_}` : ' · charging')
                    : left_ ? ` · ${left_} left` : '');
        });
    }

    _buildSystem(body) {
        const {card, head} = this._card(body, 'System');
        const net = text('nova-card-note');
        head.add_child(net);
        const row = new St.BoxLayout({style_class: 'nova-graphs'});
        row.layout_manager.homogeneous = true;
        const graph = name => {
            const box = column('nova-graph-box', {x_expand: true});
            const line = new St.BoxLayout();
            line.add_child(text('nova-graph-name', name, {x_expand: true}));
            const value = text('nova-graph-value');
            line.add_child(value);
            const drawing = new Graph();
            box.add_child(line);
            box.add_child(drawing);
            row.add_child(box);
            return {value, drawing};
        };
        const cpu = graph('CPU'), mem = graph('Memory');
        card.add_child(row);
        const detail = text('nova-card-note nova-system-detail');
        card.add_child(detail);
        this._stats = {cpu, mem, net, detail};
    }

    _buildApps(body) {
        const {card} = this._card(body, 'Most memory');
        this._appRows = column('nova-apps');
        card.add_child(this._appRows);
        this._appRows.add_child(text('nova-card-note', 'Looking…'));
    }

    _buildTimers(body) {
        const {card} = this._card(body, 'Timers');
        const row = new St.BoxLayout({style_class: 'nova-chips'});
        for (const minutes of [5, 15, 25, 60]) {
            const chip = new St.Button({
                style_class: 'nova-chip', label: `${minutes} min`, can_focus: true, x_expand: true,
            });
            chip.connect('clicked', () => this._timers.add(minutes));
            row.add_child(chip);
        }
        card.add_child(row);
        this._timerRows = column('nova-timers');
        card.add_child(this._timerRows);
        this._fillTimers();
    }

    _fillTimers() {
        const rows = this._timerRows;
        if (!rows)
            return;
        rows.destroy_all_children();
        rows.visible = this._timers.list.length > 0;
        for (const timer of this._timers.list) {
            const row = new St.BoxLayout({style_class: 'nova-row'});
            const left = text('nova-timer-left', clock(this._timers.left(timer)), {x_expand: true});
            left._timer = timer;
            row.add_child(left);
            row.add_child(text('nova-card-note', timer.label));
            const stop = this._roundButton('window-close-symbolic', `Stop the ${timer.label} timer`);
            stop.connect('clicked', () => this._timers.remove(timer));
            row.add_child(stop);
            row._left = left;
            rows.add_child(row);
        }
    }

    _buildNotes(body) {
        const {card} = this._card(body, 'Notes');
        this._notes = new Notes();
        card.add_child(this._notes.actor);
    }

    _buildPower(body) {
        const {card} = this._card(body, 'Power mode', {visible: false});
        const row = new St.BoxLayout({style_class: 'nova-chips'});
        const buttons = new Map();
        for (const [id, name, icon] of PROFILES) {
            const inner = new St.BoxLayout({style_class: 'nova-mode', x_align: Clutter.ActorAlign.CENTER});
            inner.add_child(new St.Icon({icon_name: icon}));
            inner.add_child(text('', name));
            const b = new St.Button({
                style_class: 'nova-chip', child: inner, can_focus: true, x_expand: true,
                accessible_name: name, visible: false,
            });
            b.connect('clicked', () => {
                if (this._power)
                    this._power.ActiveProfile = id;
            });
            buttons.set(id, b);
            row.add_child(b);
        }
        card.add_child(row);

        const deck = this._deck;
        const proxy = new ProfilesProxy(Gio.DBus.system, 'org.freedesktop.UPower.PowerProfiles',
            '/org/freedesktop/UPower/PowerProfiles', (_, error) => {
                if (error || !proxy.g_name_owner || this._deck !== deck)
                    return;
                this._power = proxy;
                const sync = () => {
                    const offered = (proxy.Profiles ?? []).map(p => p.Profile.deepUnpack());
                    for (const [id, b] of buttons) {
                        b.visible = offered.includes(id);
                        if (proxy.ActiveProfile === id)
                            b.add_style_class_name('on');
                        else
                            b.remove_style_class_name('on');
                    }
                    card.visible = offered.length > 1;
                };
                proxy.connectObject('g-properties-changed', sync, this);
                sync();
            });
    }

    _roundButton(icon, name) {
        return new St.Button({
            style_class: 'nova-round',
            child: new St.Icon({icon_name: icon}),
            can_focus: true,
            accessible_name: name,
            y_align: Clutter.ActorAlign.CENTER,
        });
    }

    // -- once a second, while it's open -----------------------------------------------------

    _tick() {
        for (const row of this._timerRows ?? [])
            row._left.text = clock(this._timers.left(row._left._timer));
        this._readSystem().catch(logError);
        if (this._ticks++ % APPS_EVERY === 0)
            this._readApps().catch(logError);
    }

    async _readSystem() {
        const reader = this._reader;
        const [cpu, mem, temp, net] = await Promise.all(
            [reader.cpu(), reader.memory(), reader.temperature(), reader.network()]);
        const s = this._stats;
        if (!s || this._reader !== reader)
            return;
        if (cpu !== null) {
            s.cpu.drawing.push(cpu);
            s.cpu.value.text = `${Math.round(cpu * 100)}%`;
        }
        s.mem.drawing.push(mem.used / mem.total);
        s.mem.value.text = `${bytes(mem.used)} of ${bytes(mem.total, 0)}`;
        s.net.text = `↓ ${bytes(net.down)}/s   ↑ ${bytes(net.up)}/s`;
        const parts = [];
        if (temp !== null)
            parts.push(`${Math.round(temp)} °C`);
        if (mem.swapTotal)
            parts.push(`Swap ${bytes(mem.swapUsed)} of ${bytes(mem.swapTotal, 0)}`);
        s.detail.text = parts.join('   ·   ');
        s.detail.visible = parts.length > 0;
    }

    async _readApps() {
        const deck = this._deck;
        const apps = (await appMemory()).slice(0, APPS_SHOWN);
        if (!this._appRows || this._deck !== deck)
            return;
        // keep the rows while the order is the same, so a button isn't replaced under the pointer
        const rows = [...this._appRows];
        if (rows.length === apps.length && rows.every((r, i) => r._app === apps[i].app)) {
            rows.forEach((r, i) => r._show(apps[i].bytes, apps[0].bytes));
            return;
        }
        this._appRows.destroy_all_children();
        if (!apps.length)
            this._appRows.add_child(text('nova-card-note', 'No apps are open'));
        for (const {app, bytes: used, tabs} of apps) {
            const row = new St.BoxLayout({style_class: 'nova-row'});
            row.add_child(app.create_icon_texture(28));
            const middle = column('nova-app-middle', {x_expand: true, y_align: Clutter.ActorAlign.CENTER});
            const line = new St.BoxLayout();
            line.add_child(text('nova-app-name', app.get_name() + (tabs ? ' and what runs in it' : ''),
                {x_expand: true}));
            const value = text('nova-app-value');
            line.add_child(value);
            const track = new St.Widget({style_class: 'nova-bar', x_expand: true});
            const fill = new St.Widget({style_class: 'nova-bar-fill'});
            track.add_child(fill);
            middle.add_child(line);
            middle.add_child(track);
            row.add_child(middle);
            const quit = this._roundButton('window-close-symbolic', `Quit ${app.get_name()}`);
            quit.connect('clicked', () => {
                app.request_quit();             // asks: an app with unsaved work can say no
                row.opacity = 120;
            });
            row.add_child(quit);
            row._app = app;
            row._show = (n, most) => {
                value.text = bytes(n);
                fill._share = n / most;
                fill.width = Math.round(track.width * fill._share);
            };
            track.connect('notify::width', () => {
                fill.width = Math.round(track.width * (fill._share ?? 0));
            });
            this._appRows.add_child(row);
            row._show(used, apps[0].bytes);
        }
    }
}
