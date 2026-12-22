// The laptop's battery, from UPower.

import Gio from 'gi://Gio';

const IFACE = `<node><interface name="org.freedesktop.UPower.Device">
  <property name="IsPresent" type="b" access="read"/>
  <property name="Percentage" type="d" access="read"/>
  <property name="State" type="u" access="read"/>
  <property name="TimeToEmpty" type="x" access="read"/>
  <property name="TimeToFull" type="x" access="read"/>
</interface></node>`;
const Proxy = Gio.DBusProxy.makeProxyWrapper(IFACE);

export const CHARGING = 1, DISCHARGING = 2, FULL = 4;

export class Battery {
    // onChanged(battery) on every change, and once when it's ready
    constructor(onChanged) {
        this._cancel = new Gio.Cancellable();
        this._proxy = null;
        const proxy = new Proxy(Gio.DBus.system, 'org.freedesktop.UPower',
            '/org/freedesktop/UPower/devices/DisplayDevice', (_, error) => {
                if (error || this._cancel.is_cancelled())
                    return;
                this._proxy = proxy;
                proxy.connectObject('g-properties-changed', () => onChanged(this), this);
                onChanged(this);
            }, this._cancel);
    }

    get present() {
        return !!this._proxy?.IsPresent;
    }

    get level() {
        return (this._proxy?.Percentage ?? 0) / 100;
    }

    get state() {
        return this._proxy?.State ?? 0;
    }

    get plugged() {
        return this.present && this.state !== DISCHARGING && this.state !== 0;
    }

    // "2 h 10 min", or '' while UPower is still working it out
    get timeLeft() {
        const s = Number(this.state === CHARGING ? this._proxy?.TimeToFull : this._proxy?.TimeToEmpty) || 0;
        if (s < 60)
            return '';
        const h = Math.floor(s / 3600), m = Math.round((s % 3600) / 60);
        return h ? `${h} h ${m} min` : `${m} min`;
    }

    destroy() {
        this._cancel.cancel();
        this._proxy?.disconnectObject(this);
        this._proxy = null;
    }
}
