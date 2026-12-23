// The menus of the top bar (quick settings, the calendar, the tray icons' own) poured out of
// the part they belong to. They stay GNOME's menus: only what's drawn behind them, and how
// they come and go, is changed. Moving from one menu to the next, the ink flows across.

import Clutter from 'gi://Clutter';
import St from 'gi://St';

import * as BoxPointer from 'resource:///org/gnome/shell/ui/boxpointer.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {BEYOND, HEIGHT} from './bar.js';
import {draw, pour, reshape, shown} from './liquid.js';

const FADE_MS = 90;
const GROWTH = 420;         // how much taller a menu can get while it's open
const CLOSE = 16;           // GNOME's menus keep a little off the side of the screen

export class Menus {
    constructor(injections, liquid, bar, {onOpen} = {}) {
        this._liquid = liquid;
        this._bar = bar;
        this._ink = liquid.pair();
        this._owner = null;         // the menu the ink is behind
        this._held = null;          // the part it hangs from
        this._leaving = null;       // ends the closing of a menu that's still to be seen
        this._dressed = new Map();
        const menus = this;

        injections.overrideMethod(BoxPointer.BoxPointer.prototype, 'open', original => function (animate, done) {
            const part = this._sourceActor && bar.partOf(this._sourceActor);
            if (!part) {
                original.call(this, animate, done);
                return;
            }
            menus._dress(this);
            menus._dressCards(this);
            menus._hang(part);
            // a part that was hidden has to be laid out before the menu can find its button
            part.box.get_allocation_box();
            menus._liquid.room = GROWTH;
            original.call(this, BoxPointer.PopupAnimation.NONE, done);
            menus._open(this, part);
            onOpen?.(part);
        });
        injections.overrideMethod(BoxPointer.BoxPointer.prototype, 'close', original => function (animate, done) {
            if (!menus._dressed.has(this) || !this.visible)
                original.call(this, animate, done);
            else
                menus._close(this, done);
        });
        // GNOME puts a menu below the button it belongs to, wherever that is at the moment: here
        // the button may still be on its way down
        injections.overrideMethod(BoxPointer.BoxPointer.prototype, '_reposition', original => function (box) {
            const part = menus._dressed.has(this) && this._sourceActor ? bar.partOf(this._sourceActor) : null;
            const now = part?.box.translation_y;
            if (part)
                part.box.translation_y = bar.rest;
            original.call(this, box);
            if (part)
                part.box.translation_y = now;
        });
    }

    get open() {
        return !!this._owner;
    }

    // Keeps a part out for as long as ink hangs from it
    _hang(part) {
        if (this._held && this._held !== part)
            this._bar.hold(this._held, 'menu', false);
        this._held = part;
        if (part)
            this._bar.hold(part, 'menu', true);
    }

    // No background and no blur of its own
    _dress(pointer) {
        if (this._dressed.has(pointer))
            return;
        const box = pointer.bin.child;
        pointer.add_style_class_name('nova-ink-menu');
        box.add_style_class_name('nova-ink-menu-content');
        // Blur My Shell blurs an actor with this class instead of the menu it's in: this one
        // is never shown, so nothing is blurred
        this._dressed.set(pointer, [this._decoy(box)]);
        this._lookAgain(pointer);
        box.connectObject('notify::allocation', () => this._resized(pointer), this);
        pointer.connectObject('destroy', () => {
            this._dressed.delete(pointer);
            if (this._owner?.pointer === pointer) {
                const {from} = this._owner;
                this._owner = this._leaving = this._ink.body.moved = null;
                draw(this._ink, from, () => this._hang(null));
            }
        }, this);
    }

    _decoy(box) {
        const decoy = new St.Widget({style_class: 'bms-popup-blur-target', visible: false});
        box.add_child(decoy);
        return decoy;
    }

    // The cards that open inside quick settings (Wi-Fi networks, power modes, ...)
    _dressCards(pointer) {
        const cards = pointer._sourceActor?.menu?._overlay?.get_children() ?? [];
        for (const card of cards) {
            const box = card._delegate?.box;
            if (!box || box.has_style_class_name('nova-ink-card'))
                continue;
            box.add_style_class_name('nova-ink-card');
            const decoy = this._decoy(box);
            decoy._novaCard = box;
            this._dressed.get(pointer).push(decoy);
        }
    }

    // Blur My Shell looks through a menu when it's added, and once more when it's first shown.
    // A menu that was open before has its blur by now (after unlocking the screen, for one: the
    // notch is off while it's locked). It listens for menus being added, so this one is
    // announced again. That's all: really taking it out would lose its place on the screen.
    _lookAgain(pointer) {
        if (!pointer.bin.child.has_style_class_name('bms-popup-blurred'))
            return;
        let menu = pointer;
        while (menu && menu.get_parent() !== Main.uiGroup)
            menu = menu.get_parent();
        if (menu)
            Main.uiGroup.emit('child-added', menu);
    }

