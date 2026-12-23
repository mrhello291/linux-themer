// The notch (linux-themer profile "graphite-nova")
//
// The top bar as three drops of frosted glass that come when the pointer is near: the notch in
// the middle, the workspaces on the left, the tray and system icons on the right. Menus,
// notifications and the media card pour out of them. liquid.js is the ink, bar.js the three
// parts, menus.js GNOME's menus, notch.js the card, flash.js the short messages, activities.js
// a running timer.
//
// Other extensions can use it through this object: setActivity(id, {icon, endsAt,
// activate}) and flash({icon, title, subtitle, level, swatch}).

import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as MessageTray from 'resource:///org/gnome/shell/ui/messageTray.js';
import * as OsdWindow from 'resource:///org/gnome/shell/ui/osdWindow.js';
import {Extension, InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';

import {Activities} from './activities.js';
import {Bar} from './bar.js';
import {NotchEvents} from './events.js';
import {NotchFlash} from './flash.js';
import {Liquid} from './liquid.js';
import {List} from './list.js';
import {Menus} from './menus.js';
import {MprisController} from './mpris.js';
import {NotchUI} from './notch.js';

export default class GraphiteNotchExtension extends Extension {
    enable() {
        this._injections = new InjectionManager();

        const liquid = new Liquid();
        let notch = null, activities = null;

        const bar = new Bar(this._injections, liquid, {
            onCentre: () => {
                notch?.syncCentre();
                activities?.sync();
            },
        });
        const mpris = new MprisController({
            onStateChanged: state => notch?.setMediaState(state),
            onTrackPeek: state => notch?.peekTrack(state),
        });
        notch = new NotchUI({mpris, bar, liquid});
        const menus = new Menus(this._injections, liquid, bar, {
            // the card and a menu of the notch would hang in the same place
            onOpen: part => {
                if (part === bar.centre)
                    notch.clear();
                else if (notch.showsMedia)
                    notch.close();
            },
        });
        const list = new List(this._injections);
        const flash = new NotchFlash(bar);
        activities = new Activities(() => bar.centre.out);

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
                        // with the calendar open it's already in the list there
                        if (!Main.panel.statusArea.dateMenu?.menu.isOpen)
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
        bar.enable();
        Main.wm.addKeybinding('summon-bar', this.getSettings(), Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
            Shell.ActionMode.NORMAL, () => bar.summon());

        this._liquid = liquid;
        this._bar = bar;
        this._menus = menus;
        this._list = list;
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

        Main.wm.removeKeybinding('summon-bar');
        this._menus.destroy();
        this._list.destroy();
        this._injections.clear();
        this._injections = null;

        this._events.destroy();
        this._activities.destroy();
        this._flash.destroy();
        this._mpris.disable();
        this._notch.disable();
        this._bar.disable();
        this._liquid.destroy();
        for (const part of ['_menus', '_list', '_events', '_activities', '_flash', '_mpris', '_notch', '_bar', '_liquid'])
            this[part] = null;
    }
}
