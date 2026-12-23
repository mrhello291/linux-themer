// The notch's card: what's playing, and notifications.
//
//   1. A pill beside the clock while a media player is active; hovering or clicking it opens
//      the media card, which grows out of the notch and stays part of it.
//   2. Notifications drip out of the notch as a drop and settle just below it.
//
// The card draws no background: the ink behind it is two drops of liquid.js.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as MessageTray from 'resource:///org/gnome/shell/ui/messageTray.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';

import {HEIGHT} from './bar.js';
import {draw, drip, pour, reshape, shown, suck} from './liquid.js';
import {showCover} from './media.js';

const FADE_MS = 90;
const GAP = 12;                 // between the notch and a notification
const HOVER_BRIDGE_MS = 260;
const DWELL_MS = 170;           // on the song before its card opens: the pointer may only be passing
const TRACK_PEEK_MS = 3500;
const NOTIF_TIMEOUT_MS = 5200;
const CRITICAL_TIMEOUT_MS = 9000;
const EQ_TICK_MS = 280;

const EQ_HEIGHTS = [4, 7, 11, 14, 9, 13, 6];

function formatTime(totalSec) {
    const mins = Math.floor(totalSec / 60);
    const secs = totalSec % 60;
    return `${mins}:${secs < 10 ? '0' : ''}${secs}`;
}

function createEqualizer() {
    const box = new St.BoxLayout({
        style_class: 'graphite-eq',
        y_align: Clutter.ActorAlign.CENTER,
    });
    const bars = [];
    for (let i = 0; i < 4; i++) {
        const bar = new St.Widget({
            style_class: 'graphite-eq-bar',
            y_align: Clutter.ActorAlign.END,
            height: 4,
        });
        box.add_child(bar);
        bars.push(bar);
    }
    return {box, bars};
}

export class NotchUI {
    constructor({mpris, bar, liquid}) {
        this._mpris = mpris;
        this._bar = bar;
        this._ink = liquid.pair();
        this._to = null;            // where the ink is going
        this._seen = 0;
        this._leaving = false;      // closed, but its ink isn't back yet
        this._fromPill = false;

        this._mediaState = null;
        this._notifQueue = [];
        this._currentNotif = null;
        this._mode = 'closed'; // 'closed' | 'media-peek' | 'media-expanded' | 'notif-compact' | 'notif-expanded'
        this._pinned = false;
        this._cardHovered = false;
        this._pillHovered = false;

        this._hoverBridgeId = 0;
        this._dwellId = 0;
        this._autoHideId = 0;
        this._eqTimerId = 0;
        this._progressTimerId = 0;
        this._eqStep = 0;

        this._pill = null;
        this._pillEq = null;
        this._pillCover = null;
        this._pillFallback = null;
        this._pillLabel = null;

        this._chrome = null;
        this._surface = null;
        this._body = null;
        this._progressTrack = null;
        this._progressFill = null;
        this._cardEq = null;
    }

    enable() {
        this._buildPanelPill();
        this._buildCardChrome();

        Main.layoutManager.connectObject('monitors-changed', () => this._syncGeometry(), this);
        Main.overview.connectObject('showing', () => {
            if (this._mode === 'media-expanded' || this._mode === 'media-peek')
                this.close();
        }, this);
    }

    disable() {
        this._clearTimers();
        this._clearNotificationSignals();
        this._notifQueue = [];
        this._currentNotif = null;

        Main.layoutManager.disconnectObject(this);
        Main.overview.disconnectObject(this);

        this._ink.body.moved = null;
        if (this._chrome) {
            this._chrome.remove_all_transitions();
            Main.layoutManager.removeChrome(this._chrome);
            this._chrome.destroy();
            this._chrome = null;
        }

        if (this._pill) {
            this._pill.destroy();
            this._pill = null;
        }
    }

    get showsMedia() {
        return this._mode === 'media-expanded' || this._mode === 'media-peek';
    }

    // The notch came out, or went back
    syncCentre() {
        this._syncGeometry();
        this._syncEqualizerTimer();
    }

