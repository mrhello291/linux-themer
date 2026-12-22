// MPRIS media controller for Graphite Notch (GNOME Shell 50)
//
// Wraps GNOME Shell's built-in MprisSource so any MPRIS player (Spotify,
// browsers, VLC, Rhythmbox) feeds the pill & expanded notch card. Track
// position / length are only queried while the expanded card is open.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import * as Mpris from 'resource:///org/gnome/shell/ui/mpris.js';

export class MprisController {
    constructor({onStateChanged, onTrackPeek} = {}) {
        this._onStateChanged = onStateChanged ?? (() => {});
        this._onTrackPeek = onTrackPeek ?? (() => {});

        this._source = null;
        this._players = new Set();
        this._activePlayer = null;
        this._lastTrackKey = '';
        this._lastStatus = '';
    }

    enable() {
        this._source = new Mpris.MprisSource();

        for (const player of this._source.players)
            this._attachPlayer(player);

        this._source.connectObject(
            'player-added', (_, player) => this._attachPlayer(player),
            'player-removed', (_, player) => this._detachPlayer(player),
            this);

        this._selectActivePlayer();
    }

    disable() {
        for (const player of this._players)
            player.disconnectObject(this);
        this._players.clear();
        this._source?.disconnectObject(this);
        this._source = null;
        this._activePlayer = null;
        this._lastTrackKey = '';
        this._lastStatus = '';
    }

    get activeState() {
        return this._snapshot(this._activePlayer);
    }

    playPause() {
        this._activePlayer?.playPause();
    }

    next() {
        if (this._activePlayer?.canGoNext)
            this._activePlayer.next();
    }

    previous() {
        if (this._activePlayer?.canGoPrevious)
            this._activePlayer.previous();
    }

    raise() {
        this._activePlayer?.raise();
    }

    async queryProgress() {
        const player = this._activePlayer;
        if (!player?._playerProxy || !player?._busName)
            return null;

        const metadata = player._playerProxy.Metadata;
        let lengthUs = 0;
        if (metadata && metadata['mpris:length']) {
            try {
                lengthUs = Number(metadata['mpris:length'].deepUnpack()) || 0;
            } catch {
                lengthUs = 0;
            }
        }
        if (lengthUs <= 0)
            return null;

        try {
            const reply = await new Promise((resolve, reject) => {
                Gio.DBus.session.call(
                    player._busName,
                    '/org/mpris/MediaPlayer2',
                    'org.freedesktop.DBus.Properties',
                    'Get',
                    new GLib.Variant('(ss)', ['org.mpris.MediaPlayer2.Player', 'Position']),
                    new GLib.VariantType('(v)'),
                    Gio.DBusCallFlags.NONE,
                    400,
                    null,
                    (conn, res) => {
                        try {
                            resolve(conn.call_finish(res));
                        } catch (e) {
                            reject(e);
                        }
                    });
            });
            const [inner] = reply.deepUnpack();
            const posUs = Math.max(0, Number(inner?.deepUnpack?.() ?? inner) || 0);
            return {
                positionSec: Math.floor(posUs / 1_000_000),
                lengthSec: Math.floor(lengthUs / 1_000_000),
                fraction: Math.max(0, Math.min(1, posUs / lengthUs)),
            };
        } catch {
            return null;
        }
    }

    _attachPlayer(player) {
        if (this._players.has(player))
            return;
        this._players.add(player);
        player.connectObject('changed', () => this._selectActivePlayer(), this);
        this._selectActivePlayer();
    }

    _detachPlayer(player) {
        if (!this._players.has(player))
            return;
        player.disconnectObject(this);
        this._players.delete(player);
        this._selectActivePlayer();
    }

    _selectActivePlayer() {
        const list = [...this._players].filter(p => p.canPlay);
        const playing = list.find(p => p.status === 'Playing');
        const nextActive = playing ?? list.find(p => p.trackTitle) ?? null;

        this._activePlayer = nextActive;
        const snap = this._snapshot(nextActive);
        this._onStateChanged(snap);

        if (snap) {
            const trackKey = `${snap.appName}::${snap.title}::${snap.artist}`;
            const startedPlaying = snap.status === 'Playing' && this._lastStatus !== 'Playing';
            const changedTrack = snap.status === 'Playing' && trackKey !== this._lastTrackKey;
            this._lastTrackKey = trackKey;
            this._lastStatus = snap.status;
            if (changedTrack || startedPlaying)
                this._onTrackPeek(snap);
        } else {
            this._lastTrackKey = '';
            this._lastStatus = '';
        }
    }

    _snapshot(player) {
        if (!player)
            return null;
        const artists = Array.isArray(player.trackArtists)
            ? player.trackArtists.filter(Boolean).join(', ')
            : '';
        return {
            player,
            title: player.trackTitle || 'Unknown track',
            artist: artists || 'Unknown artist',
            coverUrl: player.trackCoverUrl || '',
            appName: player.app?.get_name() ?? player.source?.title ?? 'Media',
            status: player.status || 'Stopped',
            canGoNext: !!player.canGoNext,
            canGoPrevious: !!player.canGoPrevious,
        };
    }
}
