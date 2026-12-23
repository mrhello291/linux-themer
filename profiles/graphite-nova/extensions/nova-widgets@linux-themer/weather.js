// The weather for a few cities, from Open-Meteo (open-meteo.com), which needs no account.
//
// All cities are asked for together, at most every half hour, and what came is kept in a
// file: without internet, or right after logging in, the last reading is still there.
//
// Which city shows: the one that was last on. With GNOME's location switch on, the one you
// are in, as soon as that's another one than before. Your position is compared with the
// cities here, on this computer; Open-Meteo only ever gets the cities' own positions.

import Geoclue from 'gi://Geoclue';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Soup from 'gi://Soup?version=3.0';

Gio._promisify(Geoclue.Simple, 'new');
Gio._promisify(Gio.File.prototype, 'load_contents_async');
Gio._promisify(Gio.File.prototype, 'replace_contents_bytes_async', 'replace_contents_finish');
Gio._promisify(Soup.Session.prototype, 'send_and_read_async');

const SERVICE = 'https://api.open-meteo.com/v1/forecast';
const DIR = GLib.build_filenamev([GLib.get_user_data_dir(), 'graphite-nova']);
const FILE = GLib.build_filenamev([DIR, 'weather.json']);

const MINUTE = 60 * 1000;
const HOUR = 60 * MINUTE;
const FRESH = 30 * MINUTE;
const RETRY = [2, 5, 15].map(m => m * MINUTE);      // after a failure; then every 15 minutes
const OLD = 90 * MINUTE;                            // from here on it says when it's from
const NEAR_KM = 150;                                // further from every city: you're in none of them
const LOCATE_S = 30;

// what the World Meteorological Organization's codes mean, and Adwaita's icon for each
const SKY = [
    [[0], 'Clear', 'clear'],
    [[1], 'Mostly clear', 'clear'],
    [[2], 'Partly cloudy', 'few-clouds'],
    [[3], 'Overcast', 'overcast'],
    [[45, 48], 'Fog', 'fog'],
    [[51, 53, 55], 'Drizzle', 'showers-scattered'],
    [[56, 57], 'Freezing drizzle', 'showers-scattered'],
    [[61], 'Light rain', 'showers-scattered'],
    [[63], 'Rain', 'showers'],
    [[65], 'Heavy rain', 'showers'],
    [[66, 67], 'Freezing rain', 'showers'],
    [[71], 'Light snow', 'snow'],
    [[73, 77], 'Snow', 'snow'],
    [[75], 'Heavy snow', 'snow'],
    [[80, 81], 'Showers', 'showers-scattered'],
    [[82], 'Heavy showers', 'showers'],
    [[85, 86], 'Snow showers', 'snow'],
    [[95], 'Thunderstorm', 'storm'],
    [[96, 99], 'Thunderstorm with hail', 'storm'],
];

export function sky(code, day) {
    const [, text, icon] = SKY.find(([codes]) => codes.includes(code)) ?? [null, '', 'overcast'];
    const night = !day && ['clear', 'few-clouds'].includes(icon) ? '-night' : '';
    return {text, icon: `weather-${icon}${night}-symbolic`};
}

export function distanceKm(a, b) {
    const rad = Math.PI / 180;
    const h = Math.sin((b.lat - a.lat) * rad / 2) ** 2 +
        Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin((b.lon - a.lon) * rad / 2) ** 2;
    return 12742 * Math.asin(Math.sqrt(h));
}

const keyOf = city => `${city.lat.toFixed(2)},${city.lon.toFixed(2)}`;

function number(n) {
    if (!Number.isFinite(n))
        throw new Error('the forecast lacks a number');
    return n;
}

// Open-Meteo's answer → one reading per city, in the order they were asked for
export function parse(text, count, now) {
    const all = [JSON.parse(text)].flat();
    if (all.length !== count)
        throw new Error(`${all.length} forecasts for ${count} cities`);
    return all.map(({current, hourly, daily, utc_offset_seconds: offset}) => ({
        fetched: now,
        at: number(current.time) * 1000,
        offset: number(offset),
        temp: number(current.temperature_2m),
        code: number(current.weather_code),
        day: !!current.is_day,
        // the last hours of a forecast can be empty
        hours: hourly.time.map((t, i) => ({
            at: t * 1000,
            temp: hourly.temperature_2m[i],
            code: hourly.weather_code[i],
            day: !!hourly.is_day[i],
        })).filter(h => Number.isFinite(h.temp)),
        days: daily.time.map((t, i) => ({
            at: t * 1000,
            max: daily.temperature_2m_max[i],
            min: daily.temperature_2m_min[i],
        })).filter(d => Number.isFinite(d.max) && Number.isFinite(d.min)),
    }));
}

