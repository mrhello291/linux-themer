// Graphite Notch (linux-themer profile "graphite")
//
// Combines panel intellihide (the top bar glides away cleanly when a window
// overlaps or maximizes) with a top-center Dynamic Notch that blooms for
// incoming notifications and MPRIS music controls.

import * as MessageTray from 'resource:///org/gnome/shell/ui/messageTray.js';
import {Extension, InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';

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
            onVisibilityChanged: visible => notch.syncPanelVisibility(visible),
            onMenuOpened: () => {
                if (notch._mode === 'media-expanded' || notch._mode === 'media-peek')
                    notch.close(true);
            },
        });

        // Route notification banners into the Graphite Notch while keeping sounds
        // and Calendar/MessageList history intact.
        this._injections.overrideMethod(MessageTray.MessageTray.prototype, '_showNotification',
            () => function () {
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

        notch.enable();
        mpris.enable();
        intellihide.enable();

        this._intellihide = intellihide;
        this._mpris = mpris;
        this._notch = notch;
    }

    disable() {
        if (!this._injections)
            return;

        this._injections.clear();
        this._injections = null;

        this._intellihide?.disable();
        this._mpris?.disable();
        this._notch?.disable();

        this._intellihide = null;
        this._mpris = null;
        this._notch = null;
    }
}