    setMediaState(state) {
        this._mediaState = state;
        this._updatePanelPill();

        if (!state) {
            if (this._mode === 'media-peek' || this._mode === 'media-expanded')
                this.close();
            this._syncEqualizerTimer();
            return;
        }

        if (this._mode === 'media-peek' || this._mode === 'media-expanded')
            this._renderMediaCard(this._mode === 'media-expanded');

        this._syncEqualizerTimer();
    }

    peekTrack(state) {
        if (!state)
            return;
        if (this._currentNotif || this._mode === 'media-expanded')
            return;
        // on the bare desktop the widget there shows it already
        if (this._bar.bare || this._bar.centre.out || Main.overview.visible)
            return;

        this._mediaState = state;
        this._openMode('media-peek', TRACK_PEEK_MS);
    }

    pushNotification(notification) {
        if (!notification)
            return;

        if (this._currentNotif === notification) {
            this._renderNotificationCard(this._mode === 'notif-expanded');
            this._scheduleAutoHide(this._notifDuration(notification));
            return;
        }

        if (!this._notifQueue.includes(notification))
            this._notifQueue.push(notification);

        if (!this._currentNotif && !this._leaving)
            this._showNextNotification();
        else
            this._updateQueueBadge();
    }

    // The calendar is open: what was waiting is in its list
    clear() {
        this._notifQueue = [];
        this.close();
    }

    close() {
        this._cancelAutoHide();
        this._cancelHoverBridge();
        this._stopProgressTimer();
        this._clearNotificationSignals();
        this._currentNotif = null;
        this._pinned = false;
        this._cardHovered = false;
        this._pillHovered = false;
        this._pill?.remove_style_class_name('active');

        if (this._mode === 'closed')
            return;
        const media = this.showsMedia;
        this._mode = 'closed';
        this._syncEqualizerTimer();

        const {body} = this._ink, into = {middle: this._to.from, bottom: this._bar.bottom};
        body.moved = null;
        this._to = null;
        this._leaving = true;
        this._surface.reactive = false;
        this._chrome.remove_all_transitions();
        this._chrome.ease({
            opacity: 0, duration: FADE_MS, mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            onComplete: () => this._chrome.hide(),
        });
        (media ? draw : suck)(this._ink, into, () => {
            this._leaving = false;
            this._fromPill = false;
            this._bar.hold(this._bar.centre, 'media', false);
            this._showNextNotification();
        });
    }

    // -- Panel Media Pill -------------------------------------------------

