// Nova widgets (linux-themer profile "graphite-nova")
//
// A clock with the date and the next event, the weather, what's playing, and three rings (CPU,
// memory, battery), drawn in the shell's background layer: above the wallpaper, below every window.
// Right-clicking between them still opens the desktop's own menu.
//
// A widget fades out while a window is over it: Graphite's windows are see-through, and a
// clock behind a list of files makes both hard to read.
//
// Cheap on purpose: the rings are read every few seconds and not at all while they're out
// of sight, and nothing is animated while it's idle. A widget that's switched off isn't built.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import GnomeDesktop from 'gi://GnomeDesktop';
import GObject from 'gi://GObject';
import Gio from 'gi://Gio';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Calendar from 'resource:///org/gnome/shell/ui/calendar.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

import {Battery} from './battery.js';
import {NowPlaying, showCover} from './media.js';
import {SystemReader} from './system.js';
import {Weather, describe} from './weather.js';

const READ_EVERY_S = 4;
const FADE_MS = 180;
const SWAP_MS = 110;                // one city out, and the next one in
const TOUCH = 8;                    // a window's edge may come this close before a widget steps back
const MINUTE = 60 * 1000;
const DAY = 24 * 60 * MINUTE;
const SWITCHES = ['show-clock', 'show-event', 'show-weather', 'show-music', 'show-rings'];

const Ring = GObject.registerClass(
class NovaRing extends St.DrawingArea {
    _init() {
        super._init({style_class: 'nova-ring-drawing'});
        this._value = 0;
        this._alert = false;
    }

    set(value, alert = false) {
        if (Math.abs(value - this._value) < 0.004 && alert === this._alert)
            return;
        this._value = value;
        this._alert = alert;
        this.queue_repaint();
    }

    vfunc_repaint() {
        const cr = this.get_context();
        const [w, h] = this.get_surface_size();
        const line = Math.max(3, w * 0.075);
        const r = Math.min(w, h) / 2 - line / 2;
        cr.setLineWidth(line);
        cr.setLineCap(1);                                   // round
        cr.setSourceRGBA(1, 1, 1, 0.13);
        cr.arc(w / 2, h / 2, r, 0, 2 * Math.PI);
        cr.stroke();
        if (this._value > 0.005) {
            if (this._alert)
                cr.setSourceRGBA(0.808, 0.455, 0.467, 1);   // Graphite's rose, for "look at this"
            else
                cr.setSourceRGBA(0.659, 0.722, 0.792, 1);   // slate+
            const from = -Math.PI / 2;
            cr.arc(w / 2, h / 2, r, from, from + 2 * Math.PI * Math.min(1, this._value));
            cr.stroke();
        }
        cr.$dispose();
    }
});

function ringWidget(name) {
    const box = new St.BoxLayout({
        style_class: 'nova-ring',
        orientation: Clutter.Orientation.VERTICAL,
    });
    const stack = new St.Widget({layout_manager: new Clutter.BinLayout(), x_align: Clutter.ActorAlign.CENTER});
    const ring = new Ring();
    const value = new St.Label({
        style_class: 'nova-ring-value',
        x_expand: true, y_expand: true,
        x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER,
    });
    stack.add_child(ring);
    stack.add_child(value);
    box.add_child(stack);
    box.add_child(new St.Label({style_class: 'nova-ring-name', text: name, x_align: Clutter.ActorAlign.CENTER}));
    return {box, ring, value};
}

function label(style_class, text = '') {
    const l = new St.Label({style_class, text});
    l.clutter_text.ellipsize = Pango.EllipsizeMode.END;
    return l;
}

// GNOME's event source goes on using its connection when that's ready, destroyed or not. One
// that's still connecting (the widgets went again within a moment) is destroyed after that.
function dropEvents(events) {
    if (!events)
        return;
    if (events._initialized) {
        events.destroy();
        return;
    }
    const id = events.connect('notify::has-calendars', () => {
        events.disconnect(id);
        GLib.idle_add(GLib.PRIORITY_LOW, () => {
            events.destroy();
            return GLib.SOURCE_REMOVE;
        });
    });
}