// What to write down for a reading at this moment. hours: how many of the coming ones
export function describe(reading, now, {h24 = true, fahrenheit = false, hours = 5} = {}) {
    const degrees = c => {
        const n = Math.round(fahrenheit ? c * 9 / 5 + 32 : c);
        return `${n < 0 ? '−' : ''}${Math.abs(n)}°`;
    };
    const dayOf = t => reading.days.find(d => d.at <= t && t < d.at + 24 * HOUR);
    const today = dayOf(now) ?? dayOf(reading.at);
    const {text, icon} = sky(reading.code, reading.day);

    let asOf = '';
    if (Math.abs(now - reading.at) > OLD) {
        const at = GLib.DateTime.new_from_unix_local(reading.at / 1000);
        const sameDay = at.format('%F') === GLib.DateTime.new_from_unix_local(now / 1000).format('%F');
        const recent = Math.abs(now - reading.at) < 6 * 24 * HOUR;
        asOf = at.format(`${sameDay ? '' : recent ? '%a ' : '%-d %b '}${h24 ? '%H:%M' : '%-I:%M %p'}`);
    }
    return {
        temp: degrees(reading.temp),
        icon,
        text,
        range: today ? `${degrees(today.max)} / ${degrees(today.min)}` : '',
        asOf,
        // in the city's own time
        hours: reading.hours.filter(h => h.at > now).slice(0, hours).map(h => ({
            time: GLib.DateTime.new_from_unix_utc(h.at / 1000 + reading.offset).format(h24 ? '%H' : '%-I %p'),
            icon: sky(h.code, h.day).icon,
            temp: degrees(h.temp),
        })),
    };
}

export class Weather {
    // onChanged() whenever there's something else to show
    constructor(settings, onChanged) {
        this._settings = settings;
        this._onChanged = onChanged;
        this._cancel = new Gio.Cancellable();
        this._session = new Soup.Session({timeout: 30});
        this._state = {city: null, located: null, readings: {}};
        this._failures = 0;
        this._notBefore = 0;

        this._location = new Gio.Settings({schema_id: 'org.gnome.system.location'});
        this._location.connectObject('changed::enabled', () => {
            this._stopLocating?.();
            this._locate();
        }, this);
        this._settings.connectObject('changed::cities', () => {
            this._readCities();
            this._onChanged();
            this._again();
        }, this);
        this._network = Gio.NetworkMonitor.get_default();
        this._network.connectObject('network-changed', (_, available) => available && this._soon(), this);

        this._readCities();
        this._load().catch(logError);
    }

    get cities() {
        return this._cities;
    }

    get city() {
        return this._cities.find(c => c.name === this._state.city) ?? this._cities[0] ?? null;
    }

    get reading() {
        return this.city ? this._state.readings[keyOf(this.city)] ?? null : null;
    }

    // the next city in the list
    next() {
        if (this._cities.length < 2)
            return;
        this._show(this._cities[(this._cities.indexOf(this.city) + 1) % this._cities.length]);
    }

    // called every minute: asks for new readings when the ones here are half an hour old
    check() {
        const now = Date.now();
        const stale = c => Math.abs(now - (this._state.readings[keyOf(c)]?.fetched ?? 0)) >= FRESH;
        if (!this._loaded || this._busy || now < this._notBefore || !this._cities.some(stale))
            return;
        this._busy = true;
        this._locate();
        this._fetch(this._cities).then(() => {
            this._failures = 0;
            this._notBefore = 0;
        }).catch(e => {
            if (this._cancel.is_cancelled())
                return;
            // offline is nothing special: the last reading stays
            this._notBefore = Date.now() + RETRY[Math.min(this._failures++, RETRY.length - 1)];
            console.debug(`Nova widgets: no new weather: ${e.message}`);
        }).finally(() => {
            this._busy = false;
        });
    }

    destroy() {
        this._cancel.cancel();
        this._session.abort();
        for (const source of [this._settings, this._location, this._network])
            source.disconnectObject(this);
        if (this._soonId)
            GLib.source_remove(this._soonId);
        this._soonId = 0;
        this._stopLocating?.();
        this._onChanged = () => {};
    }

    _readCities() {
        this._cities = this._settings.get_value('cities').deepUnpack()
            .map(([name, lat, lon]) => ({name, lat, lon}))
            .filter(c => c.name && Math.abs(c.lat) <= 90 && Math.abs(c.lon) <= 180);
    }

    _show(city) {
        this._state.city = city.name;
        this._save();
        this._onChanged();
    }

    // back online, or another list of cities: don't sit out the wait after a failure
    _again() {
        this._failures = 0;
        this._notBefore = 0;
        this.check();
    }