    _buildPanelPill() {
        this._pill = new PanelMenu.Button(0.5, 'Graphite Notch', true);
        this._pill.add_style_class_name('graphite-notch-pill');
        this._pill.visible = false;

        const inner = new St.BoxLayout({
            style_class: 'graphite-notch-pill-inner',
            y_align: Clutter.ActorAlign.CENTER,
        });

        this._pillCover = new St.Bin({
            style_class: 'graphite-notch-pill-cover',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._pillFallback = new St.Icon({icon_name: 'audio-x-generic-symbolic'});
        this._pillCover.set_child(this._pillFallback);

        this._pillLabel = new St.Label({
            style_class: 'graphite-notch-pill-label',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._pillLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;

        this._pillEq = createEqualizer();

        inner.add_child(this._pillCover);
        inner.add_child(this._pillLabel);
        inner.add_child(this._pillEq.box);
        this._pill.add_child(inner);

        this._pill.connect('enter-event', () => {
            this._pillHovered = true;
            this._cancelHoverBridge();
            this._dwellId ||= GLib.timeout_add(GLib.PRIORITY_DEFAULT, DWELL_MS, () => {
                this._dwellId = 0;
                if (this._pillHovered && this._mediaState && !this._currentNotif &&
                    this._mode !== 'media-expanded' && !this._menuOpen)
                    this._openFromPill();
                return GLib.SOURCE_REMOVE;
            });
        });

        this._pill.connect('leave-event', () => {
            this._pillHovered = false;
            this._scheduleHoverBridge();
        });

        this._pill.connect('button-press-event', () => {
            if (!this._mediaState || this._currentNotif)
                return Clutter.EVENT_PROPAGATE;
            if (this._mode === 'media-expanded' && this._pinned) {
                this.close();
            } else {
                this._pinned = true;
                this._pill.add_style_class_name('active');
                this._openFromPill();
            }
            return Clutter.EVENT_STOP;
        });

        Main.panel.addToStatusArea('graphite-notch', this._pill, 1, 'center');
    }

    get _menuOpen() {
        return !!Main.panel.menuManager.activeMenu?.isOpen;
    }

    // The notch stays out for as long as the card hangs from it
    _openFromPill() {
        this._fromPill = true;
        this._bar.hold(this._bar.centre, 'media', true);
        this._openMode('media-expanded');
    }

    _updatePanelPill() {
        if (!this._pill)
            return;

        if (!this._mediaState) {
            this._pill.visible = false;
            return;
        }

        this._pill.visible = true;
        this._pillLabel.text = this._mediaState.title;
        if (this._pillCover._novaCover !== this._mediaState.coverUrl)
            showCover(this._pillCover, this._pillFallback, this._mediaState.coverUrl, 99);

        if (this._mediaState.status === 'Playing')
            this._pillEq.box.remove_style_class_name('paused');
        else
            this._pillEq.box.add_style_class_name('paused');
    }

    // -- Dynamic Notch Card Chrome ----------------------------------------

    _buildCardChrome() {
        this._chrome = new St.Widget({
            layout_manager: new Clutter.BinLayout(),
            reactive: false,
            visible: false,
            opacity: 0,
        });

        this._surface = new St.BoxLayout({
            style_class: 'graphite-notch-surface',
            orientation: Clutter.Orientation.VERTICAL,
            reactive: true,
            track_hover: true,
        });

        this._body = new St.BoxLayout({
            style_class: 'graphite-notch-body',
            orientation: Clutter.Orientation.VERTICAL,
        });

        this._progressTrack = new St.Widget({
            style_class: 'graphite-notch-progress-track',
            layout_manager: new Clutter.BinLayout(),
            visible: false,
        });
        this._progressFill = new St.Widget({
            style_class: 'graphite-notch-progress-fill',
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
            width: 0,
        });
        this._progressTrack.add_child(this._progressFill);

        this._surface.add_child(this._body);
        this._surface.add_child(this._progressTrack);
        this._chrome.add_child(this._surface);

        this._surface.connect('enter-event', () => {
            this._cardHovered = true;
            this._cancelHoverBridge();
            this._cancelAutoHide();
            this._progressFill.remove_all_transitions();

            if (this._mode === 'media-peek') {
                this._openMode('media-expanded');
            } else if (this._mode === 'notif-compact' && this._currentNotif) {
                this._mode = 'notif-expanded';
                this._renderNotificationCard(true);
                this._syncGeometry();
            }
        });

        this._surface.connect('leave-event', () => {
            this._cardHovered = false;
            this._syncGeometry();

            if (this._currentNotif) {
                this._scheduleAutoHide(2400);
                this._animateCountdown(2400);
            } else if (this._mode === 'media-expanded' && !this._pinned) {
                this._scheduleHoverBridge();
            } else if (this._mode === 'media-peek') {
                this._scheduleAutoHide(1800);
            }
        });

        this._surface.connect('notify::height', () => this._syncGeometry());
        Main.layoutManager.addChrome(this._chrome);
    }

    _openMode(mode, autoHideMs = 0) {
        this._mode = mode;

        if (mode === 'media-peek' || mode === 'media-expanded') {
            this._renderMediaCard(mode === 'media-expanded');
            if (mode === 'media-expanded')
                this._startProgressTimer();
            else
                this._stopProgressTimer();
        } else {
            this._renderNotificationCard(mode === 'notif-expanded');
            this._stopProgressTimer();
        }

        if (!this._chrome.visible || this._leaving) {
            this._chrome.remove_all_transitions();
            this._chrome.opacity = 0;
            this._chrome.show();
        }
        this._leaving = false;
        this._syncGeometry();
        this._syncEqualizerTimer();

        if (autoHideMs > 0) {
            this._scheduleAutoHide(autoHideMs);
            this._animateCountdown(autoHideMs);
        } else {
            this._cancelAutoHide();
        }
    }

    // Where the card goes, and its ink with it
    _syncGeometry() {
        const {monitor} = this._bar;
        if (!this._chrome || !monitor || this._mode === 'closed')
            return;
        const compact = this._mode === 'media-peek' || this._mode === 'notif-compact';
        this._surface[compact ? 'add_style_class_name' : 'remove_style_class_name']('compact');
        const media = this.showsMedia, out = this._bar.centre.out;
        // the media card is one body with the notch, so it's never narrower than the notch
        const width = Math.max(compact ? 344 : 404, media && out ? this._bar.span + 28 : 0);
        this._surface.width = width;
        const height = this._surface.get_preferred_height(width)[1];
        const left = Math.round((monitor.width - width) / 2);
        // it makes room for the notch, but doesn't move back up while the pointer is on it
        if (!this._cardHovered || !this._to || this._bar.bottom > this._under)
            this._under = this._bar.bottom;
        const top = media ? (out ? HEIGHT - 4 : 2) : this._under + GAP;
        this._chrome.set_position(monitor.x + left, monitor.y + top);

        const to = {left, right: left + width, bottom: top + height, ...media ? {radius: 26} : {top, radius: 22}};
        const old = this._to, {body} = this._ink;
        if (old && ['left', 'right', 'top', 'bottom'].every(edge => old[edge] === to[edge]))
            return;
        // the card is centred, but it comes out of the pill it belongs to
        to.from = old?.from ?? monitor.width / 2;
        if (!old && media && out && this._fromPill)
            to.from = this._pill.get_transformed_position()[0] + this._pill.width / 2 - monitor.x;
        this._to = to;
        const from = {middle: to.from, bottom: this._bar.bottom};
        if (!body.on)
            (media ? pour : drip)(this._ink, from, to);
        else
            reshape(this._ink, to);
        // what only moves stays readable; what has changed fades in on its new shape
        if (!old || old.right - old.left !== width || old.bottom - (old.top ?? 0) !== to.bottom - (to.top ?? 0))
            this._seen = 0;
        body.moved = () => {
            if (!this._to)
                return;
            this._seen = Math.max(this._seen, shown(body, this._to, media ? 70 : 34));
            // moving with the ink, but never up over the notch: it would take the pointer from it
            const off = media ? (body.bottom.value - this._to.bottom) * 0.3 : body.top.value - this._to.top;
            this._chrome.set({
                opacity: Math.round(255 * this._seen),
                translation_y: Math.max(-8, Math.min(20, off)),
            });
            // an actor that isn't reactive is never told that the pointer has left it
            this._surface.reactive = this._seen > 0.6 || this._cardHovered;
        };
    }

    // -- Media Card Rendering ---------------------------------------------

    _renderMediaCard(expanded) {
        const state = this._mediaState;
        if (!state)
            return;

        this._body.destroy_all_children();
        this._cardEq = null;
        this._mediaScrubFill = null;
        this._mediaScrubTrack = null;
        this._mediaTimeStart = null;
        this._mediaTimeEnd = null;

        const row = new St.BoxLayout({
            style_class: 'graphite-media-row',
            y_align: Clutter.ActorAlign.CENTER,
        });

        const coverBox = new St.Bin({
            style_class: 'graphite-media-cover',
            y_align: Clutter.ActorAlign.CENTER,
        });
        const fallback = new St.Icon({icon_name: 'audio-x-generic-symbolic'});
        coverBox.set_child(fallback);
        showCover(coverBox, fallback, state.coverUrl, expanded ? 14 : 11);

        const coverBtn = new St.Button({
            style_class: 'graphite-media-cover-btn',
            child: coverBox,
            can_focus: true,
        });
        coverBtn.connect('clicked', () => {
            this._mpris.raise();
            this.close();
        });
        row.add_child(coverBtn);

        const meta = new St.BoxLayout({
            style_class: 'graphite-media-meta',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });

        const sourceRow = new St.BoxLayout({
            style_class: 'graphite-media-source-row',
            y_align: Clutter.ActorAlign.CENTER,
        });
        const badge = new St.Label({
            style_class: 'graphite-media-badge',
            text: state.appName,
        });
        this._cardEq = createEqualizer();
        if (state.status !== 'Playing')
            this._cardEq.box.add_style_class_name('paused');

        sourceRow.add_child(badge);
        sourceRow.add_child(new St.Widget({x_expand: true}));
        sourceRow.add_child(this._cardEq.box);

        const titleLbl = new St.Label({
            style_class: 'graphite-media-title',
            text: state.title,
        });
        titleLbl.clutter_text.ellipsize = Pango.EllipsizeMode.END;

        const artistLbl = new St.Label({
            style_class: 'graphite-media-artist',
            text: state.artist,
        });
        artistLbl.clutter_text.ellipsize = Pango.EllipsizeMode.END;

        meta.add_child(sourceRow);
        meta.add_child(titleLbl);
        meta.add_child(artistLbl);
        row.add_child(meta);
        this._body.add_child(row);

        if (expanded) {
            const timeRow = new St.BoxLayout({
                style_class: 'graphite-media-time-row',
                y_align: Clutter.ActorAlign.CENTER,
            });
            this._mediaTimeStart = new St.Label({style_class: 'graphite-media-time', text: '0:00'});
            this._mediaScrubTrack = new St.Widget({
                style_class: 'graphite-media-scrub-track',
                layout_manager: new Clutter.BinLayout(),
                x_expand: true,
                y_align: Clutter.ActorAlign.CENTER,
            });
            this._mediaScrubFill = new St.Widget({
                style_class: 'graphite-media-scrub-fill',
                x_expand: true,         // or the layout ignores the alignment and centres it
                x_align: Clutter.ActorAlign.START,
                width: 0,
            });
            this._mediaScrubTrack.add_child(this._mediaScrubFill);
            this._mediaTimeEnd = new St.Label({style_class: 'graphite-media-time', text: '--:--'});

            timeRow.add_child(this._mediaTimeStart);
            timeRow.add_child(this._mediaScrubTrack);
            timeRow.add_child(this._mediaTimeEnd);
            this._body.add_child(timeRow);

            const controls = new St.BoxLayout({
                style_class: 'graphite-media-controls',
                x_align: Clutter.ActorAlign.CENTER,
            });

            const prevBtn = new St.Button({
                style_class: 'graphite-media-btn',
                reactive: state.canGoPrevious,
                child: new St.Icon({icon_name: 'media-skip-backward-symbolic'}),
            });
            prevBtn.connect('clicked', () => this._mpris.previous());

            const playIcon = state.status === 'Playing'
                ? 'media-playback-pause-symbolic'
                : 'media-playback-start-symbolic';
            const playBtn = new St.Button({
                style_class: 'graphite-media-btn play',
                child: new St.Icon({icon_name: playIcon}),
            });
            playBtn.connect('clicked', () => this._mpris.playPause());

            const nextBtn = new St.Button({
                style_class: 'graphite-media-btn',
                reactive: state.canGoNext,
                child: new St.Icon({icon_name: 'media-skip-forward-symbolic'}),
            });
            nextBtn.connect('clicked', () => this._mpris.next());

            const closeBtn = new St.Button({
                style_class: 'graphite-media-btn',
                child: new St.Icon({icon_name: 'window-close-symbolic'}),
            });
            closeBtn.connect('clicked', () => this.close());

            controls.add_child(prevBtn);
            controls.add_child(playBtn);
            controls.add_child(nextBtn);
            controls.add_child(closeBtn);
            this._body.add_child(controls);

            this._progressTrack.visible = false;
            this._refreshMediaProgress();
        }
    }

    // -- Notification Card Rendering --------------------------------------

    _showNextNotification() {
        if (this._currentNotif || this._notifQueue.length === 0)
            return;

        const next = this._notifQueue.shift();
        this._currentNotif = next;

        next.connectObject('destroy', () => {
            if (this._currentNotif === next)
                this.close();
        }, this);

        const urgent = next.urgency === MessageTray.Urgency.CRITICAL || next.source?.policy?.forceExpanded;
        this._openMode(urgent ? 'notif-expanded' : 'notif-compact', this._notifDuration(next));
    }

    _notifDuration(notification) {
        return notification.urgency === MessageTray.Urgency.CRITICAL
            ? CRITICAL_TIMEOUT_MS
            : NOTIF_TIMEOUT_MS;
    }

    _renderNotificationCard(expanded) {
        const n = this._currentNotif;
        if (!n)
            return;

        this._body.destroy_all_children();
        this._cardEq = null;

        const mainBtn = new St.Button({
            x_expand: true,
            can_focus: true,
        });
        mainBtn.connect('clicked', () => {
            const target = this._currentNotif;
            this.close();
            target?.activate();
        });

        const row = new St.BoxLayout({
            style_class: 'graphite-notif-main',
            // filled, not aligned: an aligned row gets the height of a single line of text
            y_align: Clutter.ActorAlign.FILL,
            x_expand: true,
        });

        const iconWrap = new St.Bin({
            style_class: 'graphite-notif-icon-wrap',
            y_align: Clutter.ActorAlign.START,
        });
        const icon = new St.Icon({
            gicon: n.gicon ?? n.source?.icon ?? new Gio.ThemedIcon({name: 'dialog-information-symbolic'}),
        });
        iconWrap.set_child(icon);
        row.add_child(iconWrap);

        const textCol = new St.BoxLayout({
            style_class: 'graphite-notif-text',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });

        const header = new St.BoxLayout({
            style_class: 'graphite-notif-header',
            y_align: Clutter.ActorAlign.CENTER,
        });
        const appLbl = new St.Label({
            style_class: 'graphite-notif-app',
            text: n.source?.title || 'Notification',
        });
        header.add_child(appLbl);

        this._queueBadge = new St.Label({
            style_class: 'graphite-notif-queue-badge',
            visible: this._notifQueue.length > 0,
            text: `+${this._notifQueue.length}`,
        });
        header.add_child(this._queueBadge);
        header.add_child(new St.Widget({x_expand: true}));

        const titleLbl = new St.Label({
            style_class: 'graphite-notif-title',
            text: n.title || '',
        });
        titleLbl.clutter_text.ellipsize = expanded ? Pango.EllipsizeMode.NONE : Pango.EllipsizeMode.END;
        titleLbl.clutter_text.line_wrap = expanded;

        textCol.add_child(header);
        if (n.title)
            textCol.add_child(titleLbl);

        if (n.body) {
            const bodyLbl = new St.Label({
                style_class: 'graphite-notif-body',
                text: n.body,
            });
            bodyLbl.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            bodyLbl.clutter_text.line_wrap = expanded;
            bodyLbl.clutter_text.single_line_mode = !expanded;
            textCol.add_child(bodyLbl);
        }

        row.add_child(textCol);

        const closeBtn = new St.Button({
            style_class: 'graphite-notif-close',
            y_align: Clutter.ActorAlign.START,
            child: new St.Icon({icon_name: 'window-close-symbolic'}),
        });
        closeBtn.connect('clicked', () => {
            const target = this._currentNotif;
            this.close();
            target?.destroy(MessageTray.NotificationDestroyedReason.DISMISSED);
        });

        const topRow = new St.BoxLayout({x_expand: true});
        mainBtn.set_child(row);
        topRow.add_child(mainBtn);
        topRow.add_child(closeBtn);
        this._body.add_child(topRow);

        if (expanded && n.actions?.length > 0) {
            const actionsRow = new St.BoxLayout({
                style_class: 'graphite-notif-actions',
                x_expand: true,
            });
            for (const action of n.actions.slice(0, 3)) {
                const btn = new St.Button({
                    style_class: 'graphite-notif-action-btn',
                    label: action.label,
                    x_expand: true,
                });
                btn.connect('clicked', () => {
                    this.close();
                    action.activate();
                });
                actionsRow.add_child(btn);
            }
            this._body.add_child(actionsRow);
        }
    }

    _updateQueueBadge() {
        if (!this._queueBadge)
            return;
        this._queueBadge.visible = this._notifQueue.length > 0;
        this._queueBadge.text = `+${this._notifQueue.length}`;
    }

    _clearNotificationSignals() {
        this._currentNotif?.disconnectObject(this);
        this._queueBadge = null;
    }

    // -- Animations & Timers ----------------------------------------------

    _animateCountdown(durationMs) {
        this._progressTrack.visible = true;
        this._progressFill.remove_all_transitions();

        const trackWidth = Math.max(120, (this._surface.width || 344) - 48);
        this._progressFill.width = trackWidth;
        this._progressFill.ease({
            width: 0,
            duration: durationMs,
            mode: Clutter.AnimationMode.LINEAR,
        });
    }

    _syncEqualizerTimer() {
        const playing = this._mediaState?.status === 'Playing';
        const visibleSurface = (this._bar.centre.out && this._pill?.visible) ||
                               (this._mode === 'media-peek' || this._mode === 'media-expanded');

        if (!playing || !visibleSurface) {
            if (this._eqTimerId) {
                GLib.source_remove(this._eqTimerId);
                this._eqTimerId = 0;
            }
            for (const eq of [this._pillEq, this._cardEq]) {
                if (!eq)
                    continue;
                for (const bar of eq.bars) {
                    bar.remove_all_transitions();
                    bar.height = 4;
                }
            }
            return;
        }

        if (this._eqTimerId)
            return;

        this._eqTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, EQ_TICK_MS, () => {
            this._eqStep = (this._eqStep + 1) % EQ_HEIGHTS.length;
            for (const eq of [this._pillEq, this._cardEq]) {
                if (!eq)
                    continue;
                eq.bars.forEach((bar, idx) => {
                    const h = EQ_HEIGHTS[(this._eqStep + idx * 2) % EQ_HEIGHTS.length];
                    // set, not eased: easing would redraw the bar at 60 fps for as long as music plays
                    bar.height = h;
                });
            }
            return GLib.SOURCE_CONTINUE;
        });
    }

    _startProgressTimer() {
        this._stopProgressTimer();
        this._progressTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 1000, () => {
            if (this._mode !== 'media-expanded') {
                this._progressTimerId = 0;
                return GLib.SOURCE_REMOVE;
            }
            this._refreshMediaProgress();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _stopProgressTimer() {
        if (this._progressTimerId) {
            GLib.source_remove(this._progressTimerId);
            this._progressTimerId = 0;
        }
    }

    async _refreshMediaProgress() {
        const prog = await this._mpris.queryProgress();
        if (this._mode !== 'media-expanded' || !this._mediaScrubFill || !this._mediaScrubTrack)
            return;
        if (!prog) {
            this._mediaTimeStart.text = '--:--';
            this._mediaTimeEnd.text = '--:--';
            this._mediaScrubFill.width = 0;
            return;
        }
        this._mediaTimeStart.text = formatTime(prog.positionSec);
        this._mediaTimeEnd.text = formatTime(prog.lengthSec);
        const trackW = Math.max(80, this._mediaScrubTrack.width || 240);
        this._mediaScrubFill.width = Math.round(trackW * prog.fraction);
    }

    _scheduleHoverBridge() {
        this._cancelHoverBridge();
        this._hoverBridgeId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, HOVER_BRIDGE_MS, () => {
            this._hoverBridgeId = 0;
            if (!this._pillHovered && !this._cardHovered && !this._pinned && this._mode === 'media-expanded')
                this.close();
            return GLib.SOURCE_REMOVE;
        });
    }

    _cancelHoverBridge() {
        if (this._hoverBridgeId) {
            GLib.source_remove(this._hoverBridgeId);
            this._hoverBridgeId = 0;
        }
    }

    _scheduleAutoHide(ms) {
        this._cancelAutoHide();
        this._autoHideId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            this._autoHideId = 0;
            if (!this._cardHovered)
                this.close();
            return GLib.SOURCE_REMOVE;
        });
    }

    _cancelAutoHide() {
        if (this._autoHideId) {
            GLib.source_remove(this._autoHideId);
            this._autoHideId = 0;
        }
    }

    _clearTimers() {
        if (this._dwellId)
            GLib.source_remove(this._dwellId);
        this._dwellId = 0;
        this._cancelHoverBridge();
        this._cancelAutoHide();
        this._stopProgressTimer();
        if (this._eqTimerId) {
            GLib.source_remove(this._eqTimerId);
            this._eqTimerId = 0;
        }
    }
}
