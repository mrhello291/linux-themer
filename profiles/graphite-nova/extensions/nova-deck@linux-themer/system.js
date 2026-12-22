// What the computer is doing, read from /proc and /sys when asked. Nothing runs in between.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';

Gio._promisify(Gio.File.prototype, 'load_contents_async');

const decoder = new TextDecoder();

export async function readText(path) {
    const [bytes] = await Gio.File.new_for_path(path).load_contents_async(null);
    return decoder.decode(bytes);
}

async function readNumber(path) {
    try {
        return Number(await readText(path)) || 0;
    } catch {
        return 0;
    }
}

function list(path) {
    const out = [];
    try {
        const dir = Gio.File.new_for_path(path).enumerate_children('standard::name',
            Gio.FileQueryInfoFlags.NONE, null);
        for (let i = dir.next_file(null); i; i = dir.next_file(null))
            out.push(i.get_name());
        dir.close(null);
    } catch {
        // not there on this computer
    }
    return out;
}

const CPU_SENSORS = ['coretemp', 'k10temp', 'zenpower', 'cpu_thermal'];
const VIRTUAL_NICS = /^(lo|docker|veth|br-|virbr|tun|tap|wg|vmnet|vboxnet)/;

export class SystemReader {
    constructor() {
        this._cpu = null;
        this._net = null;
        this._sensor = undefined;
    }

    // 0…1 since the last call (null the first time)
    async cpu() {
        const n = (await readText('/proc/stat')).split('\n', 1)[0].trim().split(/\s+/).slice(1, 9).map(Number);
        const idle = n[3] + n[4];
        const total = n.reduce((a, b) => a + b, 0);
        const last = this._cpu;
        this._cpu = {idle, total};
        if (!last || total <= last.total)
            return null;
        return Math.min(1, Math.max(0, 1 - (idle - last.idle) / (total - last.total)));
    }

    // bytes
    async memory() {
        const text = await readText('/proc/meminfo');
        const get = k => Number(text.match(new RegExp(`^${k}:\\s+(\\d+)`, 'm'))?.[1] ?? 0) * 1024;
        const total = get('MemTotal'), swapTotal = get('SwapTotal');
        return {total, used: total - get('MemAvailable'), swapTotal, swapUsed: swapTotal - get('SwapFree')};
    }

    // °C, or null when there's no sensor
    async temperature() {
        if (this._sensor === undefined) {
            this._sensor = null;
            for (const hw of list('/sys/class/hwmon')) {
                const dir = `/sys/class/hwmon/${hw}`;
                try {
                    if (CPU_SENSORS.includes((await readText(`${dir}/name`)).trim())) {
                        this._sensor = `${dir}/temp1_input`;
                        break;
                    }
                } catch {
                    // the next one
                }
            }
        }
        const t = this._sensor ? await readNumber(this._sensor) : 0;
        return t ? t / 1000 : null;
    }

    // bytes per second since the last call
    async network() {
        let down = 0, up = 0;
        for (const line of (await readText('/proc/net/dev')).split('\n').slice(2)) {
            const [name, rest] = line.trim().split(/:\s*/);
            if (!rest || VIRTUAL_NICS.test(name))
                continue;
            const n = rest.split(/\s+/).map(Number);
            down += n[0];
            up += n[8];
        }
        const now = GLib.get_monotonic_time() / 1e6;
        const last = this._net;
        this._net = {down, up, now};
        if (!last || now <= last.now)
            return {down: 0, up: 0};
        const s = now - last.now;
        return {down: Math.max(0, down - last.down) / s, up: Math.max(0, up - last.up) / s};
    }
}

const CGROUP = '/sys/fs/cgroup';
const TERMINAL = 'org.gnome.Ptyxis.desktop';

// Memory each running app holds: what its whole control group (all its processes) has in RAM
// and in swap. Unlike adding up processes, memory they share is counted once, and a browser's
// tabs count as the browser. Files the kernel keeps cached for the app are left out.
export async function appMemory() {
    const groups = new Map();       // app → Set of cgroup paths
    let slice = null;
    for (const app of Shell.AppSystem.get_default().get_running()) {
        const set = new Set();
        for (const pid of app.get_pids()) {
            try {
                const path = (await readText(`/proc/${pid}/cgroup`)).trim().split('::')[1];
                if (path) {
                    set.add(path);
                    slice ??= path.match(/^(.*\/user@\d+\.service)\//)?.[1];
                }
            } catch {
                // it has just quit
            }
        }
        groups.set(app, set);
    }
    // every terminal tab runs in a group of its own: they're the terminal's
    const terminal = [...groups.keys()].find(a => a.get_id() === TERMINAL);
    if (terminal && slice) {
        for (const name of list(`${CGROUP}${slice}/app.slice`)) {
            if (name.startsWith('ptyxis-spawn-'))
                groups.get(terminal).add(`${slice}/app.slice/${name}`);
        }
    }
    const out = [];
    for (const [app, paths] of groups) {
        let bytes = 0;
        for (const path of paths) {
            try {
                const stat = await readText(`${CGROUP}${path}/memory.stat`);
                bytes += Number(stat.match(/^anon (\d+)/m)?.[1] ?? 0);
                bytes += await readNumber(`${CGROUP}${path}/memory.swap.current`);
            } catch {
                // the group went away
            }
        }
        if (bytes > 0)
            out.push({app, bytes, tabs: app === terminal});
    }
    return out.sort((a, b) => b.bytes - a.bytes);
}

export function bytes(n, digits = 1) {
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let i = 0;
    while (n >= 1000 && i < units.length - 1) {
        n /= 1024;
        i++;
    }
    return `${i > 2 ? n.toFixed(digits) : Math.round(n)} ${units[i]}`;
}
