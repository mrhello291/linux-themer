// Graphite Notch (linux-themer profile "graphite")
//
// Combines panel intellihide (the top bar glides away cleanly when a window
// overlaps or maximizes) with a top-center Dynamic Notch that blooms for
// incoming notifications and MPRIS music controls, says short things (volume,
// brightness, charger, Bluetooth) and counts down running timers.
//
// Other extensions can use it through this object: setActivity(id, {icon, endsAt,
// activate}) and flash({icon, title, subtitle, level, swatch}).

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as MessageTray from 'resource:///org/gnome/shell/ui/messageTray.js';
import * as OsdWindow from 'resource:///org/gnome/shell/ui/osdWindow.js';
import {Extension, InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';

import {Activities} from './activities.js';
import {NotchEvents} from './events.js';
import {NotchFlash} from './flash.js';
import {PanelIntellihide} from './intellihide.js';
import {MprisController} from './mpris.js';
import {NotchUI} from './notch.js';

export default class GraphiteNotchExtension extends Extension {
    enable() {
        this._injections = new InjectionManager();

        let intellihide = null;
        let notch = null;

        const mpris = new MprisController({
            onStateChanged: state => notch?.setMediaState(state),
            onTrackPeek: state => notch?.peekTrack(state),
        });

        notch = new NotchUI({
            mpris,
            isPanelVisible: () => intellihide?.visible ?? true,
            onHoldChanged: () => intellihide?.syncHoldState(),
        });

        intellihide = new PanelIntellihide(this._injections, {
            isExternalHold: () => notch.holdsPanelOpen,
            onVisibilityChanged: visible => {
                notch.syncPanelVisibility(visible);
                activities.sync();
            },
            onMenuOpened: () => {
                if (notch.showsMedia)
                    notch.close(true);
            },
        });

        const flash = new NotchFlash(() => notch.edge);
        const activities = new Activities(() => intellihide.visible);

        // Route notification banners into the Graphite Notch while keeping sounds
        // and Calendar/MessageList history intact. The notch is hidden over a full-screen
        // app, so what GNOME would still show there stays GNOME's.
        this._injections.overrideMethod(MessageTray.MessageTray.prototype, '_showNotification',
            original => function () {
                if (Main.layoutManager.primaryMonitor?.inFullscreen) {
                    original.call(this);
                    return;
                }
                while (this._notificationQueue.length > 0) {
                    const notification = this._notificationQueue.shift();
                    this.emit('queue-changed');
                    if (notification && !notification.acknowledged) {
                        notification.acknowledged = true;
                        notification.playSound();
                        notch.pushNotification(notification);
                    }
                }
            });

        // Volume, brightness and the rest of GNOME's on-screen display, on the main screen
        this._injections.overrideMethod(OsdWindow.OsdWindowManager.prototype, '_showOsdWindow',
            original => function (monitorIndex, icon, label, level, maxLevel) {
                const {primaryIndex, primaryMonitor} = Main.layoutManager;
                if (monitorIndex !== primaryIndex || primaryMonitor?.inFullscreen) {
                    original.call(this, monitorIndex, icon, label, level, maxLevel);
                    return;
                }
                flash.show({icon, title: label, level, maxLevel});
            });

        notch.enable();
        mpris.enable();
        intellihide.enable();

        this._intellihide = intellihide;
        this._mpris = mpris;
        this._notch = notch;
        this._flash = flash;
        this._activities = activities;
        this._events = new NotchEvents(info => this.flash(info));
    }

    // Says something in the notch; false when it can't be seen there
    flash(info) {
        if (!this._flash || Main.layoutManager.primaryMonitor?.inFullscreen)
            return false;
        this._flash.show(info);
        return true;
    }

    setActivity(id, info) {
        this._activities?.set(id, info);
    }

    disable() {
        if (!this._injections)
            return;

        this._injections.clear();
        this._injections = null;

        this._events?.destroy();
        this._activities?.destroy();
        this._flash?.destroy();
        this._events = null;
        this._activities = null;
        this._flash = null;

        this._intellihide?.disable();
        this._mpris?.disable();
        this._notch?.disable();

        this._intellihide = null;
        this._mpris = null;
        this._notch = null;
    }
}
