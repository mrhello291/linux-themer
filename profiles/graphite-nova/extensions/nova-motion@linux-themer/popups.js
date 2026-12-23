// Menus, Alt+Tab and the shell's dialogs.
//
// GNOME fades all of them, and things wait for that fade to end: a menu takes no clicks until
// then, a dialog counts as open, Alt+Tab's box is thrown away. So the fades stay GNOME's, with
// GNOME's timing, and only the movement is ours. It may still be settling when the fade is
// done: nothing waits for it.

import Clutter from 'gi://Clutter';
import St from 'gi://St';

import * as BoxPointer from 'resource:///org/gnome/shell/ui/boxpointer.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as ModalDialog from 'resource:///org/gnome/shell/ui/modalDialog.js';
import * as SwitcherPopup from 'resource:///org/gnome/shell/ui/switcherPopup.js';

import {rise, settle, sink} from './lift.js';

const MENU = {open: {scale: 0.84, away: 10, ms: 250}, close: {scale: 0.94, away: 6, ms: 150}};
const SWITCHER = {open: {scale: 0.95, lower: 14, ms: 190}, close: {scale: 0.97, lower: 8, ms: 100}};
const DIALOG = {open: {scale: 0.94, lower: 18, ms: 250}, close: {scale: 0.96, lower: 10, ms: 100}};

// Where a menu's own icon, or the pointer, is seen from the menu: the point it grows out of,
// and the way there
function source(pointer) {
    const box = pointer.get_allocation_box();       // this lays it out now if it hasn't been yet
    const along = size => size > 0 ? Math.clamp(pointer._arrowOrigin / size, 0, 1) : 0.5;
    switch (pointer._arrowSide) {
    case St.Side.BOTTOM:
        return {at: [along(box.get_width()), 1], x: 0, y: 1};
    case St.Side.LEFT:
        return {at: [0, along(box.get_height())], x: -1, y: 0};
    case St.Side.RIGHT:
        return {at: [1, along(box.get_height())], x: 1, y: 0};
    default:
        return {at: [along(box.get_width()), 0], x: 0, y: -1};
    }
}

// GNOME is moving this menu and fading it. The notch's menus pour out of it instead, and some
// open without any motion. The fade is what GNOME's own callback hangs on.
const moving = pointer => pointer.get_transition('scale-x') && pointer.get_transition('opacity');

export class Popups {
    constructor(injections) {
        const {BoxPointer: Pointer} = BoxPointer, {SwitcherPopup: Switcher} = SwitcherPopup, {ModalDialog: Dialog} = ModalDialog;

        injections.overrideMethod(Pointer.prototype, 'open', original => function (animate, done) {
            original.call(this, animate, done);
            if (!moving(this))
                return;
            const {at, x, y} = source(this), {scale, away, ms} = MENU.open;
            this.set_pivot_point(...at);
            this.set({scale_x: scale, scale_y: scale, translation_x: x * away, translation_y: y * away});
            this.ease({
                scale_x: 1, scale_y: 1, translation_x: 0, translation_y: 0,
                // gentler than a window's: most of that would be over before a menu can be seen
                duration: ms, mode: Clutter.AnimationMode.EASE_OUT_QUART,
            });
        });
        injections.overrideMethod(Pointer.prototype, 'close', original => function (animate, done) {
            original.call(this, animate, done);
            if (!moving(this))
                return;
            const {at, x, y} = source(this), {scale, away, ms} = MENU.close;
            this.set_pivot_point(...at);
            this.ease({
                scale_x: scale, scale_y: scale, translation_x: x * away, translation_y: y * away,
                duration: ms, mode: Clutter.AnimationMode.EASE_IN_CUBIC,
            });
        });

        // The box waits a moment before it's shown, so a quick Alt+Tab never sees it: it's this
        // that ends the wait. GNOME shows it at once from there.
        injections.overrideMethod(Switcher.prototype, '_showImmediately', original => function () {
            const hidden = this.opacity === 0;
            original.call(this);
            if (hidden && this.opacity === 255)
                rise(this._switcherList, SWITCHER.open);
        });
        injections.overrideMethod(Switcher.prototype, 'fadeAndDestroy', original => function () {
            if (this.opacity > 0)
                sink(this._switcherList, SWITCHER.close);
            original.call(this);                    // a box that was never seen is gone after this
        });

        // The card moves; what dims the screen behind it only fades
        injections.overrideMethod(Dialog.prototype, '_fadeOpen', original => function () {
            original.call(this);
            settle(this.dialogLayout);
            if (this.get_transition('opacity'))
                rise(this.dialogLayout, DIALOG.open);
        });
        injections.overrideMethod(Dialog.prototype, 'close', original => function (...args) {
            const was = this.state;
            original.call(this, ...args);
            if (this.state !== was && this.state === ModalDialog.State.CLOSING)
                sink(this.dialogLayout, DIALOG.close);
        });
        // some dialogs are kept and opened again
        injections.overrideMethod(Dialog.prototype, '_closeComplete', original => function () {
            settle(this.dialogLayout);
            original.call(this);
        });
    }

    // Everything here ends by itself, and in its place, but for a dialog on its way out
    destroy() {
        for (const {dialogLayout} of Main.layoutManager.modalDialogGroup.get_children()) {
            if (dialogLayout)
                settle(dialogLayout);
        }
    }
}
