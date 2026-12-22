// Dynamic Notch UI for Graphite (GNOME Shell 50)
//
// Two synchronized parts:
//   1. A compact Media Pill inside #panelCenter when an MPRIS player is active
//      (hover or click blooms the Expanded Media Card with a smooth hover bridge).
//   2. A top-center Dynamic Island card on Main.layoutManager.uiGroup that drops
//      with a spring ease for notifications, track-change peeks, or expanded media.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Graphene from 'gi://Graphene';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as MessageTray from 'resource:///org/gnome/shell/ui/messageTray.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';

const OPEN_DURATION_MS = 280;
const CLOSE_DURATION_MS = 180;
const HOVER_BRIDGE_MS = 260;
const TRACK_PEEK_MS = 3500;
const NOTIF_TIMEOUT_MS = 5200;
const CRITICAL_TIMEOUT_MS = 9000;
const EQ_TICK_MS = 190;

const EQ_HEIGHTS = [4, 7, 11, 14, 9, 13, 6];

function formatTime(totalSec) {
    const mins = Math.floor(totalSec / 60);
    const secs = totalSec % 60;
    return `${mins}:${secs < 10 ? '0' : ''}${secs}`;
}

function applyCoverArt(container, fallbackIcon, coverUrl, radiusPx) {
    if (coverUrl && coverUrl.startsWith('file://')) {
        const safeUrl = coverUrl.replace(/"/g, '%22');
        container.set_style(
            `background-image: url("${safeUrl}"); background-size: cover; background-position: center; border-radius: ${radiusPx}px;`);
        fallbackIcon.visible = false;
        return;
    }

    container.set_style(null);
    fallbackIcon.visible = true;
    if (coverUrl) {
        try {
            const file = Gio.File.new_for_uri(coverUrl);
            fallbackIcon.gicon = new Gio.FileIcon({file});
            return;
        } catch {
            // Fall through to symbolic music icon
        }
    }
    fallbackIcon.gicon = new Gio.ThemedIcon({name: 'audio-x-generic-symbolic'});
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
    constructor({mpris, isPanelVisible, onHoldChanged} = {}) {
        this._mpris = mpris;
        this._isPanelVisible = isPanelVisible ?? (() => true);
        this._onHoldChanged = onHoldChanged ?? (() => {});

        this._mediaState = null;
        this._notifQueue = [];
        this._currentNotif = null;
        this._mode = 'closed'; // 'closed' | 'media-peek' | 'media-expanded' | 'notif-compact' | 'notif-expanded'
        this._pinned = false;
        this._cardHovered = false;
        this._pillHovered = false;
        this._unredirectDisabled = false;

        this._hoverBridgeId = 0;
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
                this.close(true);
        }, this);
    }

    disable() {
        this._clearTimers();
        this._clearNotificationSignals();
        this._notifQueue = [];
        this._currentNotif = null;

        Main.layoutManager.disconnectObject(this);
        Main.overview.disconnectObject(this);

        this._setUnredirectDisabled(false);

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

    get holdsPanelOpen() {
        return this._pinned || this._cardHovered || this._pillHovered;
    }

    syncPanelVisibility(panelVisible) {
        this._syncGeometry(panelVisible);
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
        if (this._isPanelVisible() || Main.overview.visible)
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

        if (!this._currentNotif)
            this._showNextNotification();
        else
            this._updateQueueBadge();
    }

    close(immediate = false) {
        this._cancelAutoHide();
        this._cancelHoverBridge();
        this._stopProgressTimer();
        this._clearNotificationSignals();
        this._currentNotif = null;
        this._pinned = false;
        this._cardHovered = false;
        this._pillHovered = false;
        this._pill?.remove_style_class_name('active');
        this._onHoldChanged();

        if (this._mode === 'closed')
            return;
        this._mode = 'closed';
        this._syncEqualizerTimer();

        this._chrome.remove_all_transitions();
        if (immediate) {
            this._chrome.hide();
            this._chrome.opacity = 0;
            this._setUnredirectDisabled(false);
            this._showNextNotification();
            return;
        }

        this._chrome.ease({
            opacity: 0,
            scale_x: 0.90,
            scale_y: 0.78,
            translation_y: -10,
            duration: CLOSE_DURATION_MS,
            mode: Clutter.AnimationMode.EASE_IN_QUAD,
            onComplete: () => {
                if (this._mode === 'closed') {
                    this._chrome.hide();
                    this._setUnredirectDisabled(false);
                    this._showNextNotification();
                }
            },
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
            this._onHoldChanged();
            if (this._mediaState && !this._currentNotif && this._mode !== 'media-expanded')
                this._openMode('media-expanded');
        });

        this._pill.connect('leave-event', () => {
            this._pillHovered = false;
            this._onHoldChanged();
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
                this._openMode('media-expanded');
            }
            this._onHoldChanged();
            return Clutter.EVENT_STOP;
        });

        Main.panel.addToStatusArea('graphite-notch', this._pill, 1, 'center');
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
        applyCoverArt(this._pillCover, this._pillFallback, this._mediaState.coverUrl, 99);

        if (this._mediaState.status === 'Playing')
            this._pillEq.box.remove_style_class_name('paused');
        else
            this._pillEq.box.add_style_class_name('paused');
    }

    // -- Dynamic Notch Card Chrome ----------------------------------------

    _buildCardChrome() {
        this._chrome = new St.Widget({
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
            visible: false,
            opacity: 0,
        });
        this._chrome.set_pivot_point(0.5, 0.0);

        this._surface = new St.BoxLayout({
            style_class: 'graphite-notch-surface notch-floating',
            vertical: true,
            reactive: true,
            track_hover: true,
        });

        this._body = new St.BoxLayout({
            style_class: 'graphite-notch-body',
            vertical: true,
        });

        this._progressTrack = new St.Widget({
            style_class: 'graphite-notch-progress-track',
            layout_manager: new Clutter.BinLayout(),
            visible: false,
        });
        this._progressFill = new St.Widget({
            style_class: 'graphite-notch-progress-fill',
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
            this._onHoldChanged();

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
            this._onHoldChanged();

            if (this._currentNotif) {
                this._scheduleAutoHide(2400);
                this._animateCountdown(2400);
            } else if (this._mode === 'media-expanded' && !this._pinned) {
                this._scheduleHoverBridge();
            } else if (this._mode === 'media-peek') {
                this._scheduleAutoHide(1800);
            }
        });

        Main.layoutManager.addChrome(this._chrome, {
            affectsStruts: false,
            trackFullscreen: true,
        });
    }

    _openMode(mode, autoHideMs = 0) {
        const wasClosed = this._mode === 'closed';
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

        this._syncGeometry();
        this._setUnredirectDisabled(true);
        this._syncEqualizerTimer();

        if (wasClosed) {
            this._chrome.remove_all_transitions();
            this._chrome.opacity = 0;
            this._chrome.scale_x = 0.86;
            this._chrome.scale_y = 0.72;
            this._chrome.translation_y = -14;
            this._chrome.show();
            this._chrome.ease({
                opacity: 255,
                scale_x: 1,
                scale_y: 1,
                translation_y: 0,
                duration: OPEN_DURATION_MS,
                mode: Clutter.AnimationMode.EASE_OUT_BACK,
            });
        }

        if (autoHideMs > 0) {
            this._scheduleAutoHide(autoHideMs);
            this._animateCountdown(autoHideMs);
        } else {
            this._cancelAutoHide();
        }
    }

    _syncGeometry(panelVisible = this._isPanelVisible()) {
        if (!this._chrome || !this._surface)
            return;
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        const isCompact = this._mode === 'media-peek' || this._mode === 'notif-compact';
        const width = isCompact ? 344 : 404;

        this._surface.width = width;
        if (isCompact)
            this._surface.add_style_class_name('compact');
        else
            this._surface.remove_style_class_name('compact');

        if (panelVisible) {
            this._surface.remove_style_class_name('notch-attached');
            this._surface.add_style_class_name('notch-floating');
        } else {
            this._surface.remove_style_class_name('notch-floating');
            this._surface.add_style_class_name('notch-attached');
        }

        const panelHeight = Math.max(28, Main.panel.height || 32);
        const targetX = monitor.x + Math.round((monitor.width - width) / 2);
        const targetY = panelVisible ? monitor.y + panelHeight + 6 : monitor.y;
        this._chrome.set_position(targetX, targetY);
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
        applyCoverArt(coverBox, fallback, state.coverUrl, expanded ? 14 : 11);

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
            vertical: true,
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
            y_align: Clutter.ActorAlign.START,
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
            vertical: true,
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
            bodyLbl.clutter_text.ellipsize = expanded ? Pango.EllipsizeMode.END : Pango.EllipsizeMode.END;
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

        const trackWidth = Math.max(120, (this._surface.width || 344) - 28);
        this._progressFill.width = trackWidth;
        this._progressFill.ease({
            width: 0,
            duration: durationMs,
            mode: Clutter.AnimationMode.LINEAR,
        });
    }

    _syncEqualizerTimer() {
        const playing = this._mediaState?.status === 'Playing';
        const visibleSurface = (this._isPanelVisible() && this._pill?.visible) ||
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
                    bar.ease({
                        height: h,
                        duration: EQ_TICK_MS - 30,
                        mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                    });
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

    _setUnredirectDisabled(disabled) {
        if (disabled === this._unredirectDisabled)
            return;
        if (disabled)
            global.compositor?.disable_unredirect?.();
        else
            global.compositor?.enable_unredirect?.();
        this._unredirectDisabled = disabled;
    }

    _clearTimers() {
        this._cancelHoverBridge();
        this._cancelAutoHide();
        this._stopProgressTimer();
        if (this._eqTimerId) {
            GLib.source_remove(this._eqTimerId);
            this._eqTimerId = 0;
        }
    }
}
