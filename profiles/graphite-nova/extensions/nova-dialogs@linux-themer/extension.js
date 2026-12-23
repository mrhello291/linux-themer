// Nova dialogs (linux-themer profile "graphite-nova")
//
// The shell's own dialogs (log out, a password, Run a command, ...) on a card of Nova's glass.
// GNOME darkens the screen behind a dialog towards its edges, down to a sixth of its light.
// Here it's dimmed evenly, and less.

import Clutter from 'gi://Clutter';

import * as ModalDialog from 'resource:///org/gnome/shell/ui/modalDialog.js';
import {Extension, InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';

import {Sheet} from './glass.js';

const DIM = 0.42;
const ROUND = 24;               // as in stylesheet.css

export default class NovaDialogs extends Extension {
    enable() {
        this._sheets = new Map();
        this._injections = new InjectionManager();
        const owner = this;
        this._injections.overrideMethod(ModalDialog.ModalDialog.prototype, '_fadeOpen',
            original => function () {
                try {
                    owner._dress(this);
                } catch (e) {
                    logError(e, 'Nova dialogs');        // a dialog has to open whatever happens
                }
                original.call(this);
                this._lightbox?.ease_property('@effects.radial.brightness', 1 - DIM, {duration: 0});
                this._lightbox?.ease_property('@effects.radial.sharpness', 0, {duration: 0});
            });
    }

    _dress(dialog) {
        const layout = dialog.dialogLayout, box = layout?._dialog;
        if (!box || this._sheets.has(dialog))
            return;
        const sheet = new Sheet({
            round: ROUND, x_expand: false, y_expand: false,
            x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER,
        });
        sheet.add_constraint(new Clutter.BindConstraint({source: box, coordinate: Clutter.BindCoordinate.SIZE}));
        layout.insert_child_at_index(sheet, 0);
        layout.add_style_class_name('nova-dialog');
        this._sheets.set(dialog, sheet);
        sheet.connect('destroy', () => this._sheets?.delete(dialog));
    }

    disable() {
        this._injections.clear();
        this._injections = null;
        const sheets = this._sheets;
        this._sheets = null;
        for (const [dialog, sheet] of sheets) {
            dialog.dialogLayout.remove_style_class_name('nova-dialog');
            sheet.destroy();
        }
    }
}