    _undress(pointer) {
        pointer.remove_style_class_name('nova-ink-menu');
        pointer.bin.child?.remove_style_class_name('nova-ink-menu-content');
        pointer.bin.child?.disconnectObject(this);
        pointer.disconnectObject(this);
        pointer.set({translation_y: 0});
        for (const decoy of this._dressed.get(pointer)) {
            decoy._novaCard?.remove_style_class_name('nova-ink-card');
            decoy.destroy();
        }
    }

    _rect(pointer) {
        const {monitor} = this._bar, box = pointer.bin.child;
        // where the menu is going to be: this lays it out now if it hasn't been yet
        const at = pointer.get_allocation_box(), bin = pointer.bin.get_allocation_box(), own = box.get_allocation_box();
        const x = at.x1 + bin.x1 + own.x1 - monitor.x, y = at.y1 + bin.y1 + own.y1 - monitor.y;
        // the glass closes a small gap to the side of the screen, as the part it hangs from
        // does, and gets as much wider at the other end: what's on it stays in the middle
        let left = x, right = x + own.get_width();
        const before = left, after = monitor.width - right;
        if (after < CLOSE)
            [left, right] = [left - Math.max(after, 0), monitor.width + BEYOND];
        else if (before < CLOSE)
            [left, right] = [-BEYOND, right + Math.max(before, 0)];
        return {left, right, bottom: y + own.get_height(), radius: 26};
    }

    _open(pointer, part) {
        const {monitor} = this._bar, {_sourceActor: source} = pointer;
        const [x] = source.get_transformed_position();
        const to = this._rect(pointer);
        const from = {
            middle: Math.min(monitor.width - 34, Math.max(34, x + source.width / 2 - monitor.x)),
            bottom: Math.min(HEIGHT, Math.max(part.drop.bottom.value, 6)),
        };
        const {body} = this._ink;
        this._leaving?.();
        this._owner = {pointer, part, from, to, seen: 0};
        pointer.remove_all_transitions();
        pointer.opacity = 0;
        if (body.on)
            reshape(this._ink, to);
        else
            pour(this._ink, from, to);
        body.moved = () => {
            const owner = this._owner;
            if (owner?.pointer !== pointer)
                return;
            // once it's readable it stays so, whatever the ink's wobble does
            owner.seen = Math.max(owner.seen, shown(body, owner.to));
            pointer.set({
                opacity: Math.round(255 * owner.seen),
                translation_y: Math.max(-10, Math.min(8, (body.bottom.value - owner.to.bottom) * 0.3)),
            });
        };
    }

    _resized(pointer) {
        const owner = this._owner;
        if (owner?.pointer !== pointer || !pointer.visible)
            return;
        const to = this._rect(pointer), {body} = this._ink;
        if (['left', 'right', 'bottom'].every(edge => Math.abs(to[edge] - owner.to[edge]) < 0.5))
            return;
        const settled = body.still;
        Object.assign(owner.to, to);        // a pour on its way reads the new size from here
        if (settled || owner.seen === 1) {
            reshape(this._ink, to, {tight: true});
            this._liquid.now();
        }
    }

    // What's in the menu goes as the ink leaves it, so it's never seen without ink behind it
    _close(pointer, done) {
        pointer._muteInput = pointer._muteKeys = true;
        pointer.remove_all_transitions();
        const gone = () => {
            pointer.hide();
            pointer.translation_y = 0;
            done?.();
        };
        if (this._owner?.pointer !== pointer) {         // the ink is with the next menu already
            pointer.ease({opacity: 0, duration: FADE_MS, mode: Clutter.AnimationMode.EASE_OUT_QUAD, onComplete: gone});
            return;
        }
        const {from, to} = this._owner, {body} = this._ink, was = pointer.opacity;
        this._owner = null;
        this._leaving?.();
        this._leaving = () => {
            this._leaving = null;
            body.moved = null;
            gone();
        };
        body.moved = () => {
            const left = Math.min(1, shown(body, to, 30));
            pointer.opacity = Math.round(was * left * left);
            pointer.translation_y = Math.max(-10, (body.bottom.value - to.bottom) * 0.3);
            if (left < 0.05)
                this._leaving?.();
        };
        draw(this._ink, from, () => {
            this._leaving?.();
            this._liquid.room = 0;
            this._hang(null);
        });
    }

    destroy() {
        if (this._owner)
            Main.panel.menuManager.activeMenu?.close(BoxPointer.PopupAnimation.NONE);
        this._leaving?.();
        for (const pointer of this._dressed.keys())
            this._undress(pointer);
        this._dressed.clear();
    }
}