export default class NovaWidgets extends Extension {
    enable() {
        // GNOME restarts extensions when one before them is switched, and when two of those
        // overlap it can enable one twice: the first set of widgets would stay on screen
        if (this._layer)
            this.disable();
        this._settings = this.getSettings();
        this._settings.connectObject(...SWITCHES.flatMap(key => [`changed::${key}`, () => this._rebuildSoon()]), this);
        this._build();
    }

    _build() {
        const on = key => this._settings.get_boolean(key);
        this._layer = new St.Widget({
            name: 'novaWidgets',
            style_class: 'nova-widgets',
            layout_manager: new Clutter.BinLayout(),
        });
        Main.layoutManager._backgroundGroup.add_child(this._layer);

        this._blocks = new Map();                           // widget → is a window over it?
        this._interface = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
        if (on('show-clock') || on('show-event'))
            this._buildClock(on('show-clock'), on('show-event'));
        if (on('show-weather'))
            this._buildWeather();
        if (on('show-music'))
            this._buildMedia();
        if (on('show-rings'))
            this._buildRings();
        this._watchTime();

        Main.layoutManager.connectObject('monitors-changed', () => this._place(), this);
        this._place();
        this._watchWindows();
    }

    disable() {
        if (this._rebuildId)
            GLib.source_remove(this._rebuildId);
        this._rebuildId = 0;
        this._settings?.disconnectObject(this);
        this._settings = null;
        this._clear();
    }

    // several switches changed together are one new set of widgets
    _rebuildSoon() {
        if (this._rebuildId)
            return;
        this._rebuildId = GLib.timeout_add(GLib.PRIORITY_DEFAULT_IDLE, 60, () => {
            this._rebuildId = 0;
            this._clear();
            this._build();
            return GLib.SOURCE_REMOVE;
        });
    }

    _clear() {
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = 0;
        if (this._coverId)
            GLib.source_remove(this._coverId);
        this._coverId = 0;
        for (const source of [Main.layoutManager, global.display, global.window_manager, global.workspace_manager])
            source.disconnectObject(this);
        this._clock?.disconnectObject(this);
        this._clock = null;
        this._interface?.disconnectObject(this);
        this._interface = null;
        this._events?.disconnectObject(this);
        dropEvents(this._events);
        this._events = null;
        this._time = this._date = this._event = null;
        this._weather?.destroy();
        this._weather = null;
        this._showWeather = null;
        this._gweather?.disconnectObject(this);
        this._gweather = null;
        this._playing?.destroy();
        this._playing = null;
        this._battery?.destroy();
        this._battery = null;
        this._reader = null;
        this._layer?.destroy();
        this._layer = null;
        this._blocks = null;
    }

    _place() {
        const m = Main.layoutManager.primaryMonitor;
        this._layer.visible = !!m;
        if (!m)
            return;
        this._layer.set_position(m.x, m.y);
        this._layer.set_size(m.width, m.height);
        Main.layoutManager._backgroundGroup.set_child_above_sibling(this._layer, null);
    }

    _addBlock(actor) {
        // not seen until it's known whether a window is over it: a see-through one would show it
        // for a moment, every time the screen is unlocked
        actor.opacity = 0;
        this._layer.add_child(actor);
        this._blocks.set(actor, null);
        actor.connect('notify::allocation', () => this._coverSoon());
    }

    // -- stepping back for windows ----------------------------------------------------------

    _watchWindows() {
        const soon = () => this._coverSoon();
        // restacked also comes when a window opens, closes, is minimised or changes workspace
        global.display.connectObject('restacked', soon, 'grab-op-end', soon, this);
        global.window_manager.connectObject('size-changed', soon, 'minimize', soon, 'unminimize', soon, this);
        global.workspace_manager.connectObject('active-workspace-changed', soon, this);
        this._coverSoon();
    }

    // several of those come together, and a new size is only known a moment later
    _coverSoon() {
        if (this._coverId)
            return;
        this._coverId = GLib.timeout_add(GLib.PRIORITY_DEFAULT_IDLE, 60, () => {
            this._coverId = 0;
            this._stepBack();
            return GLib.SOURCE_REMOVE;
        });
    }

