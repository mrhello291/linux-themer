// The calendar's list of notifications, laid out like the card that drops out of the notch: the
// app's icon stands beside everything the message says. The messages stay GNOME's own, with
// their buttons, groups and keys; only their parts are put together differently.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {MessageView, NotificationMessageGroup} from 'resource:///org/gnome/shell/ui/messageList.js';

export class List {
    constructor(injections) {
        this._dressed = new Map();      // message -> how to put it back
        const list = this;

        injections.overrideMethod(NotificationMessageGroup.prototype, '_addNotification',
            original => function (notification) {
                original.call(this, notification);
                list._dress(this._notificationToMessage.get(notification), notification);
            });
        injections.overrideMethod(MessageView.prototype, '_addPlayer',
            original => function (player) {
                original.call(this, player);
                list._dress(this._playerToMessage.get(player));
            });

        // what came before the extension did (it's switched off while the screen is locked)
        const view = Main.panel.statusArea.dateMenu?._messageList?._messageView;
        for (const group of view?._notificationSourceToGroup?.values() ?? []) {
            for (const [notification, message] of group._notificationToMessage)
                this._dress(message, notification);
        }
        for (const message of view?._playerToMessage?.values() ?? [])
            this._dress(message);
    }

    // From   header (small icon, app, time, buttons) / icon, text / actions
    // to     icon | header (app, time, buttons) / text       / actions
    _dress(message, notification = null) {
        if (!message || this._dressed.has(message))
            return;
        const {_icon: icon, _header: header, child: all} = message;
        const box = icon.get_parent(), small = header.get_first_child();
        const row = new St.BoxLayout({style_class: 'nova-message-row', x_expand: true});
        const text = new St.BoxLayout({
            style_class: 'nova-message-text',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });

        box.remove_child(icon);
        all.remove_child(header);
        all.remove_child(box);
        text.add_child(header);
        text.add_child(box);
        row.add_child(icon);
        row.add_child(text);
        all.insert_child_at_index(row, 0);
        small.hide();
        message.add_style_class_name('nova-message');

        // GNOME leaves the place empty unless the message has a picture of its own
        const source = notification?.source;
        const nothing = new Gio.ThemedIcon({name: 'dialog-information-symbolic'});
        const fill = () => {
            if (source && !notification.gicon)
                icon.set({gicon: source.icon ?? nothing, visible: true});
        };
        fill();
        message.connectObject('notify::icon', fill, 'destroy', () => this._dressed.delete(message), this);
        source?.connectObject('notify::icon', fill, message);

        this._dressed.set(message, () => {
            message.disconnectObject(this);
            source?.disconnectObject(message);
            message.remove_style_class_name('nova-message');
            small.show();
            row.remove_child(icon);
            text.remove_child(header);
            text.remove_child(box);
            row.destroy();
            box.insert_child_at_index(icon, 0);
            all.insert_child_at_index(header, 0);
            all.insert_child_at_index(box, 1);
            if (source)
                message.icon = notification.gicon;
        });
    }

    destroy() {
        for (const undress of [...this._dressed.values()])
            undress();
        this._dressed.clear();
    }
}
