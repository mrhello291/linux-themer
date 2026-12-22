// Things the notch says by itself: the charger going in or out, Bluetooth devices coming
// and going. Both only listen; nothing is polled.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import {Battery} from './battery.js';

const BLUEZ = 'org.bluez';
const DEVICE = 'org.bluez.Device1';

export class NotchEvents {
    constructor(flash) {
        this._flash = flash;
        this._cancel = new Gio.Cancellable();
        this._plugged = null;
        this._battery = new Battery(b => this._onBattery(b));
        this._bluez = Gio.DBus.system.signal_subscribe(BLUEZ, 'org.freedesktop.DBus.Properties',
            'PropertiesChanged', null, DEVICE, Gio.DBusSignalFlags.NONE,
            (_bus, _sender, path, _iface, _signal, params) => {
                const connected = params.get_child_value(1).lookup_value('Connected', new GLib.VariantType('b'));
                if (connected)
                    this._onDevice(path, connected.get_boolean());
            });
    }

    _onBattery(battery) {
        if (!battery.present)
            return;
        const {plugged} = battery;
        const was = this._plugged;
        this._plugged = plugged;
        if (was === null || was === plugged)
            return;                             // the first reading, or only the level moved
        const percent = Math.round(battery.level * 100);
        const step = Math.min(100, Math.round(percent / 10) * 10);
        this._flash({
            icon: new Gio.ThemedIcon({names: [
                `battery-level-${step}${plugged ? '-charging' : ''}-symbolic`,
                plugged ? 'battery-good-charging-symbolic' : 'battery-good-symbolic']}),
            title: plugged ? 'Charging' : 'On battery',
            subtitle: `${percent}%`,
        });
    }

    _onDevice(path, connected) {
        Gio.DBus.system.call(BLUEZ, path, 'org.freedesktop.DBus.Properties', 'GetAll',
            new GLib.Variant('(s)', [DEVICE]), new GLib.VariantType('(a{sv})'),
            Gio.DBusCallFlags.NONE, 2000, this._cancel, (bus, res) => {
                let device;
                try {
                    [device] = bus.call_finish(res).deepUnpack();
                } catch {
                    return;                     // removed meanwhile, or the notch was switched off
                }
                const get = k => device[k]?.deepUnpack();
                const icon = get('Icon');
                this._flash({
                    icon: new Gio.ThemedIcon({names: [...icon ? [`${icon}-symbolic`] : [], 'bluetooth-active-symbolic']}),
                    title: get('Alias') || 'Bluetooth device',
                    subtitle: connected ? 'Connected' : 'Disconnected',
                });
            });
    }

    destroy() {
        this._cancel.cancel();
        Gio.DBus.system.signal_unsubscribe(this._bluez);
        this._battery.destroy();
    }
}