    _stepBack() {
        const behind = [Meta.WindowType.DESKTOP, Meta.WindowType.DOCK];
        const frames = global.workspace_manager.get_active_workspace().list_windows()
            .filter(w => w.showing_on_its_workspace() && !behind.includes(w.get_window_type()))
            .map(w => w.get_frame_rect());
        for (const [actor, was] of this._blocks) {
            const [x, y] = actor.get_transformed_position();
            const [w, h] = actor.get_transformed_size();
            const over = w > 0 && frames.some(f =>
                f.x < x + w - TOUCH && f.x + f.width > x + TOUCH &&
                f.y < y + h - TOUCH && f.y + f.height > y + TOUCH);
            if (over === was)
                continue;
            this._blocks.set(actor, over);
            Shell.util_set_hidden_from_pick(actor, over);   // what can't be seen can't be clicked
            actor.ease({
                opacity: over ? 0 : 255,
                duration: FADE_MS,
                mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            });
        }
    }

    // -- the clock, the date and the next event ---------------------------------------------

    _buildClock(clock, event) {
        const box = new St.BoxLayout({
            style_class: 'nova-clock',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true, y_expand: true,
            x_align: Clutter.ActorAlign.START, y_align: Clutter.ActorAlign.START,
        });
        if (clock) {
            this._time = new St.Label({style_class: 'nova-clock-time'});
            this._date = new St.Label({style_class: 'nova-clock-date'});
            // the time's line box is taller than its figures: close the gap (St clips on a negative margin)
            this._date.translation_y = -14 * St.ThemeContext.get_for_stage(global.stage).scale_factor;
            box.add_child(this._time);
            box.add_child(this._date);
        }
        this._addBlock(box);
        if (!event)
            return;
        this._event = new St.BoxLayout({style_class: 'nova-event', visible: false,
            x_align: Clutter.ActorAlign.START});
        this._eventTime = new St.Label({style_class: 'nova-event-time', y_align: Clutter.ActorAlign.CENTER});
        this._eventName = label('nova-event-name');
        this._eventName.y_align = Clutter.ActorAlign.CENTER;
        this._event.add_child(this._eventTime);
        this._event.add_child(this._eventName);
        box.add_child(this._event);
        this._events = new Calendar.DBusEventSource();
        this._events.connectObject('changed', () => this._showNextEvent(), this);
    }

    // every minute, for the clock, the next event and the weather
    _watchTime() {
        this._shown = null;
        this._clock = new GnomeDesktop.WallClock();         // also right after waking up
        this._clock.connectObject('notify::clock', () => this._tick(), this);
        this._interface.connectObject('changed::clock-format', () => {
            this._shown = null;                             // 10:30 is written the same either way
            this._tick();
        }, this);
        this._tick();
    }

    get _h24() {
        return this._interface.get_string('clock-format') === '24h';
    }

    _tick() {
        const now = GLib.DateTime.new_now_local();
        const time = now.format(this._h24 ? '%H:%M' : '%-I:%M');
        if (this._shown === time)
            return;
        this._shown = time;
        if (this._time) {
            this._time.text = time;
            this._date.text = now.format('%A, %-d %B');
        }
        if (this._events) {
            const today = new Date();
            today.setHours(0, 0, 0, 0);
            this._events.requestRange(today, new Date(today.getTime() + 2 * DAY));
            this._showNextEvent();
        }
        this._weather?.check();
        this._showWeather?.();
    }

    _showNextEvent() {
        const now = new Date();
        const next = this._events.getEvents(now, new Date(now.getTime() + DAY))
            .filter(e => e.end - e.date < DAY && e.end > now)       // not the all-day ones
            .sort((a, b) => a.date - b.date)[0];
        this._event.visible = !!next;
        if (!next)
            return;
        const wait = Math.ceil((next.date - now) / MINUTE);
        this._eventTime.text = wait <= 0 ? 'Now'
            : wait < 60 ? `In ${wait} min`
                : GLib.DateTime.new_from_unix_local(next.date.getTime() / 1000).format(this._h24 ? '%H:%M' : '%-I:%M %p');
        this._eventName.text = next.summary || 'Event';
    }

    // -- the weather ------------------------------------------------------------------------