    // names can't be looked up yet in the first moment of a connection
    _soon() {
        if (this._soonId)
            return;
        this._soonId = GLib.timeout_add_seconds(GLib.PRIORITY_LOW, 4, () => {
            this._soonId = 0;
            this._again();
            return GLib.SOURCE_REMOVE;
        });
    }

    async _fetch(cities) {
        const list = of => cities.map(c => of(c).toFixed(2)).join(',');
        const query = [
            `latitude=${list(c => c.lat)}`,
            `longitude=${list(c => c.lon)}`,
            'current=temperature_2m,weather_code,is_day',
            'hourly=temperature_2m,weather_code,is_day',
            'daily=temperature_2m_max,temperature_2m_min',
            'forecast_days=3', 'timezone=auto', 'timeformat=unixtime',
        ].join('&');
        const message = Soup.Message.new('GET', `${this._service ?? SERVICE}?${query}`);
        const bytes = await this._session.send_and_read_async(message, GLib.PRIORITY_LOW, this._cancel);
        if (message.status_code !== 200)
            throw new Error(`Open-Meteo answered ${message.status_code}`);
        const readings = parse(new TextDecoder().decode(bytes.get_data()), cities.length, Date.now());
        // only the cities asked for: ones taken off the list don't stay in the file
        this._state.readings = Object.fromEntries(cities.map((c, i) => [keyOf(c), readings[i]]));
        this._save();
        this._onChanged();
    }

    // -- where you are ----------------------------------------------------------------------

    // Asks once and stops, so GNOME's "location in use" sign doesn't stay on
    _locate() {
        if (this._stopLocating || !this._location.get_boolean('enabled') || this._cities.length < 2)
            return;
        const cancel = new Gio.Cancellable();
        let limit = GLib.timeout_add_seconds(GLib.PRIORITY_LOW, LOCATE_S, () => {
            limit = 0;
            cancel.cancel();
            return GLib.SOURCE_REMOVE;
        });
        const stop = this._stopLocating = () => {
            if (limit)
                GLib.source_remove(limit);
            limit = 0;
            cancel.cancel();
            this._stopLocating = null;
        };
        // the name GNOME's own weather and clock use: the location switch is what allows it
        Geoclue.Simple.new('org.gnome.Shell', Geoclue.AccuracyLevel.CITY, cancel).then(simple => {
            const {latitude, longitude} = simple.location;
            simple.get_client()?.call_stop(null, null);
            if (!this._cancel.is_cancelled() && this._location.get_boolean('enabled'))
                this._foundAt(latitude, longitude);
        }).catch(e => {
            if (!cancel.is_cancelled())
                console.debug(`Nova widgets: no location: ${e.message}`);
        }).finally(() => {
            if (this._stopLocating === stop)
                stop();
        });
    }

    _foundAt(lat, lon) {
        const [nearest] = this._cities.map(city => ({city, km: distanceKm({lat, lon}, city)}))
            .sort((a, b) => a.km - b.km);
        if (!nearest || nearest.km > NEAR_KM)
            return;
        // the same place as last time: a city picked by hand since then stays
        if (nearest.city.name === this._state.located)
            return;
        this._state.located = nearest.city.name;
        this._show(nearest.city);
    }

    // -- the file ---------------------------------------------------------------------------

    async _load() {
        try {
            const [data] = await Gio.File.new_for_path(FILE).load_contents_async(this._cancel);
            const {city, located, readings} = JSON.parse(new TextDecoder().decode(data));
            // whatever was picked in the meantime is newer
            this._state.city ??= city ?? null;
            this._state.located ??= located ?? null;
            for (const [key, r] of Object.entries(readings ?? {})) {
                if (Number.isFinite(r?.temp) && Array.isArray(r.hours) && Array.isArray(r.days))
                    this._state.readings[key] ??= r;
            }
        } catch (e) {
            if (this._cancel.is_cancelled())
                return;
            if (!e.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.NOT_FOUND))
                console.warn(`Nova widgets: the saved weather can't be read: ${e.message}`);
        }
        this._loaded = true;
        this._onChanged();
        this.check();
        this._locate();
    }

    _save() {
        if (!this._loaded)
            return;
        const text = JSON.stringify({...this._state, city: this.city?.name ?? null});
        this._saving = (this._saving ?? Promise.resolve()).then(async () => {
            GLib.mkdir_with_parents(DIR, 0o700);
            await Gio.File.new_for_path(FILE).replace_contents_bytes_async(
                new GLib.Bytes(new TextEncoder().encode(text)), null, false,
                Gio.FileCreateFlags.PRIVATE | Gio.FileCreateFlags.REPLACE_DESTINATION, null);
        }).catch(logError);
    }
}
