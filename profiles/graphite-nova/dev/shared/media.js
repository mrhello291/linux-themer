// What's playing, and its cover.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import * as Mpris from 'resource:///org/gnome/shell/ui/mpris.js';

Gio._promisify(Gio.File.prototype, 'load_contents_async');
Gio._promisify(Gio.File.prototype, 'replace_contents_bytes_async', 'replace_contents_finish');

const CACHE = GLib.build_filenamev([GLib.get_user_cache_dir(), 'graphite-nova', 'covers']);
const KEEP_COVERS = 24;

function forgetOldCovers() {
    const dir = Gio.File.new_for_path(CACHE);
    const files = [];
    try {
        const list = dir.enumerate_children('standard::name,time::modified', Gio.FileQueryInfoFlags.NONE, null);
        for (let info = list.next_file(null); info; info = list.next_file(null))
            files.push([info.get_modification_date_time()?.to_unix() ?? 0, list.get_child(info)]);
    } catch {
        return;
    }
    files.sort((a, b) => b[0] - a[0]);
    for (const [, file] of files.slice(KEEP_COVERS))
        file.delete_async(GLib.PRIORITY_LOW, null, null);
}

// A local file:// URI for a cover. Players such as Spotify give a web address; St would load
// that in the shell's main loop and freeze it on a slow network, so it's fetched aside first.
async function localCover(url) {
    if (!url)
        return null;
    if (url.startsWith('file://'))
        return url;
    if (!url.startsWith('https://') && !url.startsWith('http://'))
        return null;
    const name = GLib.compute_checksum_for_string(GLib.ChecksumType.SHA256, url, -1);
    const copy = Gio.File.new_for_path(GLib.build_filenamev([CACHE, name]));
    if (!copy.query_exists(null)) {
        const [bytes] = await Gio.File.new_for_uri(url).load_contents_async(null);
        GLib.mkdir_with_parents(CACHE, 0o700);
        await copy.replace_contents_bytes_async(new GLib.Bytes(bytes), null, false,
            Gio.FileCreateFlags.PRIVATE, null);
        forgetOldCovers();
    }
    return copy.get_uri();
}

// Paint a cover into bin with rounded corners; the fallback icon shows until it's there.
export function showCover(bin, fallback, url, radius) {
    bin._novaCover = url;
    const clear = () => {
        bin.set_style(null);
        fallback.visible = true;
    };
    if (!url) {
        clear();
        return;
    }
    localCover(url).then(uri => {
        if (bin._novaCover !== url)
            return;                 // another track came in meanwhile, or the card is gone
        if (!uri) {
            clear();
            return;
        }
        bin.set_style(`background-image: url("${uri.replace(/["\\]/g, encodeURIComponent)}"); ` +
            `background-size: cover; background-position: center; border-radius: ${radius}px;`);
        fallback.visible = false;
    }).catch(() => {
        if (bin._novaCover === url)
            clear();
    });
}

// The player to show: the one playing, else the last one with a track.
export class NowPlaying {
    constructor(onChanged) {
        this._onChanged = onChanged;
        this._source = new Mpris.MprisSource();
        this._players = new Set();
        this._source.connectObject(
            'player-added', (_, p) => this._add(p),
            'player-removed', (_, p) => this._remove(p), this);
        this._source.players.forEach(p => this._add(p));
    }

    get player() {
        const all = [...this._players].filter(p => p.canPlay);
        return all.find(p => p.status === 'Playing') ?? all.find(p => p.trackTitle) ?? null;
    }

    _add(player) {
        if (this._players.has(player))
            return;
        this._players.add(player);
        player.connectObject('changed', () => this._onChanged(this.player), this);
        this._onChanged(this.player);
    }

    _remove(player) {
        if (!this._players.delete(player))
            return;
        player.disconnectObject(this);
        this._onChanged(this.player);
    }

    destroy() {
        this._players.forEach(p => p.disconnectObject(this));
        this._players.clear();
        this._source.disconnectObject(this);
        this._source = null;
    }
}