    _buildWeather() {
        const box = new St.BoxLayout({
            style_class: 'nova-weather-text',
            orientation: Clutter.Orientation.VERTICAL,
        });
        const widget = new St.Button({
            style_class: 'nova-weather',
            child: box,
            x_expand: true, y_expand: true,
            x_align: Clutter.ActorAlign.END, y_align: Clutter.ActorAlign.START,
            visible: false,
        });
        const end = {x_align: Clutter.ActorAlign.END};
        const now = new St.BoxLayout({style_class: 'nova-weather-now', ...end});
        const icon = new St.Icon({style_class: 'nova-weather-icon', y_align: Clutter.ActorAlign.CENTER});
        const temp = new St.Label({style_class: 'nova-weather-temp', y_align: Clutter.ActorAlign.CENTER});
        now.add_child(icon);
        now.add_child(temp);
        const place = new St.Label({style_class: 'nova-weather-place', ...end});
        const sky = new St.Label({style_class: 'nova-weather-sky', ...end});
        const hours = new St.BoxLayout({style_class: 'nova-weather-hours', ...end});
        for (const part of [now, place, sky, hours])
            box.add_child(part);
        // as under the clock, and the degree sign's own space at the end of the line
        const {scale_factor: scale} = St.ThemeContext.get_for_stage(global.stage);
        for (const part of [place, sky, hours])
            part.translation_y = -14 * scale;
        temp.translation_x = 6 * scale;
        this._addBlock(widget);

        // the wallpaper's own menu, as anywhere else on it
        const menu = new Clutter.ClickGesture({
            required_button: Clutter.BUTTON_SECONDARY,
            recognize_on_press: true,
        });
        menu.connect('recognize', () => {
            const {x, y} = menu.get_coords_abs();
            const {_bgManagers: managers, primaryIndex} = Main.layoutManager;
            Main.layoutManager.setDummyCursorGeometry(x, y, 0, 0);
            managers[primaryIndex]?.backgroundActor._backgroundMenu?.open();
        });
        widget.add_action(menu);

        this._gweather = new Gio.Settings({schema_id: 'org.gnome.GWeather4'});
        this._gweather.connectObject('changed::temperature-unit', () => this._showWeather(), this);
        this._weather = new Weather(this._settings, () => this._showWeather());

        const fill = (city, reading) => {
            const d = describe(reading, Date.now(), {
                h24: this._h24,
                fahrenheit: this._gweather.get_string('temperature-unit') === 'fahrenheit',
            });
            icon.icon_name = d.icon;
            temp.text = d.temp;
            place.text = d.asOf ? `${city.name}, as of ${d.asOf}` : city.name;
            sky.text = [d.text, d.range].filter(Boolean).join('  ·  ');
            hours.visible = d.hours.length > 0;
            hours.destroy_all_children();
            for (const h of d.hours) {
                const hour = new St.BoxLayout({
                    style_class: 'nova-weather-hour',
                    orientation: Clutter.Orientation.VERTICAL,
                });
                const middle = {x_align: Clutter.ActorAlign.CENTER};
                hour.add_child(new St.Label({style_class: 'nova-weather-hour-time', text: h.time, ...middle}));
                hour.add_child(new St.Icon({style_class: 'nova-weather-hour-icon', icon_name: h.icon, ...middle}));
                hour.add_child(new St.Label({style_class: 'nova-weather-hour-temp', text: h.temp, ...middle}));
                hours.add_child(hour);
            }
            widget.accessible_name = `${place.text}: ${d.temp}, ${sky.text}`;
        };

        this._showWeather = () => {
            const {city, reading, cities} = this._weather;
            box.remove_all_transitions();
            box.opacity = 255;
            widget.reactive = widget.track_hover = cities.length > 1;
            if (reading && !widget.visible) {
                // as in _addBlock: a window may be over it
                widget.opacity = 0;
                this._blocks.set(widget, null);
                this._coverSoon();                      // its size may be what it was: nothing else would ask
            }
            widget.visible = !!reading;
            if (reading)
                fill(city, reading);
        };
        widget.connect('clicked', () => {
            box.ease({
                opacity: 0,
                duration: SWAP_MS,
                mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                onComplete: () => {
                    this._weather.next();           // shows it, at full opacity
                    box.opacity = 0;
                    box.ease({opacity: 255, duration: 2 * SWAP_MS, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
                },
            });
        });
        this._showWeather();
    }

    // -- what's playing ---------------------------------------------------------------------

    _buildMedia() {
        const card = new St.BoxLayout({
            style_class: 'nova-media',
            x_expand: true, y_expand: true,
            x_align: Clutter.ActorAlign.START, y_align: Clutter.ActorAlign.END,
            visible: false,
        });
        const cover = new St.Bin({style_class: 'nova-media-cover', y_align: Clutter.ActorAlign.CENTER});
        const fallback = new St.Icon({icon_name: 'audio-x-generic-symbolic'});
        cover.set_child(fallback);
        const text = new St.BoxLayout({
            style_class: 'nova-media-text',
            orientation: Clutter.Orientation.VERTICAL,
            y_align: Clutter.ActorAlign.CENTER,
        });
        const title = label('nova-media-title'), artist = label('nova-media-artist');
        const controls = new St.BoxLayout({style_class: 'nova-media-controls'});
        const button = (icon, does) => {
            const b = new St.Button({style_class: 'nova-media-button', child: new St.Icon({icon_name: icon})});
            b.connect('clicked', () => this._playing?.player && does(this._playing.player));
            controls.add_child(b);
            return b;
        };
        const previous = button('media-skip-backward-symbolic', p => p.previous());
        const play = button('media-playback-start-symbolic', p => p.playPause());
        const next = button('media-skip-forward-symbolic', p => p.next());
        text.add_child(title);
        text.add_child(artist);
        text.add_child(controls);
        card.add_child(cover);
        card.add_child(text);
        this._addBlock(card);

        this._playing = new NowPlaying(player => {
            card.visible = !!player;
            if (!player) {
                showCover(cover, fallback, null, 0);
                return;
            }
            title.text = player.trackTitle || 'Unknown title';
            artist.text = (player.trackArtists ?? []).filter(Boolean).join(', ');
            artist.visible = !!artist.text;
            play.child.icon_name = player.status === 'Playing'
                ? 'media-playback-pause-symbolic' : 'media-playback-start-symbolic';
            for (const [b, can] of [[previous, player.canGoPrevious], [next, player.canGoNext]]) {
                b.reactive = !!can;
                b.opacity = can ? 255 : 90;
            }
            if (cover._novaCover !== player.trackCoverUrl)
                showCover(cover, fallback, player.trackCoverUrl, 14);
        });
    }

    // -- the rings --------------------------------------------------------------------------

    _buildRings() {
        const box = new St.BoxLayout({
            style_class: 'nova-rings',
            x_expand: true, y_expand: true,
            x_align: Clutter.ActorAlign.END, y_align: Clutter.ActorAlign.END,
        });
        const cpu = ringWidget('CPU'), mem = ringWidget('Memory'), bat = ringWidget('Battery');
        bat.box.visible = false;
        for (const r of [cpu, mem, bat])
            box.add_child(r.box);
        this._addBlock(box);

        this._battery = new Battery(b => {
            bat.box.visible = b.present;
            bat.value.text = `${Math.round(b.level * 100)}`;
            bat.ring.set(b.level, b.level <= 0.15 && !b.plugged);
        });
        this._reader = new SystemReader();
        const read = async () => {
            const reader = this._reader;
            const [c, m] = await Promise.all([reader.cpu(), reader.memory()]);
            if (this._reader !== reader)
                return;                                     // switched off meanwhile
            if (c !== null) {
                cpu.value.text = `${Math.round(c * 100)}`;
                cpu.ring.set(c, c > 0.92);
            }
            const used = m.used / m.total;
            mem.value.text = `${Math.round(used * 100)}`;
            mem.ring.set(used, used > 0.9);
        };
        read().catch(logError);
        this._timer = GLib.timeout_add_seconds(GLib.PRIORITY_LOW, READ_EVERY_S, () => {
            if (!this._blocks.get(box) && !Main.overview.visible && !Main.sessionMode.isLocked)
                read().catch(logError);
            return GLib.SOURCE_CONTINUE;
        });
    }
}
